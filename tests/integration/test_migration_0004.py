"""Migración 0004: el contrato de la Etapa 1 (escalamiento, accesos, Gemini y A10)."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.models import Classification, Notification, TicketEvent
from backend.models.enums import (
    Category,
    ClassificationProvider,
    EventType,
    Impact,
    MessageType,
    Priority,
    Urgency,
)
from backend.services import audit_service
from tests.helpers import Actors, new_ticket


@pytest.mark.parametrize("event_type", [EventType.TICKET_ESCALATED, EventType.ACCESS_DENIED])
def test_la_bitacora_acepta_los_eventos_nuevos(
    db: Session, actors: Actors, event_type: EventType
) -> None:
    ticket = new_ticket(db, actors.requester)

    audit_service.record_event(
        db, ticket=ticket, event_type=event_type, actor=None, correlation_id=uuid.uuid4()
    )

    stored = db.scalars(
        select(TicketEvent).where(
            TicketEvent.ticket_id == ticket.id, TicketEvent.event_type == event_type
        )
    ).one()
    assert stored.event_type == event_type


def test_la_clasificacion_acepta_el_proveedor_gemini(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    db.add(
        Classification(
            ticket_id=ticket.id,
            provider=ClassificationProvider.GEMINI,
            category_suggested=Category.REDES,
            impact_suggested=Impact.AREA,
            urgency_suggested=Urgency.ALTA,
            priority_computed=Priority.CRITICA,
            review_required=False,
            rules_version="v1",
            model_version="gemini-prueba",
        )
    )
    db.flush()  # si el CHECK no aceptara "gemini" fallaría aquí


def test_el_aviso_acepta_a10(db: Session, actors: Actors) -> None:
    # El valor A10 del enum llega con la tarea B-1 de Johan; aquí se prueba solo la base
    ticket = new_ticket(db, actors.requester)
    notification = db.scalars(
        select(Notification).where(
            Notification.ticket_id == ticket.id, Notification.message_type == MessageType.A1
        )
    ).one()

    db.execute(
        text("UPDATE notifications SET message_type = 'A10' WHERE id = :id"),
        {"id": notification.id},
    )

    stored = db.scalar(
        text("SELECT message_type FROM notifications WHERE id = :id"), {"id": notification.id}
    )
    assert stored == "A10"


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        ("UPDATE notifications SET message_type = 'A11' WHERE ticket_id = :id", "message_type"),
        ("UPDATE tickets SET category = 'INVENTADA' WHERE id = :id", "category"),
    ],
)
def test_los_check_siguen_rechazando_valores_desconocidos(
    db: Session, actors: Actors, statement: str, constraint: str
) -> None:
    ticket = new_ticket(db, actors.requester)
    with pytest.raises(IntegrityError, match=constraint), db.begin_nested():
        db.execute(text(statement), {"id": ticket.id})


def test_el_ticket_guarda_cuando_se_escalo(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    assert ticket.escalated_at is None

    ticket.escalated_at = utcnow()
    db.flush()
    db.refresh(ticket)

    assert ticket.escalated_at is not None
