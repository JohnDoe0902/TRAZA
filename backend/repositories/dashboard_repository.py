"""Consultas de los indicadores del panel (sección 15). Solo leen.

Las que reciben `where` se limitan a los tickets que cumplen esas condiciones.
"""

from collections.abc import Collection, Sequence
from datetime import date, datetime

from sqlalchemy import ColumnElement, Float, Row, Select, cast, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from backend.models import Classification, Notification, Ticket, TicketEvent
from backend.models.enums import (
    Category,
    ClassificationProvider,
    EventType,
    NotificationStatus,
    Priority,
    TicketStatus,
)

Where = Sequence[ColumnElement[bool]]


def ticket_conditions(
    *,
    created_from: datetime | None = None,
    created_before: datetime | None = None,
    priority: Priority | None = None,
    category: Category | None = None,
    unit_ids: Collection[int] | None = None,
) -> list[ColumnElement[bool]]:
    candidates = (
        (unit_ids, lambda: Ticket.unit_id.in_(unit_ids)),
        (created_from, lambda: Ticket.created_at >= created_from),
        (created_before, lambda: Ticket.created_at < created_before),
        (priority, lambda: Ticket.priority == priority),
        (category, lambda: Ticket.category == category),
    )
    return [condition() for value, condition in candidates if value is not None]


def _of_tickets(query: Select, ticket_id: InstrumentedAttribute, where: Where) -> Select:
    """Une con tickets solo si hay filtros: sin ellos la clave foránea ya basta y la unión
    obliga a PostgreSQL a buscar cada ticket (medido en D-88)."""
    if not where:
        return query
    return query.join(Ticket, Ticket.id == ticket_id).where(*where)


def count_tickets_by(db: Session, column: InstrumentedAttribute, where: Where = ()) -> dict:
    """Tickets agrupados por una columna. Los sin valor quedan con la clave None."""
    query = select(column, func.count(Ticket.id)).where(*where).group_by(column)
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


def count_by_day(
    db: Session,
    moment: InstrumentedAttribute,
    timezone: str,
    start: datetime,
    before: datetime,
    where: Where = (),
) -> dict[date, int]:
    """Tickets por día local según `moment` (registro o cierre), entre `start` y `before`."""
    day = func.date(func.timezone(timezone, moment)).label("day")
    query = (
        select(day, func.count(Ticket.id))
        .where(moment >= start, moment < before, *where)
        .group_by(day)
    )
    return {value: total for value, total in db.execute(query).all()}


def first_created_at(db: Session, where: Where = ()) -> datetime | None:
    return db.scalar(select(func.min(Ticket.created_at)).where(*where))


def count_classifications_by_provider(db: Session, where: Where = ()) -> dict:
    query = _of_tickets(
        select(Classification.provider, func.count(Classification.id)),
        Classification.ticket_id,
        where,
    ).group_by(Classification.provider)
    return {provider: total for provider, total in db.execute(query).all()}


def classifications_of_reviewed_tickets(db: Session, where: Where = ()) -> Sequence[Row]:
    """Todas las clasificaciones de los tickets que el administrador validó o corrigió."""
    reviewed = select(Classification.ticket_id).where(
        Classification.provider == ClassificationProvider.MANUAL
    )
    query = (
        select(
            Classification.ticket_id,
            Classification.provider,
            Classification.category_suggested,
            Classification.impact_suggested,
            Classification.urgency_suggested,
        )
        .join(Ticket, Ticket.id == Classification.ticket_id)
        .where(Classification.ticket_id.in_(reviewed), *where)
        .order_by(Classification.ticket_id, Classification.id)
    )
    return db.execute(query).all()


def _fallbacks_of(provider: str) -> list[ColumnElement[bool]]:
    return [
        TicketEvent.event_type == EventType.CLASSIFICATION_FALLBACK,
        TicketEvent.safe_details_json["failed_provider"].astext == provider,
    ]


def count_fallbacks_by_reason(db: Session, provider: str, where: Where = ()) -> Sequence[Row]:
    """Filas (motivo, total, por cuota) de las veces que ese proveedor cayó a reglas."""
    details = TicketEvent.safe_details_json
    reason = details["reason"].astext.label("reason")
    query = _of_tickets(
        select(reason, func.count(TicketEvent.id), func.count(details["quota"].astext)),
        TicketEvent.ticket_id,
        where,
    )
    query = query.where(*_fallbacks_of(provider)).group_by(reason)
    return db.execute(query).all()


def recent_fallbacks(db: Session, provider: str, limit: int, where: Where = ()) -> Sequence[Row]:
    details = TicketEvent.safe_details_json
    query = (
        select(
            Ticket.public_code,
            TicketEvent.created_at,
            details["reason"].astext,
            details["quota"].astext,
            TicketEvent.correlation_id,
        )
        .join(Ticket, Ticket.id == TicketEvent.ticket_id)
        .where(*_fallbacks_of(provider), *where)
        .order_by(TicketEvent.id.desc())
        .limit(limit)
    )
    return db.execute(query).all()


def ai_calls_by_model(db: Session, provider: str, where: Where = ()) -> Sequence[Row]:
    """Llamadas registradas, pedidos y tokens por modelo (van en TICKET_CLASSIFIED)."""
    ai = TicketEvent.safe_details_json["ai"]
    model = ai["model"].astext.label("model")

    def total(key: str) -> ColumnElement:
        return func.coalesce(func.sum(cast(ai[key].astext, Float)), 0)

    query = _of_tickets(
        select(
            model,
            func.count(TicketEvent.id),
            total("requests"),
            total("input_tokens"),
            total("output_tokens"),
            total("total_tokens"),
        ),
        TicketEvent.ticket_id,
        where,
    )
    query = query.where(
        TicketEvent.event_type == EventType.TICKET_CLASSIFIED,
        ai["provider"].astext == provider,
    ).group_by(model)
    return db.execute(query).all()


def ai_latency(db: Session, provider: str, where: Where = ()) -> Row:
    """(media, P50, P95, P99) en milisegundos. Todo None si no hay llamadas registradas."""
    ai = TicketEvent.safe_details_json["ai"]
    latency = cast(ai["latency_ms"].astext, Float)
    query = _of_tickets(
        select(
            func.avg(latency),
            *(func.percentile_cont(share).within_group(latency) for share in (0.5, 0.95, 0.99)),
        ).select_from(TicketEvent),
        TicketEvent.ticket_id,
        where,
    )
    query = query.where(
        TicketEvent.event_type == EventType.TICKET_CLASSIFIED,
        ai["provider"].astext == provider,
    )
    return db.execute(query).one()


def count_failed_notifications(db: Session, where: Where = ()) -> int:
    query = _of_tickets(select(func.count(Notification.id)), Notification.ticket_id, where)
    query = query.where(Notification.status == NotificationStatus.FAILED)
    return db.scalar(query) or 0


def open_ticket_codes(
    db: Session, condition: ColumnElement[bool], limit: int, where: Where = ()
) -> Sequence[str]:
    """Los tickets sin cerrar que cumplen la condición, del más antiguo al más nuevo."""
    query = (
        select(Ticket.public_code)
        .where(Ticket.status != TicketStatus.CERRADO, condition, *where)
        .order_by(Ticket.created_at, Ticket.id)
        .limit(limit)
    )
    return db.scalars(query).all()


def failed_notification_codes(db: Session, limit: int, where: Where = ()) -> Sequence[str]:
    query = (
        select(Ticket.public_code)
        .join(Notification, Notification.ticket_id == Ticket.id)
        .where(Notification.status == NotificationStatus.FAILED, *where)
        .group_by(Ticket.public_code)
        .order_by(Ticket.public_code)
        .limit(limit)
    )
    return db.scalars(query).all()
