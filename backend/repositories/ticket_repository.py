from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Exists, Select, and_, case, exists, or_, select
from sqlalchemy.orm import Session, selectinload

from backend.models import Confirmation, Ticket, TicketEvent, ticket_code_seq
from backend.models.enums import Category, EventType, Priority, TicketStatus


def next_code_number(db: Session) -> int:
    """Siguiente valor de `ticket_code_seq`. `nextval` es atómico entre conexiones."""
    return int(db.scalar(select(ticket_code_seq.next_value())))


def add(db: Session, ticket: Ticket) -> Ticket:
    db.add(ticket)
    db.flush()
    return ticket


def get_by_id(db: Session, ticket_id: int) -> Ticket | None:
    return db.get(Ticket, ticket_id)


def get_by_code(db: Session, public_code: str) -> Ticket | None:
    return db.scalar(select(Ticket).where(Ticket.public_code == public_code))


def exists_with_title(db: Session, title: str) -> bool:
    return db.scalar(select(exists().where(Ticket.title == title))) or False


def _in_units(query: Select, unit_ids: Collection[int] | None) -> Select:
    """Solo los tickets de esas facultades. `None` = todas (lo que ve el superadmin)."""
    return query if unit_ids is None else query.where(Ticket.unit_id.in_(unit_ids))


def list_tickets(
    db: Session,
    *,
    requester_id: int | None = None,
    technician_id: int | None = None,
    unit_ids: Collection[int] | None = None,
    status: TicketStatus | None = None,
    priority: Priority | None = None,
    review_required: bool | None = None,
) -> Sequence[Ticket]:
    query = _in_units(select(Ticket), unit_ids)
    if requester_id is not None:
        query = query.where(Ticket.requester_id == requester_id)
    if technician_id is not None:
        query = query.where(Ticket.assigned_technician_id == technician_id)
    if status is not None:
        query = query.where(Ticket.status == status)
    if priority is not None:
        query = query.where(Ticket.priority == priority)
    if review_required is not None:
        query = query.where(Ticket.review_required.is_(review_required))
    return db.scalars(query.order_by(Ticket.created_at.desc(), Ticket.id.desc())).all()


@dataclass(frozen=True)
class InboxFilters:
    """Filtros de la bandeja del administrador. Los valores vacíos no filtran."""

    status: TicketStatus | None = None
    priority: Priority | None = None
    category: Category | None = None
    technician_id: int | None = None
    unassigned: bool = False
    escalated: bool = False
    sla_breached: bool = False
    review_required: bool = False


# Orden de urgencia de la bandeja: crítica primero, sin clasificar al final
_PRIORITY_RANK = case(
    {Priority.CRITICA: 0, Priority.ALTA: 1, Priority.MEDIA: 2, Priority.BAJA: 3},
    value=Ticket.priority,
    else_=4,
)


def list_for_inbox(
    db: Session, filters: InboxFilters, *, unit_ids: Collection[int] | None
) -> Sequence[Ticket]:
    """Tickets de la bandeja, lo que pide atención primero. `unit_ids=None`: todas las facultades.

    Orden: abiertos antes que cerrados; dentro de ellos, escalados, luego con plazo vencido,
    luego por prioridad y por fecha (más reciente primero). Trae solicitante y técnico en
    la misma consulta para no hacer una por fila.
    """
    query = _in_units(select(Ticket), unit_ids).options(
        selectinload(Ticket.requester),
        selectinload(Ticket.assigned_technician),
        selectinload(Ticket.unit),
    )
    if filters.status is not None:
        query = query.where(Ticket.status == filters.status)
    if filters.priority is not None:
        query = query.where(Ticket.priority == filters.priority)
    if filters.category is not None:
        query = query.where(Ticket.category == filters.category)
    if filters.unassigned:
        query = query.where(Ticket.assigned_technician_id.is_(None))
    elif filters.technician_id is not None:
        query = query.where(Ticket.assigned_technician_id == filters.technician_id)
    if filters.escalated:
        query = query.where(Ticket.escalated_at.is_not(None))
    if filters.sla_breached:
        query = query.where(Ticket.sla_breached_at.is_not(None))
    if filters.review_required:
        query = query.where(Ticket.review_required.is_(True))
    return db.scalars(
        query.order_by(
            Ticket.status == TicketStatus.CERRADO,
            Ticket.escalated_at.is_(None),
            Ticket.sla_breached_at.is_(None),
            _PRIORITY_RANK,
            Ticket.created_at.desc(),
            Ticket.id.desc(),
        )
    ).all()


def list_sla_due(db: Session, cutoffs: Mapping[tuple[int, Priority], datetime]) -> Sequence[Ticket]:
    """Tickets cuyo plazo de primera atención ya venció y aún no se registró.

    `cutoffs` dice para cada facultad y prioridad desde cuándo se considera vencido (C-7).
    Así la base filtra todo en una consulta en vez de traer los tickets y revisarlos uno por
    uno. Las facultades con el mismo corte van juntas para que la consulta no crezca con ellas.
    """
    units_by_cutoff: dict[tuple[Priority, datetime], list[int]] = {}
    for (unit_id, priority), cutoff in cutoffs.items():
        units_by_cutoff.setdefault((priority, cutoff), []).append(unit_id)
    if not units_by_cutoff:
        return []
    overdue = or_(
        *(
            and_(
                Ticket.priority == priority,
                Ticket.created_at <= cutoff,
                Ticket.unit_id.in_(unit_ids),
            )
            for (priority, cutoff), unit_ids in units_by_cutoff.items()
        )
    )
    query = select(Ticket).where(
        overdue,
        Ticket.first_response_at.is_(None),
        Ticket.sla_breached_at.is_(None),
        Ticket.status != TicketStatus.CERRADO,
    )
    return db.scalars(query.order_by(Ticket.created_at, Ticket.id)).all()


def list_reminder_due(db: Session, requested_before: datetime) -> Sequence[Ticket]:
    """Tickets que esperan confirmación desde antes de `requested_before` sin respuesta ni
    recordatorio en su ronda actual. Todo en una consulta con EXISTS sobre la bitácora."""
    current_round = Ticket.reopen_count + 1

    def event_of_round(event_type: EventType) -> Exists:
        return exists().where(
            TicketEvent.ticket_id == Ticket.id,
            TicketEvent.event_type == event_type,
            TicketEvent.safe_details_json["confirmation_round"].as_integer() == current_round,
        )

    answered = exists().where(
        Confirmation.ticket_id == Ticket.id,
        Confirmation.confirmation_round == current_round,
    )
    asked_long_ago = event_of_round(EventType.CONFIRMATION_REQUESTED).where(
        TicketEvent.created_at <= requested_before
    )
    query = select(Ticket).where(
        Ticket.status == TicketStatus.PENDIENTE_CONFIRMACION,
        asked_long_ago,
        ~event_of_round(EventType.CONFIRMATION_REMINDER),
        ~answered,
    )
    return db.scalars(query.order_by(Ticket.id)).all()


def lock_for_update(db: Session, ticket_id: int) -> Ticket | None:
    """Bloquea la fila del ticket; None si otro proceso ya la tiene (SKIP LOCKED)."""
    query = (
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    return db.scalar(query)
