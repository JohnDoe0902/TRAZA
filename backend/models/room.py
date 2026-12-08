from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.models.base import Base, CommonColumnsMixin
from backend.models.unit import Unit


class Room(CommonColumnsMixin, Base):
    """Un aula o ambiente de una facultad. Su código va en el QR que abre el formulario."""

    __tablename__ = "rooms"
    # El mismo código puede repetirse en otra facultad, pero no dentro de una
    __table_args__ = (UniqueConstraint("unit_id", "code"),)

    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(120))

    unit: Mapped[Unit] = relationship()

    def __repr__(self) -> str:
        return f"<Room {self.code} unit={self.unit_id}>"
