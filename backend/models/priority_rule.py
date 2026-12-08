from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, CommonColumnsMixin, str_enum
from backend.models.enums import Impact, Priority, Urgency


class PriorityRule(CommonColumnsMixin, Base):
    """Una celda de la matriz impacto × urgencia de una facultad (sección 7.1, C-7)."""

    __tablename__ = "priority_rules"
    __table_args__ = (UniqueConstraint("unit_id", "impact", "urgency"),)

    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"))
    impact: Mapped[Impact] = mapped_column(str_enum(Impact, "impact"))
    urgency: Mapped[Urgency] = mapped_column(str_enum(Urgency, "urgency"))
    priority: Mapped[Priority] = mapped_column(str_enum(Priority, "priority"))

    def __repr__(self) -> str:
        return f"<PriorityRule unit={self.unit_id} {self.impact}×{self.urgency}={self.priority}>"
