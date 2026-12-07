"""Alertas al administrador por A10 (B-1).

Cada ADMIN_ALERT deja su evento y un A10 para cada administrador activo que puede recibir.
"""

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.integrations.base import OutgoingMessage
from backend.integrations.telegram_format import format_message
from backend.models import Notification, Ticket, User
from backend.models.enums import (
    AlertReason,
    ConfirmationAnswer,
    EventType,
    JobType,
    MessageType,
    NotificationStatus,
    Priority,
    Role,
)
from backend.services import (
    alert_service,
    assignment_service,
    outbox_service,
    sla_service,
    ticket_service,
)
from backend.services.uow import atomic
from backend.workers.process_outbox import process_batch
from tests.helpers import (
    RESOLUTION_TEXT,
    Actors,
    FailingNotifier,
    answer,
    assigned_ticket,
    events_of,
    fake_providers,
    jobs_of,
    new_ticket,
    notifications_of,
    pending_confirmation_ticket,
)

MakeUser = Callable[..., User]


def alerts_a10(db: Session, ticket: Ticket) -> list[Notification]:
    return [n for n in notifications_of(db, ticket) if n.message_type == MessageType.A10]


@pytest.fixture
def admin(make_user: MakeUser) -> User:
    """Administrador que sí puede recibir por el canal de las pruebas."""
    return make_user(Role.ADMIN, whatsapp_opt_in=True, full_name="Ana Torres")


def test_cp_b1_alerta_deja_evento_y_a10_para_cada_admin(
    db: Session, actors: Actors, admin: User, make_user: MakeUser
) -> None:
    other_admin = make_user(Role.ADMIN, whatsapp_opt_in=True)
    ticket = new_ticket(db, actors.requester)

    sent = alert_service.alert_admins(
        db,
        ticket=ticket,
        reason=AlertReason.SLA_BREACHED,
        correlation_id=uuid.uuid4(),
        details={"priority": "CRITICA"},
    )

    (alert,) = events_of(db, ticket, EventType.ADMIN_ALERT)
    assert alert.safe_details_json == {"reason": "sla_breached", "priority": "CRITICA"}
    assert sorted(n.recipient_user_id for n in sent) == sorted([admin.id, other_admin.id])
    for notification in sent:
        assert notification.status == NotificationStatus.PENDING
        assert ticket.public_code in notification.body
        assert "venció su plazo de primera atención" in notification.body


def test_admin_inactivo_o_sin_canal_no_recibe_a10(
    db: Session, actors: Actors, make_user: MakeUser
) -> None:
    # actors.admin no tiene canal y este otro está dado de baja
    make_user(Role.ADMIN, whatsapp_opt_in=True, is_active=False)
    ticket = new_ticket(db, actors.requester)

    sent = alert_service.alert_admins(
        db, ticket=ticket, reason=AlertReason.JOB_FAILED, correlation_id=uuid.uuid4()
    )

    assert sent == []
    # La alerta queda igual en la bitácora aunque nadie reciba el aviso
    assert len(events_of(db, ticket, EventType.ADMIN_ALERT)) == 1


def test_misma_alerta_procesada_dos_veces_es_un_solo_a10(
    db: Session, actors: Actors, admin: User
) -> None:
    ticket = new_ticket(db, actors.requester)
    correlation_id = uuid.uuid4()

    for _ in range(2):
        alert_service.alert_admins(
            db, ticket=ticket, reason=AlertReason.JOB_FAILED, correlation_id=correlation_id
        )

    assert len(alerts_a10(db, ticket)) == 1


# --- Los cuatro lugares que hoy alertan -------------------------------------------------------


def test_plazo_vencido_critico_avisa_al_admin(db: Session, actors: Actors, admin: User) -> None:
    ticket = assigned_ticket(db, actors)
    with atomic(db):
        ticket.priority = Priority.CRITICA

    sla_service.run_checks(db, ticket.created_at + timedelta(minutes=16))

    (a10,) = alerts_a10(db, ticket)
    assert a10.recipient_user_id == admin.id
    assert "venció su plazo" in a10.body


def test_sin_respuesta_del_solicitante_avisa_al_admin(
    db: Session, actors: Actors, admin: User
) -> None:
    ticket = pending_confirmation_ticket(db, actors)

    sla_service.run_checks(db, ticket.created_at + timedelta(minutes=121))

    (a10,) = alerts_a10(db, ticket)
    assert "aún no confirma la solución" in a10.body


def test_sin_tecnicos_activos_avisa_al_admin(db: Session, make_user: MakeUser, admin: User) -> None:
    ticket = new_ticket(db, make_user(Role.REQUESTER))

    assignment_service.auto_assign(db, ticket.id, uuid.uuid4())

    (a10,) = alerts_a10(db, ticket)
    assert "no hay técnicos activos" in a10.body


def test_trabajo_fallido_avisa_al_admin(db: Session, actors: Actors, admin: User) -> None:
    ticket = new_ticket(db, actors.requester)
    job = next(j for j in jobs_of(db, ticket) if j.job_type == JobType.CLASSIFY_TICKET)
    now = ticket.created_at

    for _ in range(get_settings().outbox_max_attempts):
        outbox_service.mark_failed_attempt(db, job.id, RuntimeError("falla"), now)

    (a10,) = alerts_a10(db, ticket)
    assert "agotó sus reintentos" in a10.body


def test_envio_fallido_avisa_con_a6_y_no_repite_con_a10(
    db: Session, actors: Actors, admin: User
) -> None:
    ticket = new_ticket(db, actors.requester)
    providers = fake_providers(notifier=FailingNotifier())
    when = ticket.created_at
    for wait in (0, 1, 2, 4, 8):
        when += timedelta(minutes=wait)
        process_batch(db, providers=providers, now=when)

    reasons = [e.safe_details_json["reason"] for e in events_of(db, ticket, EventType.ADMIN_ALERT)]
    assert "job_failed" in reasons
    assert [n.message_type for n in notifications_of(db, ticket)].count(MessageType.A6) >= 1
    # Puede haber un A10 por plazo vencido pero ninguno por el envío caído
    assert all("agotó sus reintentos" not in n.body for n in alerts_a10(db, ticket))


def test_cp19_escalar_avisa_al_admin_una_sola_vez(db: Session, actors: Actors, admin: User) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    for _ in range(3):
        # Cada vuelta es una reapertura. La segunda escala y la tercera ya no avisa de nuevo
        answer(db, ticket, actors.requester, ConfirmationAnswer.NO)
        ticket_service.start_work(db, ticket, actors.technician)
        ticket_service.propose_resolution(db, ticket, actors.technician, RESOLUTION_TEXT)

    (a10,) = alerts_a10(db, ticket)
    assert a10.recipient_user_id == admin.id
    assert "se reabrió por segunda vez" in a10.body
    (alert,) = events_of(db, ticket, EventType.ADMIN_ALERT)
    assert alert.safe_details_json["reason"] == "ticket_escalated"


# --- Cómo se ve ---------------------------------------------------------------------------------


def test_a10_en_telegram_lleva_titulo_y_motivo(db: Session, actors: Actors, admin: User) -> None:
    ticket = new_ticket(db, actors.requester)
    (a10,) = alert_service.alert_admins(
        db, ticket=ticket, reason=AlertReason.NO_ACTIVE_TECHNICIANS, correlation_id=uuid.uuid4()
    )

    text = format_message(
        OutgoingMessage(
            notification_id=a10.id,
            message_type=a10.message_type,
            body=a10.body,
            phone_e164=None,
            telegram_chat_id=1,
            ticket_code=ticket.public_code,
            ticket_title=ticket.title,
        )
    )

    assert "🚨 <b>Alerta para el administrador</b>" in text
    assert f"<b>{ticket.public_code}</b>" in text
    assert "no hay técnicos activos para asignarlo" in text
