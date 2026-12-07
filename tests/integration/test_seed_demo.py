"""A-6 · Datos de demostración: tickets variados con bitácora real (python -m ... seed --demo)."""

from collections import Counter

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Notification, Ticket
from backend.models.enums import EventType, NotificationStatus, TicketStatus
from backend.repositories import event_repository
from backend.scripts import seed_demo
from backend.scripts.seed import seed
from backend.services import audit_service

STATE_EVENTS = (EventType.TICKET_STATUS_CHANGED, EventType.TICKET_REOPENED)


@pytest.fixture
def demo(db: Session) -> list[Ticket]:
    seed(db, "clave-de-seed-para-prueba")
    assert seed_demo.seed_demo(db) is not None
    titles = [spec.title for spec in seed_demo.DEMO_TICKETS]
    return list(db.scalars(select(Ticket).where(Ticket.title.in_(titles))))


def test_crea_unos_40_tickets_con_el_seed_base(db: Session, demo: list[Ticket]) -> None:
    assert len(demo) == len(seed_demo.DEMO_TICKETS) == 35
    assert len(db.scalars(select(Ticket)).all()) == 40  # 5 del seed base + 35


def test_hay_tickets_en_todos_los_estados(demo: list[Ticket]) -> None:
    statuses = Counter(ticket.status for ticket in demo)
    assert set(statuses) == set(TicketStatus)
    assert statuses[TicketStatus.CERRADO] >= 8


def test_hay_escalados_vencidos_en_revision_y_sin_clasificar(demo: list[Ticket]) -> None:
    assert sum(t.escalated_at is not None for t in demo) == 2
    assert sum(t.sla_breached_at is not None for t in demo) >= 3
    assert sum(t.review_required for t in demo) == 1
    assert sum(t.priority is None for t in demo) == 2
    assert sum(t.reopen_count > 0 for t in demo) >= 6


def test_vencidos_solo_entre_los_antiguos(demo: list[Ticket]) -> None:
    recent = {spec.title for spec in seed_demo.RECENT_TICKETS}
    assert not any(t.sla_breached_at for t in demo if t.title in recent)


def test_la_bitacora_coincide_con_el_estado(db: Session, demo: list[Ticket]) -> None:
    """Cada ticket llegó a su estado por transiciones reales, con su evento (reglas 2 y 3)."""
    for ticket in demo:
        events = event_repository.list_for_ticket(db, ticket.id)
        assert events[0].event_type == EventType.TICKET_CREATED
        state_changes = [e for e in events if e.event_type in STATE_EVENTS]
        current = state_changes[-1].new_state if state_changes else TicketStatus.PENDIENTE
        assert current == ticket.status, ticket.title


def test_cerrados_por_confirmacion_del_solicitante(db: Session, demo: list[Ticket]) -> None:
    for ticket in (t for t in demo if t.status == TicketStatus.CERRADO):
        accepted = event_repository.list_for_ticket(db, ticket.id, EventType.CONFIRMATION_ACCEPTED)
        assert len(accepted) == 1  # regla 1: solo el solicitante cierra


def test_no_envia_mensajes(db: Session, demo: list[Ticket]) -> None:
    ids = [t.id for t in demo]
    statuses = set(db.scalars(select(Notification.status).where(Notification.ticket_id.in_(ids))))
    assert statuses <= {NotificationStatus.PENDING}


def test_es_idempotente(db: Session, demo: list[Ticket]) -> None:
    assert seed_demo.seed_demo(db) is None
    assert len(db.scalars(select(Ticket)).all()) == 40


def test_escalados_y_validacion_quedan_en_la_bitacora(db: Session, demo: list[Ticket]) -> None:
    escalated = next(t for t in demo if t.escalated_at)
    validated = next(t for t in demo if t.title == "Correo con archivo sospechoso")
    # El escalamiento lo ve también el solicitante (no es un evento solo para el admin)
    events = audit_service.events_visible_to(db, escalated.requester, escalated)
    assert EventType.TICKET_ESCALATED in [e.event_type for e in events]
    validated_events = event_repository.list_for_ticket(
        db, validated.id, EventType.CLASSIFICATION_VALIDATED
    )
    assert len(validated_events) == 1
    assert validated.status == TicketStatus.ASIGNADO


def test_falla_si_no_existen_los_usuarios_del_seed(db: Session) -> None:
    with pytest.raises(RuntimeError, match="Faltan usuarios del seed"):
        seed_demo.seed_demo(db)
