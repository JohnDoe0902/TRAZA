"""Regla 8: permisos por objeto y por facultad (A-8, CP-25), sin base de datos."""

import pytest

from backend.core.errors import NotAuthorized
from backend.core.permissions import (
    TicketScope,
    can_view_ticket,
    ensure_admin,
    ensure_can_view_ticket,
    ensure_role,
    ticket_scope_for,
    visible_unit_ids,
)
from backend.models import Ticket, User
from backend.models.enums import Role

FISI, FCF = 1, 2
REQUESTER = User(id=1, role=Role.REQUESTER, unit_id=FISI)
OTHER_REQUESTER = User(id=2, role=Role.REQUESTER, unit_id=FISI)
TECHNICIAN = User(id=3, role=Role.TECHNICIAN, unit_id=FISI)
OTHER_TECHNICIAN = User(id=4, role=Role.TECHNICIAN, unit_id=FISI)
ADMIN = User(id=5, role=Role.ADMIN, unit_id=FISI)
OTHER_UNIT_ADMIN = User(id=6, role=Role.ADMIN, unit_id=FCF)
OTHER_UNIT_TECHNICIAN = User(id=7, role=Role.TECHNICIAN, unit_id=FCF)
SUPERADMIN = User(id=8, role=Role.SUPERADMIN, unit_id=None)

TICKET = Ticket(requester_id=REQUESTER.id, assigned_technician_id=TECHNICIAN.id, unit_id=FISI)
UNASSIGNED_TICKET = Ticket(requester_id=REQUESTER.id, assigned_technician_id=None, unit_id=FISI)
# Datos inconsistentes a propósito: aunque figure como asignado, el técnico es de otra facultad
FOREIGN_ASSIGNED = Ticket(
    requester_id=REQUESTER.id, assigned_technician_id=OTHER_UNIT_TECHNICIAN.id, unit_id=FISI
)


@pytest.mark.parametrize(
    ("user", "ticket", "allowed"),
    [
        (REQUESTER, TICKET, True),
        (OTHER_REQUESTER, TICKET, False),
        (TECHNICIAN, TICKET, True),
        (OTHER_TECHNICIAN, TICKET, False),
        (TECHNICIAN, UNASSIGNED_TICKET, False),
        (ADMIN, TICKET, True),
        (ADMIN, UNASSIGNED_TICKET, True),
        (OTHER_UNIT_ADMIN, TICKET, False),
        (OTHER_UNIT_TECHNICIAN, FOREIGN_ASSIGNED, False),
        (SUPERADMIN, TICKET, True),
    ],
)
def test_regla8_quien_puede_ver_un_ticket(user: User, ticket: Ticket, allowed: bool) -> None:
    assert can_view_ticket(user, ticket) is allowed


def test_regla8_acceso_indebido_lanza_not_authorized() -> None:
    with pytest.raises(NotAuthorized):
        ensure_can_view_ticket(OTHER_REQUESTER, TICKET)


def test_rf04_alcance_del_listado_por_rol() -> None:
    assert ticket_scope_for(REQUESTER) == TicketScope(requester_id=REQUESTER.id)
    assert ticket_scope_for(TECHNICIAN) == TicketScope(
        technician_id=TECHNICIAN.id, unit_ids=frozenset({FISI})
    )
    assert ticket_scope_for(ADMIN) == TicketScope(unit_ids=frozenset({FISI}))
    assert ticket_scope_for(SUPERADMIN) == TicketScope()


@pytest.mark.parametrize(
    ("user", "expected"),
    [(ADMIN, {FISI}), (OTHER_UNIT_ADMIN, {FCF}), (TECHNICIAN, {FISI}), (SUPERADMIN, None)],
)
def test_cp25_facultades_visibles(user: User, expected: set[int] | None) -> None:
    assert visible_unit_ids(user) == expected


def test_ensure_role_rechaza_otros_roles() -> None:
    ensure_role(REQUESTER, Role.REQUESTER)
    with pytest.raises(NotAuthorized):
        ensure_role(TECHNICIAN, Role.REQUESTER)


@pytest.mark.parametrize("user", [ADMIN, SUPERADMIN])
def test_ensure_admin_acepta_admin_y_superadmin(user: User) -> None:
    ensure_admin(user)


@pytest.mark.parametrize("user", [REQUESTER, TECHNICIAN])
def test_ensure_admin_rechaza_los_demas(user: User) -> None:
    with pytest.raises(NotAuthorized):
        ensure_admin(user)
