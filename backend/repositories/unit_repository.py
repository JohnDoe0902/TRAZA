from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import Ticket, Unit, User
from backend.models.unit import DEFAULT_UNIT_CODE


def get_by_code(db: Session, code: str) -> Unit | None:
    return db.scalar(select(Unit).where(Unit.code == code))


def get_default(db: Session) -> Unit:
    """La FISI, que crea la migración 0005. Si no existe la base no está migrada."""
    unit = get_by_code(db, DEFAULT_UNIT_CODE)
    if unit is None:
        raise RuntimeError(f"No existe la facultad {DEFAULT_UNIT_CODE}: corre alembic upgrade.")
    return unit


def list_all(db: Session) -> Sequence[Unit]:
    return db.scalars(select(Unit).order_by(Unit.code)).all()


def count_users_by_unit(db: Session) -> dict[int, int]:
    query = select(User.unit_id, func.count(User.id)).where(User.unit_id.is_not(None))
    return {unit_id: total for unit_id, total in db.execute(query.group_by(User.unit_id))}


def count_tickets_by_unit(db: Session) -> dict[int, int]:
    query = select(Ticket.unit_id, func.count(Ticket.id)).group_by(Ticket.unit_id)
    return {unit_id: total for unit_id, total in db.execute(query)}


def add(db: Session, unit: Unit) -> Unit:
    db.add(unit)
    db.flush()
    return unit
