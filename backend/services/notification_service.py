"""Notificaciones: se encolan en la transacción del cambio y el worker las entrega.

- Solo se notifica a quien puede recibir por el canal activo (RN-14): con Telegram, a quien
  vinculó su cuenta; con el simulador, a quien tiene `whatsapp_opt_in`.
- Cada notificación tiene `idempotency_key` y estado propio (RN-09).
- El estado solo avanza con la respuesta del proveedor o del simulador (regla 9).
- Si hay un redactor externo (GPT), redacta justo antes del primer envío; si falla o su texto
  no pasa la validación de la sección 13.2, se envía la plantilla (regla 6).
"""

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.integrations.base import MessageComposer, NotificationProvider, OutgoingMessage
from backend.models import Notification, OutboxJob, Ticket, User
from backend.models.enums import (
    ActorType,
    AlertReason,
    EventType,
    JobType,
    MessageType,
    NotificationChannel,
    NotificationStatus,
)
from backend.repositories import notification_repository, outbox_repository, user_repository
from backend.services import audit_service, message_service
from backend.services.uow import atomic

DELIVERABLE_STATUSES = (NotificationStatus.PENDING, NotificationStatus.RETRYING)


def current_channel() -> NotificationChannel:
    provider = get_settings().notification_provider
    if provider == "telegram":
        return NotificationChannel.TELEGRAM
    if provider == "whatsapp":
        return NotificationChannel.WHATSAPP
    return NotificationChannel.SIMULATED


def can_receive(recipient: User, channel: NotificationChannel) -> bool:
    """Por Telegram solo llega a quien vinculó su chat. Los demás canales usan el opt-in."""
    if channel == NotificationChannel.TELEGRAM:
        return recipient.telegram_chat_id is not None
    return recipient.whatsapp_opt_in


def enqueue(
    db: Session,
    *,
    ticket: Ticket,
    recipient: User,
    message_type: MessageType,
    correlation_id: uuid.UUID,
    attempt: int | None = None,
    reason: AlertReason | None = None,
) -> Notification | None:
    """Crea la notificación (PENDING) y su trabajo SEND_NOTIFICATION, sin confirmar.

    Devuelve None si el destinatario no puede recibir por el canal activo.
    """
    channel = current_channel()
    if not can_receive(recipient, channel):
        return None

    key = f"{ticket.id}:{message_type.value}:{recipient.id}:{correlation_id}"
    existing = notification_repository.get_by_idempotency_key(db, key)
    if existing is not None:
        return existing

    body = message_service.compose(
        message_type,
        message_service.MessageContext(
            code=ticket.public_code,
            first_name=message_service.first_name(recipient.full_name),
            attempt=attempt,
            reason=reason,
        ),
    )
    notification = notification_repository.add(
        db,
        Notification(
            ticket_id=ticket.id,
            channel=channel,
            recipient_user_id=recipient.id,
            message_type=message_type,
            body=body,
            status=NotificationStatus.PENDING,
            attempt_count=0,
            idempotency_key=key,
        ),
    )
    outbox_repository.add(
        db,
        OutboxJob(
            ticket_id=ticket.id,
            job_type=JobType.SEND_NOTIFICATION,
            payload_safe_json={
                "notification_id": notification.id,
                "ticket_id": ticket.id,
                "correlation_id": str(correlation_id),
            },
        ),
    )
    return notification


def deliver(
    db: Session,
    notification_id: int,
    provider: NotificationProvider,
    correlation_id: uuid.UUID,
    composer: MessageComposer | None = None,
) -> None:
    """Entrega una notificación (trabajo del worker). Repetirlo no reenvía lo ya enviado."""
    notification = notification_repository.get(db, notification_id)
    if notification is None or notification.status not in DELIVERABLE_STATUSES:
        return
    recipient = user_repository.get_by_id(db, notification.recipient_user_id)
    ticket = db.get(Ticket, notification.ticket_id)
    assert recipient is not None and ticket is not None

    composer_details: dict[str, str] = {"composer": "templates"}
    # Solo en el primer intento: un reintento reenvía el mismo texto, sin volver a llamar a GPT.
    if (
        composer is not None
        and composer.name != "templates"
        and notification.attempt_count == 0
        and notification.message_type not in message_service.TEMPLATE_ONLY
    ):
        notification.body, composer_details = _compose(composer, notification, ticket)

    message = OutgoingMessage(
        notification_id=notification.id,
        message_type=notification.message_type,
        body=notification.body,
        phone_e164=recipient.phone_e164 if recipient.whatsapp_opt_in else None,
        telegram_chat_id=recipient.telegram_chat_id,
        ticket_code=ticket.public_code,
        ticket_title=ticket.title,
    )
    try:
        result = provider.send(message)
    except Exception as exc:
        with atomic(db):
            notification.attempt_count += 1
            notification.status = NotificationStatus.RETRYING
            notification.last_error_code = type(exc).__name__[:50]
            audit_service.record_event(
                db,
                ticket=ticket,
                event_type=EventType.NOTIFICATION_FAILED,
                actor=None,
                actor_type=ActorType.INTEGRATION,
                correlation_id=correlation_id,
                details={
                    "notification_id": notification.id,
                    "error_code": notification.last_error_code,
                    "attempt": notification.attempt_count,
                },
            )
        raise

    with atomic(db):
        notification.attempt_count += 1
        notification.status = result.status
        notification.provider_message_id = result.provider_message_id
        notification.sent_at = utcnow()
        notification.last_error_code = None
        audit_service.record_event(
            db,
            ticket=ticket,
            event_type=EventType.NOTIFICATION_SENT,
            actor=None,
            actor_type=ActorType.INTEGRATION,
            correlation_id=correlation_id,
            details={
                "notification_id": notification.id,
                "message_type": notification.message_type.value,
                "channel": notification.channel.value,
                **composer_details,
            },
        )


def _compose(
    composer: MessageComposer, notification: Notification, ticket: Ticket
) -> tuple[str, dict[str, str]]:
    """Texto a enviar y cómo se obtuvo. Ante cualquier problema, la plantilla ya guardada."""
    request = message_service.compose_request(
        notification.message_type,
        ticket.public_code,
        ticket.status,
        attempt=notification.attempt_count + 1,
    )
    try:
        text = composer.compose(request)
    except Exception as exc:
        reason = "timeout" if isinstance(exc, TimeoutError) else "composer_error"
        return notification.body, {"composer": "templates", "composer_fallback": reason}
    rejection = message_service.validate_message(text, ticket.public_code, ticket.status)
    if rejection is not None:
        return notification.body, {"composer": "templates", "composer_fallback": rejection}
    return text, {"composer": composer.name}


def mark_failed(db: Session, notification_id: int, correlation_id: uuid.UUID) -> None:
    """Agotados los reintentos, la notificación queda FAILED (nunca 'entregada').

    Además avisa a los administradores con A6 para que revisen qué pasó.
    """
    notification = notification_repository.get(db, notification_id)
    if notification is None or notification.status not in DELIVERABLE_STATUSES:
        return
    notification.status = NotificationStatus.FAILED
    # Si lo que falló ya era un A6 no mandamos otro. Si no, una caída del canal
    # generaría avisos de avisos sin fin
    if notification.message_type != MessageType.A6:
        _alert_admins(db, notification, correlation_id)


def admins_to_alert(db: Session, ticket: Ticket) -> Sequence[User]:
    """Los admins activos de la facultad del ticket; si no hay ninguno, los superadmins.

    Así un aviso para el administrador nunca se pierde (A-8).
    """
    admins = user_repository.list_active_admins(db, ticket.unit_id)
    return admins or user_repository.list_active_superadmins(db)


def _alert_admins(db: Session, failed: Notification, correlation_id: uuid.UUID) -> None:
    ticket = db.get(Ticket, failed.ticket_id)
    assert ticket is not None
    for admin in admins_to_alert(db, ticket):
        enqueue(
            db,
            ticket=ticket,
            recipient=admin,
            message_type=MessageType.A6,
            correlation_id=correlation_id,
            attempt=failed.attempt_count,
        )
