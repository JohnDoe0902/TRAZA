"""Consultas de los indicadores del panel (sección 15). Solo leen."""

from collections.abc import Sequence

from sqlalchemy import ColumnElement, Row, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from backend.models import Classification, Notification, Ticket, TicketEvent
from backend.models.enums import EventType, NotificationStatus, TicketStatus


def count_tickets_by(db: Session, column: InstrumentedAttribute) -> dict:
    """Tickets agrupados por una columna. Los sin valor quedan con la clave None."""
    query = select(column, func.count(Ticket.id)).group_by(column)
    return {value: total for value, total in db.execute(query).all()}


def count_tickets(db: Session, *conditions: ColumnElement[bool]) -> int:
    return db.scalar(select(func.count(Ticket.id)).where(*conditions)) or 0


def has_event(event_type: EventType) -> ColumnElement[bool]:
    """Condición: el ticket tiene en su bitácora al menos un evento de ese tipo."""
    return (
        select(TicketEvent.id)
        .where(TicketEvent.ticket_id == Ticket.id, TicketEvent.event_type == event_type)
        .exists()
    )


def average_seconds_since_creation(
    db: Session, moment: InstrumentedAttribute, *conditions: ColumnElement[bool]
) -> float | None:
    """Tiempo medio entre el registro y `moment`. None si ningún ticket llegó a ese momento."""
    elapsed = func.extract("epoch", moment - Ticket.created_at)
    value = db.scalar(select(func.avg(elapsed)).where(moment.is_not(None), *conditions))
    return None if value is None else float(value)


def count_classifications_by_provider(db: Session) -> dict:
    query = select(Classification.provider, func.count(Classification.id)).group_by(
        Classification.provider
    )
    return {provider: total for provider, total in db.execute(query).all()}


def count_fallbacks_by_reason(db: Session, provider: str) -> Sequence[Row]:
    """Filas (motivo, total, por cuota) de las veces que ese proveedor cayó a reglas."""
    details = TicketEvent.safe_details_json
    reason = details["reason"].astext.label("reason")
    query = (
        select(reason, func.count(TicketEvent.id), func.count(details["quota"].astext))
        .where(
            TicketEvent.event_type == EventType.CLASSIFICATION_FALLBACK,
            details["failed_provider"].astext == provider,
        )
        .group_by(reason)
    )
    return db.execute(query).all()


def count_failed_notifications(db: Session) -> int:
    query = select(func.count(Notification.id)).where(
        Notification.status == NotificationStatus.FAILED
    )
    return db.scalar(query) or 0


def open_ticket_codes(db: Session, condition: ColumnElement[bool], limit: int) -> Sequence[str]:
    """Los tickets sin cerrar que cumplen la condición, del más antiguo al más nuevo."""
    query = (
        select(Ticket.public_code)
        .where(Ticket.status != TicketStatus.CERRADO, condition)
        .order_by(Ticket.created_at, Ticket.id)
        .limit(limit)
    )
    return db.scalars(query).all()


def failed_notification_codes(db: Session, limit: int) -> Sequence[str]:
    query = (
        select(Ticket.public_code)
        .join(Notification, Notification.ticket_id == Ticket.id)
        .where(Notification.status == NotificationStatus.FAILED)
        .group_by(Ticket.public_code)
        .order_by(Ticket.public_code)
        .limit(limit)
    )
    return db.scalars(query).all()
