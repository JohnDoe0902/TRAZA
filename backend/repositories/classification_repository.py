from collections.abc import Sequence

from sqlalchemy import Row, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from backend.models import Classification, Ticket
from backend.models.enums import ClassificationProvider


def add(db: Session, classification: Classification) -> Classification:
    db.add(classification)
    db.flush()
    return classification


def latest_for_ticket(db: Session, ticket_id: int) -> Classification | None:
    query = select(Classification).where(Classification.ticket_id == ticket_id)
    return db.scalars(query.order_by(Classification.id.desc())).first()


def recent_validated(db: Session, *, exclude_ticket_id: int, limit: int) -> Sequence[Row]:
    """La última corrección del administrador de cada ticket, de la más nueva a la más vieja."""
    latest = (
        select(Classification.id)
        .ext(distinct_on(Classification.ticket_id))
        .where(
            Classification.provider == ClassificationProvider.MANUAL,
            Classification.ticket_id != exclude_ticket_id,
        )
        .order_by(Classification.ticket_id, Classification.id.desc())
    )
    query = (
        select(Classification, Ticket.title, Ticket.description)
        .join(Ticket, Ticket.id == Classification.ticket_id)
        .where(Classification.id.in_(latest))
        .order_by(Classification.id.desc())
        .limit(limit)
    )
    return db.execute(query).all()
