"""Facultades y sus administradores; solo el superadmin las gestiona (A-8)."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.core.errors import BusinessRuleViolation
from backend.core.permissions import ensure_role
from backend.core.security import hash_password
from backend.models import Unit, User
from backend.models.enums import Role
from backend.repositories import unit_repository, user_repository
from backend.schemas.unit import UnitWithAdminCreate
from backend.services.uow import atomic

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UnitSummary:
    unit: Unit
    admins: tuple[User, ...]
    users: int
    tickets: int


def overview(db: Session, actor: User) -> Sequence[UnitSummary]:
    """Cada facultad con sus administradores y cuántos usuarios y tickets tiene."""
    ensure_role(actor, Role.SUPERADMIN)
    users = unit_repository.count_users_by_unit(db)
    tickets = unit_repository.count_tickets_by_unit(db)
    admins: dict[int, list[User]] = {}
    for admin in user_repository.list_admins_of_units(db):
        admins.setdefault(admin.unit_id or 0, []).append(admin)
    return [
        UnitSummary(
            unit=unit,
            admins=tuple(admins.get(unit.id, [])),
            users=users.get(unit.id, 0),
            tickets=tickets.get(unit.id, 0),
        )
        for unit in unit_repository.list_all(db)
    ]


def create_with_admin(db: Session, actor: User, data: UnitWithAdminCreate) -> Unit:
    """Crea la facultad y su primer administrador juntos: ninguna queda sin admin."""
    ensure_role(actor, Role.SUPERADMIN)
    if unit_repository.get_by_code(db, data.code) is not None:
        raise BusinessRuleViolation(f"Ya existe una facultad con el código {data.code}.")
    if user_repository.get_by_email(db, data.admin_email) is not None:
        raise BusinessRuleViolation("Ya existe un usuario con ese correo.")

    with atomic(db):
        unit = unit_repository.add(db, Unit(code=data.code, name=data.name))
        admin = user_repository.add(
            db,
            User(
                full_name=data.admin_full_name,
                email=data.admin_email,
                password_hash=hash_password(data.admin_password),
                role=Role.ADMIN,
                unit_id=unit.id,
            ),
        )
    # Sin correo ni nombre en el log: solo los identificadores
    logger.info(
        "El superadmin %s creó la facultad %s con el administrador %s", actor.id, unit.id, admin.id
    )
    return unit
