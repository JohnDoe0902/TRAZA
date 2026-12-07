from sqlalchemy import String, true
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, CommonColumnsMixin

# La migración 0005 crea esta facultad y le asigna los usuarios y tickets que ya existían
DEFAULT_UNIT_CODE = "FISI"


class Unit(CommonColumnsMixin, Base):
    """Una facultad. Cada usuario (salvo el superadmin) y cada ticket pertenecen a una."""

    __tablename__ = "units"

    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())

    def __repr__(self) -> str:
        return f"<Unit {self.code}>"
