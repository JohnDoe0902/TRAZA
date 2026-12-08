from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import Attachment


def add(db: Session, attachment: Attachment) -> Attachment:
    db.add(attachment)
    db.flush()
    return attachment


def list_for_ticket(db: Session, ticket_id: int) -> Sequence[Attachment]:
    query = select(Attachment).where(Attachment.ticket_id == ticket_id).order_by(Attachment.id)
    return db.scalars(query).all()


def count_for_ticket(db: Session, ticket_id: int) -> int:
    query = select(func.count(Attachment.id)).where(Attachment.ticket_id == ticket_id)
    return db.scalar(query) or 0


def get_for_ticket(db: Session, ticket_id: int, attachment_id: int) -> Attachment | None:
    """El adjunto solo si es de ese ticket: el permiso se revisa sobre el ticket."""
    query = select(Attachment).where(
        Attachment.id == attachment_id, Attachment.ticket_id == ticket_id
    )
    return db.scalar(query)
