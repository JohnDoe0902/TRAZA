import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, CommonColumnsMixin


class RuleChange(CommonColumnsMixin, Base):
    """Cada versión de las reglas de una facultad: quién la guardó, antes y después (C-7).

    Solo inserción, como `ticket_events`: un trigger en la base rechaza UPDATE, DELETE y
    TRUNCATE. La versión vigente de una facultad es la mayor `version` que tenga aquí.
    `after_json` tiene la forma
    `{"matrix": {"<IMPACT>": {"<URGENCY>": "<PRIORITY>"}}, "deadlines": {"<PRIORITY>": minutos}}`.
    """

    __tablename__ = "rule_changes"
    __table_args__ = (
        UniqueConstraint("unit_id", "version"),
        CheckConstraint("version > 0", name="version_positive"),
    )

    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"))
    version: Mapped[int]
    # Nulo cuando el cambio lo hizo el sistema, como la carga inicial de la migración 0006
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    before_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    correlation_id: Mapped[uuid.UUID]

    def __repr__(self) -> str:
        return f"<RuleChange unit={self.unit_id} v{self.version}>"
