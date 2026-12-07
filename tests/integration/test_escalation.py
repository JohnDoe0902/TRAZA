"""A-3 · CP-19: un ticket que se reabre por segunda vez se escala al administrador."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.core.config import Settings, get_settings
from backend.models import Notification, Ticket, User
from backend.models.enums import (
    ActorType,
    AlertReason,
    ConfirmationAnswer,
    EventType,
    MessageType,
    Role,
    TicketStatus,
)
from backend.services import alert_service, audit_service, ticket_service
from tests.helpers import (
    RESOLUTION_TEXT,
    Actors,
    answer,
    event_types,
    events_of,
    notifications_of,
    pending_confirmation_ticket,
)

NO = ConfirmationAnswer.NO
Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]


def _reject_again(db: Session, ticket: Ticket, actors: Actors) -> None:
    """El técnico retoma, propone otra solución y el solicitante vuelve a decir que No."""
    ticket_service.start_work(db, ticket, actors.technician)
    ticket_service.propose_resolution(db, ticket, actors.technician, RESOLUTION_TEXT + " (otra)")
    answer(db, ticket, actors.requester, NO)


def _escalated(db: Session, ticket: Ticket) -> list:
    return events_of(db, ticket, EventType.TICKET_ESCALATED)


def test_cp19_segunda_reapertura_escala(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, NO)
    _reject_again(db, ticket, actors)

    assert ticket.reopen_count == 2
    assert ticket.status == TicketStatus.REABIERTO  # escalar no es un estado nuevo
    assert ticket.escalated_at is not None
    (event,) = _escalated(db, ticket)
    assert event.actor_type == ActorType.SYSTEM
    assert event.actor_id is None
    assert event.safe_details_json == {"reopen_count": 2, "threshold": 2}
    # En la misma transacción que la reapertura: mismos correlation_id y orden
    assert event_types(db, ticket)[-4:] == [
        EventType.CONFIRMATION_REJECTED,
        EventType.TICKET_REOPENED,
        EventType.TICKET_ESCALATED,
        EventType.ADMIN_ALERT,  # A-3b: aviso al administrador
    ]
    reopened = events_of(db, ticket, EventType.TICKET_REOPENED)[-1]
    assert event.correlation_id == reopened.correlation_id


def test_cp19_primera_reapertura_no_escala(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)

    answer(db, ticket, actors.requester, NO)

    assert ticket.reopen_count == 1
    assert ticket.escalated_at is None
    assert _escalated(db, ticket) == []


def test_cp19_tercera_reapertura_no_repite_el_escalamiento(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, NO)
    _reject_again(db, ticket, actors)
    first_escalation = ticket.escalated_at

    _reject_again(db, ticket, actors)

    assert ticket.reopen_count == 3
    assert ticket.escalated_at == first_escalation
    assert len(_escalated(db, ticket)) == 1


def test_el_umbral_sale_de_la_configuracion(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = Settings(**{**get_settings().model_dump(), "escalate_after_reopens": 1})
    monkeypatch.setattr(ticket_service, "get_settings", lambda: config)
    ticket = pending_confirmation_ticket(db, actors)

    answer(db, ticket, actors.requester, NO)

    assert ticket.escalated_at is not None
    assert _escalated(db, ticket)[0].safe_details_json == {"reopen_count": 1, "threshold": 1}


def test_el_umbral_debe_ser_al_menos_uno() -> None:
    with pytest.raises(ValidationError):
        Settings(**{**get_settings().model_dump(), "escalate_after_reopens": 0})


def test_regla3_si_falla_el_escalamiento_no_queda_la_reapertura(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, NO)
    ticket_service.start_work(db, ticket, actors.technician)
    ticket_service.propose_resolution(db, ticket, actors.technician, RESOLUTION_TEXT + " (otra)")
    original_record_event = audit_service.record_event

    def failing_on_escalation(*args: object, **kwargs: object):  # noqa: ANN202
        if kwargs.get("event_type") == EventType.TICKET_ESCALATED:
            raise RuntimeError("falla simulada al escalar")
        return original_record_event(*args, **kwargs)

    monkeypatch.setattr(audit_service, "record_event", failing_on_escalation)

    with pytest.raises(RuntimeError):
        answer(db, ticket, actors.requester, NO)

    db.refresh(ticket)
    assert ticket.status == TicketStatus.PENDIENTE_CONFIRMACION
    assert ticket.reopen_count == 1
    assert ticket.escalated_at is None
    assert len(events_of(db, ticket, EventType.CONFIRMATION_REJECTED)) == 1


def test_el_escalamiento_se_ve_en_la_api_y_en_el_detalle(
    db: Session, actors: Actors, login: Login
) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, NO)
    _reject_again(db, ticket, actors)

    for user in (actors.requester, actors.admin):
        client = login(user)
        assert client.get(f"/api/tickets/{ticket.public_code}").json()["escalated_at"]
        page = client.get(f"/tickets/{ticket.public_code}").text
        assert "Ticket escalado al administrador" in page
        assert "Se reabrió 2 veces" in page


# --- A-3b: aviso al administrador (CP-19: "TICKET_ESCALATED y aviso al administrador") -------


def _escalate(db: Session, actors: Actors) -> Ticket:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, NO)
    _reject_again(db, ticket, actors)
    return ticket


def _a10(db: Session, ticket: Ticket) -> list[Notification]:
    return [n for n in notifications_of(db, ticket) if n.message_type == MessageType.A10]


def test_cp19_el_escalamiento_avisa_al_administrador(
    db: Session, actors: Actors, make_user: MakeUser
) -> None:
    admin = make_user(Role.ADMIN, whatsapp_opt_in=True, full_name="Admin con aviso")
    ticket = _escalate(db, actors)

    (alert,) = events_of(db, ticket, EventType.ADMIN_ALERT)
    assert alert.actor_type == ActorType.SYSTEM
    assert alert.safe_details_json == {
        "reason": AlertReason.TICKET_ESCALATED.value,
        "reopen_count": 2,
        "threshold": 2,
    }
    escalated = events_of(db, ticket, EventType.TICKET_ESCALATED)[0]
    assert alert.correlation_id == escalated.correlation_id  # mismo cambio, misma transacción
    notices = _a10(db, ticket)
    assert [n.recipient_user_id for n in notices] == [admin.id]
    assert ticket.public_code in notices[0].body


def test_cp19_admin_inactivo_o_sin_canal_no_recibe_a10(
    db: Session, actors: Actors, make_user: MakeUser
) -> None:
    make_user(Role.ADMIN, whatsapp_opt_in=True, is_active=False)
    ticket = _escalate(db, actors)  # actors.admin no tiene canal: no puede recibir

    assert len(events_of(db, ticket, EventType.ADMIN_ALERT)) == 1  # la alerta queda igual
    assert _a10(db, ticket) == []


def test_cp19_tercera_reapertura_no_vuelve_a_avisar(
    db: Session, actors: Actors, make_user: MakeUser
) -> None:
    make_user(Role.ADMIN, whatsapp_opt_in=True)
    ticket = _escalate(db, actors)

    _reject_again(db, ticket, actors)

    assert len(events_of(db, ticket, EventType.ADMIN_ALERT)) == 1
    assert len(_a10(db, ticket)) == 1


def test_regla3_si_falla_el_aviso_no_queda_el_escalamiento(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, NO)
    ticket_service.start_work(db, ticket, actors.technician)
    ticket_service.propose_resolution(db, ticket, actors.technician, RESOLUTION_TEXT + " (otra)")

    def failing_alert(*args: object, **kwargs: object) -> None:
        raise RuntimeError("falla simulada del aviso")

    monkeypatch.setattr(alert_service, "alert_admins", failing_alert)

    with pytest.raises(RuntimeError):
        answer(db, ticket, actors.requester, NO)

    db.refresh(ticket)
    assert ticket.status == TicketStatus.PENDIENTE_CONFIRMACION
    assert ticket.escalated_at is None
    assert events_of(db, ticket, EventType.TICKET_ESCALATED) == []
