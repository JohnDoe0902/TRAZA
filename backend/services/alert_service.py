"""Alertas al administrador (B-1).

Toda alerta deja el evento ADMIN_ALERT y encola un aviso A10 para cada administrador activo
que puede recibir por el canal del momento. Todo va en la transacción de quien la llama, así
que la alerta y el cambio que la provocó se guardan juntos o no se guarda ninguno.
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from backend.models import Notification, Ticket
from backend.models.enums import AlertReason, EventType, MessageType
from backend.repositories import user_repository
from backend.services import audit_service, notification_service


def alert_admins(
    db: Session,
    *,
    ticket: Ticket,
    reason: AlertReason,
    correlation_id: uuid.UUID,
    details: dict[str, Any] | None = None,
    notify: bool = True,
) -> list[Notification]:
    """Registra la alerta y avisa a los administradores. Devuelve los avisos encolados.

    Con `notify=False` solo queda el evento. Sirve cuando otro aviso ya cubre el caso.
    """
    audit_service.record_event(
        db,
        ticket=ticket,
        event_type=EventType.ADMIN_ALERT,
        actor=None,
        correlation_id=correlation_id,
        details={"reason": reason.value, **(details or {})},
    )
    if not notify:
        return []
    notifications = []
    for admin in user_repository.list_active_admins(db):
        notification = notification_service.enqueue(
            db,
            ticket=ticket,
            recipient=admin,
            message_type=MessageType.A10,
            correlation_id=correlation_id,
            reason=reason,
        )
        if notification is not None:
            notifications.append(notification)
    return notifications
