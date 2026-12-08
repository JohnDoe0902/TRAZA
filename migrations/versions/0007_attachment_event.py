"""Adjuntos: la bitácora acepta ATTACHMENT_ADDED (A-11, D-99).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-07

La tabla attachments ya existe desde la 0005. Aquí solo se agrega el tipo de evento que
deja la foto en la bitácora. Igual que en la 0004, los valores se copian a propósito y el
downgrade falla si ya hay eventos ATTACHMENT_ADDED, porque borrarlos sería perder historial.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_EVENT_TYPES = (
    "TICKET_CREATED",
    "TICKET_CLASSIFIED",
    "CLASSIFICATION_FALLBACK",
    "CLASSIFICATION_VALIDATED",
    "TICKET_ASSIGNED",
    "TICKET_STATUS_CHANGED",
    "RESOLUTION_PROPOSED",
    "CONFIRMATION_REQUESTED",
    "CONFIRMATION_ACCEPTED",
    "CONFIRMATION_REJECTED",
    "TICKET_REOPENED",
    "CONFIRMATION_REMINDER",
    "ADMIN_ALERT",
    "NOTIFICATION_SENT",
    "NOTIFICATION_FAILED",
    "SLA_BREACHED",
    "DUPLICATE_ANSWER_IGNORED",
    "TICKET_CLOSED_BY_ADMIN",
    "TICKET_ESCALATED",
    "ACCESS_DENIED",
)
NEW_EVENT_TYPES = (*OLD_EVENT_TYPES, "ATTACHMENT_ADDED")


def _replace_check(values: tuple[str, ...]) -> None:
    # op.f() marca el nombre como final y así la convención no le pone el prefijo dos veces
    name = op.f("ck_ticket_events_event_type")
    allowed = ", ".join(f"'{v}'" for v in values)
    op.drop_constraint(name, "ticket_events", type_="check")
    op.create_check_constraint(name, "ticket_events", f"event_type IN ({allowed})")


def upgrade() -> None:
    _replace_check(NEW_EVENT_TYPES)


def downgrade() -> None:
    _replace_check(OLD_EVENT_TYPES)
