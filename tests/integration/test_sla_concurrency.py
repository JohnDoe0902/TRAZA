"""Plazos y recordatorios cuando otro proceso toca el ticket a la vez (RN-12 y RN-13).

Entre la consulta que lista los vencidos y el bloqueo de la fila puede pasar algo.
Otro worker toma la fila o el técnico atiende o el solicitante responde.
En todos esos casos la revisión no debe registrar nada de más.
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from backend.core.errors import ConcurrencyConflict
from backend.models import Ticket
from backend.models.enums import ConfirmationAnswer, EventType, Priority
from backend.repositories import ticket_repository
from backend.services import sla_service
from backend.services.uow import atomic
from tests.helpers import (
    Actors,
    answer,
    assigned_ticket,
    events_of,
    in_progress_ticket,
    pending_confirmation_ticket,
)


def with_priority(db: Session, ticket: Ticket, priority: Priority) -> Ticket:
    with atomic(db):
        ticket.priority = priority
    return ticket


def minutes_after(ticket: Ticket, minutes: int) -> datetime:
    return ticket.created_at + timedelta(minutes=minutes)


# --- Plazo de primera atención ----------------------------------------------------------------


def test_si_otro_worker_tiene_la_fila_no_se_registra_el_plazo(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = with_priority(db, assigned_ticket(db, actors), Priority.CRITICA)
    monkeypatch.setattr(ticket_repository, "lock_for_update", lambda db, ticket_id: None)

    result = sla_service.run_checks(db, minutes_after(ticket, 30))

    assert result.sla_breached == 0
    assert events_of(db, ticket, EventType.SLA_BREACHED) == []


def test_ticket_atendido_despues_de_listarlo_no_vence(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    # La lista quedó vieja porque el técnico empezó a atender justo antes del bloqueo
    ticket = with_priority(db, in_progress_ticket(db, actors), Priority.CRITICA)
    monkeypatch.setattr(ticket_repository, "list_sla_due", lambda db, cutoffs: [ticket])

    result = sla_service.run_checks(db, minutes_after(ticket, 30))

    assert result.sla_breached == 0
    assert events_of(db, ticket, EventType.SLA_BREACHED) == []


def test_conflicto_de_version_deja_el_plazo_para_el_siguiente_ciclo(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = with_priority(db, assigned_ticket(db, actors), Priority.CRITICA)

    def version_cambiada(db: Session, ticket: Ticket, now: datetime) -> None:
        raise ConcurrencyConflict()

    monkeypatch.setattr(sla_service, "_register_breach", version_cambiada)

    result = sla_service.run_checks(db, minutes_after(ticket, 30))

    assert result.sla_breached == 0
    db.refresh(ticket)
    assert ticket.sla_breached_at is None


# --- Recordatorio de confirmación -------------------------------------------------------------


def test_si_otro_worker_tiene_la_fila_no_se_envia_recordatorio(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    monkeypatch.setattr(ticket_repository, "lock_for_update", lambda db, ticket_id: None)

    result = sla_service.run_checks(db, minutes_after(ticket, 121))

    assert result.reminders == 0
    assert events_of(db, ticket, EventType.CONFIRMATION_REMINDER) == []


def test_respuesta_llegada_despues_de_listar_cancela_el_recordatorio(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    # El solicitante contestó No y el ticket ya no espera confirmación
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, ConfirmationAnswer.NO)
    monkeypatch.setattr(ticket_repository, "list_reminder_due", lambda db, before: [ticket])

    result = sla_service.run_checks(db, minutes_after(ticket, 121))

    assert result.reminders == 0
    assert events_of(db, ticket, EventType.CONFIRMATION_REMINDER) == []


def test_recordatorio_ya_enviado_en_la_ronda_no_se_repite(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    sla_service.run_checks(db, minutes_after(ticket, 121))
    # Simulamos que otro proceso lo vuelve a listar aunque ya tiene su recordatorio
    monkeypatch.setattr(ticket_repository, "list_reminder_due", lambda db, before: [ticket])

    result = sla_service.run_checks(db, minutes_after(ticket, 300))

    assert result.reminders == 0
    assert len(events_of(db, ticket, EventType.CONFIRMATION_REMINDER)) == 1
