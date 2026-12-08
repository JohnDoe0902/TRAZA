"""Reglas de prioridad y plazos por facultad, con su historial (C-7, D-94).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-07

- priority_rules: la matriz impacto × urgencia de cada facultad. Una celda por combinación.
- sla_policies: el plazo en minutos de cada prioridad por facultad. Debe ser mayor que 0.
- rule_changes: cada versión de las reglas de una facultad (quién, antes y después). Es de
  solo inserción, como ticket_events.
- ticket_events: índice (event_type, created_at) para el panel (D-88).

La FISI recibe la matriz de la sección 7.1 y los plazos que hoy da la configuración
(SLA_*_MINUTES), así que nada cambia de comportamiento. Esa carga queda como versión 1 de
la FISI. Igual que los enums, la matriz se copia aquí a propósito: si después cambia
priority_rules.py, esta migración debe seguir cargando lo que había.
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from backend.core.config import get_settings

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_UNIT_CODE = "FISI"
IMPACTS = ("INDIVIDUAL", "EQUIPO", "AREA")
URGENCIES = ("BAJA", "MEDIA", "ALTA")
PRIORITIES = ("BAJA", "MEDIA", "ALTA", "CRITICA")

# Sección 7.1: impacto → urgencia → prioridad
INITIAL_MATRIX = {
    "INDIVIDUAL": {"BAJA": "BAJA", "MEDIA": "MEDIA", "ALTA": "ALTA"},
    "EQUIPO": {"BAJA": "MEDIA", "MEDIA": "ALTA", "ALTA": "ALTA"},
    "AREA": {"BAJA": "ALTA", "MEDIA": "ALTA", "ALTA": "CRITICA"},
}


def _check_in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _initial_deadlines() -> dict[str, int]:
    settings = get_settings()
    return {
        "CRITICA": settings.sla_critica_minutes,
        "ALTA": settings.sla_alta_minutes,
        "MEDIA": settings.sla_media_minutes,
        "BAJA": settings.sla_baja_minutes,
    }


def _common_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def _create_tables() -> tuple[sa.Table, sa.Table, sa.Table]:
    priority_rules = op.create_table(
        "priority_rules",
        sa.Column("unit_id", sa.Integer(), nullable=False),
        sa.Column("impact", sa.String(10), nullable=False),
        sa.Column("urgency", sa.String(5), nullable=False),
        sa.Column("priority", sa.String(7), nullable=False),
        *_common_columns(),
        sa.CheckConstraint(_check_in("impact", IMPACTS), name=op.f("ck_priority_rules_impact")),
        sa.CheckConstraint(_check_in("urgency", URGENCIES), name=op.f("ck_priority_rules_urgency")),
        sa.CheckConstraint(
            _check_in("priority", PRIORITIES), name=op.f("ck_priority_rules_priority")
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["units.id"], name=op.f("fk_priority_rules_unit_id_units")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_priority_rules")),
        sa.UniqueConstraint(
            "unit_id", "impact", "urgency", name=op.f("uq_priority_rules_unit_id_impact_urgency")
        ),
    )
    sla_policies = op.create_table(
        "sla_policies",
        sa.Column("unit_id", sa.Integer(), nullable=False),
        sa.Column("priority", sa.String(7), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        *_common_columns(),
        sa.CheckConstraint(
            _check_in("priority", PRIORITIES), name=op.f("ck_sla_policies_priority")
        ),
        sa.CheckConstraint("minutes > 0", name=op.f("ck_sla_policies_minutes_positive")),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["units.id"], name=op.f("fk_sla_policies_unit_id_units")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sla_policies")),
        sa.UniqueConstraint("unit_id", "priority", name=op.f("uq_sla_policies_unit_id_priority")),
    )
    rule_changes = op.create_table(
        "rule_changes",
        sa.Column("unit_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=True),
        sa.Column("before_json", postgresql.JSONB(), nullable=True),
        sa.Column("after_json", postgresql.JSONB(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        *_common_columns(),
        sa.CheckConstraint("version > 0", name=op.f("ck_rule_changes_version_positive")),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["users.id"], name=op.f("fk_rule_changes_changed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["units.id"], name=op.f("fk_rule_changes_unit_id_units")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_changes")),
        sa.UniqueConstraint("unit_id", "version", name=op.f("uq_rule_changes_unit_id_version")),
    )
    return priority_rules, sla_policies, rule_changes


def _make_rule_changes_append_only() -> None:
    op.execute(
        """
        CREATE FUNCTION rule_changes_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'rule_changes es solo de inserción: % no permitido', TG_OP;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER rule_changes_no_update_delete
        BEFORE UPDATE OR DELETE ON rule_changes
        FOR EACH ROW EXECUTE FUNCTION rule_changes_append_only()
        """
    )
    op.execute(
        """
        CREATE TRIGGER rule_changes_no_truncate
        BEFORE TRUNCATE ON rule_changes
        FOR EACH STATEMENT EXECUTE FUNCTION rule_changes_append_only()
        """
    )


def upgrade() -> None:
    priority_rules, sla_policies, rule_changes = _create_tables()
    _make_rule_changes_append_only()
    op.create_index(
        op.f("ix_ticket_events_event_type_created_at"),
        "ticket_events",
        ["event_type", "created_at"],
    )

    unit_id = op.get_bind().scalar(
        sa.text("SELECT id FROM units WHERE code = :code"), {"code": DEFAULT_UNIT_CODE}
    )
    deadlines = _initial_deadlines()
    op.bulk_insert(
        priority_rules,
        [
            {"unit_id": unit_id, "impact": impact, "urgency": urgency, "priority": priority}
            for impact, row in INITIAL_MATRIX.items()
            for urgency, priority in row.items()
        ],
    )
    op.bulk_insert(
        sla_policies,
        [
            {"unit_id": unit_id, "priority": priority, "minutes": minutes}
            for priority, minutes in deadlines.items()
        ],
    )
    # La carga inicial es la versión 1 de la FISI. La hizo el sistema, no una persona
    op.bulk_insert(
        rule_changes,
        [
            {
                "unit_id": unit_id,
                "version": 1,
                "changed_by": None,
                "before_json": None,
                "after_json": {"matrix": INITIAL_MATRIX, "deadlines": deadlines},
                "correlation_id": uuid.uuid4(),
            }
        ],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_ticket_events_event_type_created_at"), table_name="ticket_events")
    op.drop_table("rule_changes")
    op.execute("DROP FUNCTION IF EXISTS rule_changes_append_only()")
    op.drop_table("sla_policies")
    op.drop_table("priority_rules")
