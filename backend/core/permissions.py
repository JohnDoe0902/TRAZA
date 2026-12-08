"""Permisos por rol, por objeto y por facultad (sección 2 de la especificación, A-8)."""

from dataclasses import dataclass

from backend.core.errors import NotAuthorized
from backend.models import Ticket, User
from backend.models.enums import ADMIN_ROLES, Role


@dataclass(frozen=True)
class TicketScope:
    """Filtro de visibilidad de tickets. `None` en un campo = no filtra por él."""

    requester_id: int | None = None
    technician_id: int | None = None
    unit_ids: frozenset[int] | None = None


def is_admin(user: User) -> bool:
    return user.role in ADMIN_ROLES


def visible_unit_ids(user: User) -> set[int] | None:
    """Facultades cuyos tickets puede ver el usuario. `None` = todas (superadmin)."""
    if user.role == Role.SUPERADMIN:
        return None
    return {user.unit_id} if user.unit_id is not None else set()


def _units_of(user: User) -> frozenset[int] | None:
    units = visible_unit_ids(user)
    return None if units is None else frozenset(units)


def ticket_scope_for(user: User) -> TicketScope:
    if user.role == Role.SUPERADMIN:
        return TicketScope()
    if user.role == Role.ADMIN:
        return TicketScope(unit_ids=_units_of(user))
    if user.role == Role.TECHNICIAN:
        return TicketScope(technician_id=user.id, unit_ids=_units_of(user))
    return TicketScope(requester_id=user.id)


def can_view_unit(user: User, unit_id: int) -> bool:
    units = visible_unit_ids(user)
    return units is None or unit_id in units


def can_view_ticket(user: User, ticket: Ticket) -> bool:
    if user.role == Role.SUPERADMIN:
        return True
    if user.role == Role.ADMIN:
        return can_view_unit(user, ticket.unit_id)
    if user.role == Role.TECHNICIAN:
        return ticket.assigned_technician_id == user.id and can_view_unit(user, ticket.unit_id)
    return ticket.requester_id == user.id


VIEW_DENIED_MESSAGE = "No tienes permiso para ver este ticket."


def ensure_can_view_ticket(user: User, ticket: Ticket) -> None:
    if not can_view_ticket(user, ticket):
        raise NotAuthorized(VIEW_DENIED_MESSAGE)


def ensure_role(user: User, *roles: Role) -> None:
    if user.role not in roles:
        raise NotAuthorized()


def ensure_admin(user: User) -> None:
    """Admin o superadmin. Que el ticket sea de su facultad lo comprueba `can_view_ticket`."""
    ensure_role(user, *ADMIN_ROLES)
