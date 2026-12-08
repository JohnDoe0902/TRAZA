from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Unit
from backend.models.unit import DEFAULT_UNIT_CODE


def get_by_code(db: Session, code: str) -> Unit | None:
    return db.scalar(select(Unit).where(Unit.code == code))


def get_default(db: Session) -> Unit:
    """La FISI, que crea la migración 0005. Si no existe la base no está migrada."""
    unit = get_by_code(db, DEFAULT_UNIT_CODE)
    if unit is None:
        raise RuntimeError(f"No existe la facultad {DEFAULT_UNIT_CODE}: corre alembic upgrade.")
    return unit
