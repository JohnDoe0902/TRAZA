from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, CommonColumnsMixin, str_enum
from backend.models.enums import Priority


class SlaPolicy(CommonColumnsMixin, Base):
    """Plazo de atención en minutos para una prioridad de una facultad (sección 7.2, C-7)."""

    __tablename__ = "sla_policies"
    __table_args__ = (
        UniqueConstraint("unit_id", "priority"),
        CheckConstraint("minutes > 0", name="minutes_positive"),
    )

    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"))
    priority: Mapped[Priority] = mapped_column(str_enum(Priority, "priority"))
    minutes: Mapped[int]

    def __repr__(self) -> str:
        return f"<SlaPolicy unit={self.unit_id} {self.priority}={self.minutes}>"
