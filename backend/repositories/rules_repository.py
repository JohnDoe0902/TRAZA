"""Reglas de prioridad, plazos e historial por facultad (C-7). Solo acceso a datos.

Se piden columnas y no objetos para leer siempre lo que hay en la base.
"""

from collections.abc import Mapping

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.models import PriorityRule, RuleChange, SlaPolicy, Unit, User
from backend.models.enums import Impact, Priority, Urgency
from backend.models.unit import DEFAULT_UNIT_CODE


def matrix_with_version(
    db: Session, unit_id: int
) -> tuple[dict[tuple[Impact, Urgency], Priority], int]:
    """Las celdas de la facultad y su versión, en una sola consulta.

    Así una edición simultánea no puede dejar una matriz con el número de otra.
    """
    version = (
        select(func.max(RuleChange.version)).where(RuleChange.unit_id == unit_id).scalar_subquery()
    )
    query = select(PriorityRule.impact, PriorityRule.urgency, PriorityRule.priority, version).where(
        PriorityRule.unit_id == unit_id
    )
    rows = db.execute(query).all()
    cells = {(impact, urgency): priority for impact, urgency, priority, _ in rows}
    return cells, (rows[0][3] or 0) if rows else 0


def deadlines(db: Session, unit_id: int) -> dict[Priority, int]:
    query = select(SlaPolicy.priority, SlaPolicy.minutes).where(SlaPolicy.unit_id == unit_id)
    return {priority: minutes for priority, minutes in db.execute(query)}


def deadlines_by_unit(db: Session) -> tuple[int | None, dict[int, dict[Priority, int]]]:
    """El id de la FISI y los plazos propios de cada facultad, en una sola consulta.

    Una facultad sin plazos propios queda con un diccionario vacío. La usa el worker en cada
    ciclo, así que el número de consultas no crece con las facultades.
    """
    query = select(Unit.id, Unit.code, SlaPolicy.priority, SlaPolicy.minutes).outerjoin(
        SlaPolicy, SlaPolicy.unit_id == Unit.id
    )
    default_id = None
    minutes: dict[int, dict[Priority, int]] = {}
    for unit_id, code, priority, value in db.execute(query):
        own = minutes.setdefault(unit_id, {})
        if code == DEFAULT_UNIT_CODE:
            default_id = unit_id
        if priority is not None:
            own[priority] = value
    return default_id, minutes


def latest_version(db: Session, unit_id: int) -> int:
    query = select(func.max(RuleChange.version)).where(RuleChange.unit_id == unit_id)
    return db.scalar(query) or 0


def lock_unit(db: Session, unit_id: int) -> bool:
    """Bloquea la facultad mientras se guardan sus reglas. False si no existe."""
    query = select(Unit.id).where(Unit.id == unit_id).with_for_update()
    return db.scalar(query) is not None


def replace(
    db: Session,
    unit_id: int,
    matrix: Mapping[tuple[Impact, Urgency], Priority],
    minutes: Mapping[Priority, int],
) -> None:
    db.execute(delete(PriorityRule).where(PriorityRule.unit_id == unit_id))
    db.execute(delete(SlaPolicy).where(SlaPolicy.unit_id == unit_id))
    db.add_all(
        PriorityRule(unit_id=unit_id, impact=impact, urgency=urgency, priority=priority)
        for (impact, urgency), priority in matrix.items()
    )
    db.add_all(
        SlaPolicy(unit_id=unit_id, priority=priority, minutes=value)
        for priority, value in minutes.items()
    )
    db.flush()


def add_change(db: Session, change: RuleChange) -> RuleChange:
    db.add(change)
    db.flush()
    return change


def recent_changes(db: Session, unit_id: int, limit: int) -> list[tuple[RuleChange, str | None]]:
    """Las últimas versiones de la facultad con el nombre de quien las guardó (None = sistema)."""
    query = (
        select(RuleChange, User.full_name)
        .outerjoin(User, User.id == RuleChange.changed_by)
        .where(RuleChange.unit_id == unit_id)
        .order_by(RuleChange.version.desc())
        .limit(limit)
    )
    return [(change, name) for change, name in db.execute(query)]
