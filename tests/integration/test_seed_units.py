"""A-12 · Demo con dos facultades: aulas, segunda facultad y aislamiento entre ellas."""

from collections import Counter

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.permissions import visible_unit_ids
from backend.models import Room, Ticket, Unit, User
from backend.models.enums import EventType, Role, TicketStatus
from backend.repositories import event_repository, ticket_repository, unit_repository
from backend.repositories.ticket_repository import InboxFilters
from backend.scripts import seed_demo, seed_units
from backend.scripts.seed import seed

PASSWORD = "clave-de-seed-para-prueba"
STATE_EVENTS = (EventType.TICKET_STATUS_CHANGED, EventType.TICKET_REOPENED)


@pytest.fixture
def fcf(db: Session) -> Unit:
    seed(db, PASSWORD)
    assert seed_demo.seed_demo(db) is not None
    assert seed_units.seed_units(db, PASSWORD) is not None
    unit = unit_repository.get_by_code(db, seed_units.SECOND_UNIT_CODE)
    assert unit is not None
    return unit


def _user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def _tickets_of(db: Session, unit: Unit) -> list[Ticket]:
    return list(db.scalars(select(Ticket).where(Ticket.unit_id == unit.id)))


def test_a12_crea_la_segunda_facultad_con_sus_roles(db: Session, fcf: Unit) -> None:
    users = db.scalars(select(User).where(User.unit_id == fcf.id)).all()
    assert Counter(u.role for u in users) == {Role.ADMIN: 1, Role.TECHNICIAN: 1, Role.REQUESTER: 2}
    assert len(unit_repository.list_all(db)) == 2


def test_a12_aulas_en_las_dos_facultades(db: Session, fcf: Unit) -> None:
    rooms = db.scalars(select(Room)).all()
    by_unit = Counter(room.unit_id for room in rooms)
    assert by_unit[fcf.id] == 2
    assert by_unit[unit_repository.get_default(db).id] == 4


def test_a12_tickets_de_la_fcf_en_estados_variados(db: Session, fcf: Unit) -> None:
    tickets = _tickets_of(db, fcf)
    assert len(tickets) == len(seed_units.SECOND_UNIT_TICKETS) == 7
    statuses = {t.status for t in tickets}
    assert {
        TicketStatus.PENDIENTE,
        TicketStatus.ASIGNADO,
        TicketStatus.EN_PROCESO,
        TicketStatus.PENDIENTE_CONFIRMACION,
        TicketStatus.CERRADO,
        TicketStatus.REABIERTO,
    } <= statuses
    # Todos los asignados lo están a técnicos de su misma facultad
    technician = _user(db, "tecnico.fcf@traza.test")
    assigned = [t for t in tickets if t.assigned_technician_id is not None]
    assert assigned and all(t.assigned_technician_id == technician.id for t in assigned)


def test_a12_la_bitacora_de_la_fcf_coincide_con_el_estado(db: Session, fcf: Unit) -> None:
    for ticket in _tickets_of(db, fcf):
        events = event_repository.list_for_ticket(db, ticket.id)
        assert events[0].event_type == EventType.TICKET_CREATED
        state_changes = [e for e in events if e.event_type in STATE_EVENTS]
        current = state_changes[-1].new_state if state_changes else TicketStatus.PENDIENTE
        assert current == ticket.status, ticket.title


def test_a12_qr_de_otra_facultad_lleva_el_ticket_a_la_del_aula(db: Session, fcf: Unit) -> None:
    """Un alumno de la FISI reporta desde un aula de la FCF: el ticket es de la FCF (D-96)."""
    fisi_student = _user(db, "solicitante1@traza.test")
    assert fisi_student.unit_id != fcf.id
    ticket = db.scalar(
        select(Ticket).where(Ticket.title == "Parlantes del laboratorio de óptica sin sonido")
    )
    assert ticket is not None
    assert ticket.unit_id == fcf.id
    assert ticket.requester_id == fisi_student.id
    assert ticket.location == "Laboratorio de óptica"
    created = event_repository.list_for_ticket(db, ticket.id)[0]
    assert created.safe_details_json == {"room_code": "LAB-OPT", "room_unit_id": fcf.id}


def test_a12_cada_admin_ve_solo_su_facultad(db: Session, fcf: Unit) -> None:
    fisi = unit_repository.get_default(db)
    admin_fcf = _user(db, "admin.fcf@traza.test")
    admin_fisi = _user(db, "admin@traza.test")
    superadmin = _user(db, "superadmin@traza.test")

    inbox_fcf = ticket_repository.list_for_inbox(
        db, InboxFilters(), unit_ids=visible_unit_ids(admin_fcf)
    )
    inbox_fisi = ticket_repository.list_for_inbox(
        db, InboxFilters(), unit_ids=visible_unit_ids(admin_fisi)
    )
    inbox_all = ticket_repository.list_for_inbox(
        db, InboxFilters(), unit_ids=visible_unit_ids(superadmin)
    )

    assert {t.unit_id for t in inbox_fcf} == {fcf.id}
    assert {t.unit_id for t in inbox_fisi} == {fisi.id}
    assert len(inbox_all) == len(inbox_fcf) + len(inbox_fisi) == 47


def test_a12_es_idempotente(db: Session, fcf: Unit) -> None:
    before = db.scalar(select(Ticket.id).order_by(Ticket.id.desc()).limit(1))
    assert seed_units.seed_units(db, PASSWORD) is None
    assert db.scalar(select(Ticket.id).order_by(Ticket.id.desc()).limit(1)) == before
