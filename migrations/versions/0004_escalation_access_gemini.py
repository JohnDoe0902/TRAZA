"""Contrato de la Etapa 1: escalamiento, accesos indebidos, Gemini y aviso A10 (D-62).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06

- tickets.escalated_at: cuándo se escaló el ticket por reaperturas repetidas (A-3, CP-19).
- ticket_events.event_type acepta TICKET_ESCALATED y ACCESS_DENIED (A-2 y A-3).
- classifications.provider acepta gemini (C-2 de Fabrizio).
- notifications.message_type acepta A10, la alerta al administrador (B-1 de Johan). La
  columna pasa de VARCHAR(2) a VARCHAR(3) porque "A10" tiene tres caracteres.

Igual que en la 0001 y la 0003 los valores de los enums se copian aquí a propósito.
El downgrade falla si ya hay filas con alguno de los valores nuevos. Es lo esperado
porque borrarlas sería perder historial.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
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
)
NEW_EVENT_TYPES = (*OLD_EVENT_TYPES, "TICKET_ESCALATED", "ACCESS_DENIED")
OLD_PROVIDERS = ("openai", "rules", "mock", "manual")
NEW_PROVIDERS = (*OLD_PROVIDERS, "gemini")
OLD_MESSAGE_TYPES = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9")
NEW_MESSAGE_TYPES = (*OLD_MESSAGE_TYPES, "A10")

# (tabla, columna) de cada CHECK que cambia. El nombre sale de la convención ck_<tabla>_<col>
ENUM_CHECKS = {
    ("ticket_events", "event_type"): (OLD_EVENT_TYPES, NEW_EVENT_TYPES),
    ("classifications", "provider"): (OLD_PROVIDERS, NEW_PROVIDERS),
    ("notifications", "message_type"): (OLD_MESSAGE_TYPES, NEW_MESSAGE_TYPES),
}


def _replace_check(table: str, column: str, values: tuple[str, ...]) -> None:
    # op.f() marca el nombre como final y así la convención no le pone el prefijo dos veces
    name = op.f(f"ck_{table}_{column}")
    allowed = ", ".join(f"'{v}'" for v in values)
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, f"{column} IN ({allowed})")


def upgrade() -> None:
    op.add_column("tickets", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True))
    # La columna nació como VARCHAR(2) (A1…A9) y "A10" tiene tres caracteres
    op.alter_column(
        "notifications",
        "message_type",
        type_=sa.String(3),
        existing_type=sa.String(2),
        existing_nullable=False,
    )
    for (table, column), (_, new_values) in ENUM_CHECKS.items():
        _replace_check(table, column, new_values)


def downgrade() -> None:
    for (table, column), (old_values, _) in ENUM_CHECKS.items():
        _replace_check(table, column, old_values)
    op.alter_column(
        "notifications",
        "message_type",
        type_=sa.String(2),
        existing_type=sa.String(3),
        existing_nullable=False,
    )
    op.drop_column("tickets", "escalated_at")
