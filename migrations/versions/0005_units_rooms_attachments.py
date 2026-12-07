"""Contrato de la V2: facultades, superadmin, aulas y adjuntos (A-7, D-93).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-07

- units: las facultades. Se crea la FISI y se le asignan los usuarios y tickets existentes.
- users.unit_id: obligatorio salvo para el superadmin (CHECK ck_users_unit_required).
- tickets.unit_id: obligatorio. Es la facultad del solicitante al registrar el ticket.
- users.role acepta SUPERADMIN. El valor del enum y sus permisos llegan con A-8.
- rooms: aulas de cada facultad para el QR (A-10). El código no se repite en una facultad.
- attachments: datos de los adjuntos de un ticket (A-11). El archivo va en el disco.

Las reglas y los plazos por facultad van en la 0006 (D-94). Quedan fuera el horario, los
feriados y las sesiones de Telegram de la hoja de ruta: nadie los va a usar antes del
congelamiento (D-93).

El downgrade falla si ya hay un superadmin, porque borrarlo sería perder datos.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_UNIT_CODE = "FISI"
DEFAULT_UNIT_NAME = "Facultad de Ingeniería de Sistemas e Informática"

OLD_ROLES = ("REQUESTER", "TECHNICIAN", "ADMIN")
NEW_ROLES = (*OLD_ROLES, "SUPERADMIN")


def _replace_role_check(values: tuple[str, ...]) -> None:
    # op.f() marca el nombre como final y así la convención no le pone el prefijo dos veces
    name = op.f("ck_users_role")
    allowed = ", ".join(f"'{v}'" for v in values)
    op.drop_constraint(name, "users", type_="check")
    op.create_check_constraint(name, "users", f"role IN ({allowed})")


def _add_unit_column(table: str) -> None:
    op.add_column(table, sa.Column("unit_id", sa.Integer(), nullable=True))
    op.execute(
        sa.text(
            f"UPDATE {table} SET unit_id = (SELECT id FROM units WHERE code = :code)"
        ).bindparams(code=DEFAULT_UNIT_CODE)
    )
    op.create_foreign_key(op.f(f"fk_{table}_unit_id_units"), table, "units", ["unit_id"], ["id"])
    op.create_index(op.f(f"ix_{table}_unit_id"), table, ["unit_id"])


def upgrade() -> None:
    units = op.create_table(
        "units",
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_units")),
        sa.UniqueConstraint("code", name=op.f("uq_units_code")),
    )
    op.bulk_insert(units, [{"code": DEFAULT_UNIT_CODE, "name": DEFAULT_UNIT_NAME}])

    _add_unit_column("users")
    op.create_check_constraint(
        op.f("ck_users_unit_required"), "users", "unit_id IS NOT NULL OR role = 'SUPERADMIN'"
    )
    _replace_role_check(NEW_ROLES)

    _add_unit_column("tickets")
    op.alter_column("tickets", "unit_id", existing_type=sa.Integer(), nullable=False)

    op.create_table(
        "rooms",
        sa.Column("unit_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["unit_id"], ["units.id"], name=op.f("fk_rooms_unit_id_units")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rooms")),
        sa.UniqueConstraint("unit_id", "code", name=op.f("uq_rooms_unit_id_code")),
    )

    op.create_table(
        "attachments",
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.String(255), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_attachments_size_positive")),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.id"], name=op.f("fk_attachments_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["tickets.id"], name=op.f("fk_attachments_ticket_id_tickets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attachments")),
        sa.UniqueConstraint("storage_path", name=op.f("uq_attachments_storage_path")),
    )
    op.create_index(op.f("ix_attachments_ticket_id"), "attachments", ["ticket_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_attachments_ticket_id"), table_name="attachments")
    op.drop_table("attachments")
    op.drop_table("rooms")

    for table in ("tickets", "users"):
        op.drop_index(op.f(f"ix_{table}_unit_id"), table_name=table)
        op.drop_constraint(op.f(f"fk_{table}_unit_id_units"), table, type_="foreignkey")
    op.drop_column("tickets", "unit_id")

    _replace_role_check(OLD_ROLES)
    op.drop_constraint(op.f("ck_users_unit_required"), "users", type_="check")
    op.drop_column("users", "unit_id")
    op.drop_table("units")
