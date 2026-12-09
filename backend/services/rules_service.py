"""Reglas de prioridad y plazos de cada facultad (C-7, CP-31).

Una facultad sin reglas propias usa las de la FISI, completas: no se mezclan celdas de dos
facultades. Cada edición guarda las 9 celdas y los 4 plazos juntos, sube la versión de esa
facultad y queda en `rule_changes` con quién, antes y después. Solo afecta a lo que se
clasifique desde entonces: los tickets ya clasificados conservan su prioridad.
"""

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend.core.errors import BusinessRuleViolation, ConcurrencyConflict, NotAuthorized, NotFound
from backend.core.permissions import can_view_unit, ensure_admin
from backend.models import RuleChange, User
from backend.models.enums import Impact, Priority, Urgency
from backend.repositories import rules_repository, unit_repository
from backend.services.uow import atomic

logger = logging.getLogger("traza.rules")

CELLS = tuple((impact, urgency) for impact in Impact for urgency in Urgency)
# Un año. Un número desmedido haría fallar el cálculo de vencimientos de todos los tickets
MAX_DEADLINE_MINUTES = 525_600
STALE_MESSAGE = "Otra persona cambió estas reglas. Recarga la página e inténtalo de nuevo."


@dataclass(frozen=True)
class Matrix:
    """La matriz que se aplica a una facultad y de dónde sale."""

    source_unit_id: int  # la propia facultad o la FISI
    version: int
    cells: dict[tuple[Impact, Urgency], Priority]

    def priority(self, impact: Impact, urgency: Urgency) -> Priority:
        return self.cells[(Impact(impact), Urgency(urgency))]

    @property
    def label(self) -> str:
        """Lo que se guarda en `classifications.rules_version`."""
        return f"u{self.source_unit_id}-v{self.version}"


def matrix_for(db: Session, unit_id: int) -> Matrix:
    cells, version = rules_repository.matrix_with_version(db, unit_id)
    if len(cells) < len(CELLS):
        unit_id = unit_repository.get_default(db).id
        cells, version = rules_repository.matrix_with_version(db, unit_id)
        if len(cells) < len(CELLS):
            raise RuntimeError("La FISI no tiene su matriz completa: corre alembic upgrade.")
    return Matrix(source_unit_id=unit_id, version=version, cells=cells)


def deadlines_for(db: Session, unit_id: int) -> dict[Priority, int]:
    """Los cuatro plazos en minutos. Sirve para calcular varios cortes con una sola lectura."""
    minutes = rules_repository.deadlines(db, unit_id)
    if len(minutes) < len(Priority):
        minutes = rules_repository.deadlines(db, unit_repository.get_default(db).id)
        if len(minutes) < len(Priority):
            raise RuntimeError("La FISI no tiene sus plazos completos: corre alembic upgrade.")
    return minutes


def deadlines_by_unit(db: Session) -> dict[int, dict[Priority, int]]:
    """Los plazos de todas las facultades con una sola lectura. Lo usa el worker en cada ciclo.

    Sigue la regla de `deadlines_for`: una facultad sin sus cuatro plazos usa los de la FISI.
    """
    default_id, own = rules_repository.deadlines_by_unit(db)
    fisi = own.get(default_id, {}) if default_id is not None else {}
    if len(fisi) < len(Priority):
        raise RuntimeError("La FISI no tiene sus plazos completos: corre alembic upgrade.")
    return {
        unit_id: dict(fisi if len(minutes) < len(Priority) else minutes)
        for unit_id, minutes in own.items()
    }


def priority_for(db: Session, unit_id: int, impact: Impact, urgency: Urgency) -> Priority:
    return matrix_for(db, unit_id).priority(impact, urgency)


def deadline_minutes(db: Session, unit_id: int, priority: Priority) -> int:
    return deadlines_for(db, unit_id)[Priority(priority)]


# --- Edición ----------------------------------------------------------------------------------


def _checked_matrix(
    matrix: Mapping[tuple[Impact, Urgency], Priority],
) -> dict[tuple[Impact, Urgency], Priority]:
    if set(matrix) != set(CELLS):
        raise BusinessRuleViolation("La matriz necesita las 9 combinaciones de impacto y urgencia.")
    try:
        return {cell: Priority(matrix[cell]) for cell in CELLS}
    except ValueError as exc:
        raise BusinessRuleViolation("Hay una prioridad que no existe en la matriz.") from exc


def _checked_deadlines(deadlines: Mapping[Priority, int]) -> dict[Priority, int]:
    if set(deadlines) != set(Priority):
        raise BusinessRuleViolation("Faltan plazos: hace falta uno por cada prioridad.")
    for minutes in deadlines.values():
        if type(minutes) is not int or not 0 < minutes <= MAX_DEADLINE_MINUTES:
            raise BusinessRuleViolation(
                f"Cada plazo va en minutos enteros, de 1 a {MAX_DEADLINE_MINUTES}."
            )
    return {priority: deadlines[priority] for priority in Priority}


def _snapshot(
    matrix: Mapping[tuple[Impact, Urgency], Priority], deadlines: Mapping[Priority, int]
) -> dict[str, Any]:
    """El formato de `rule_changes.after_json` (D-94)."""
    return {
        "matrix": {
            impact.value: {urgency.value: matrix[(impact, urgency)].value for urgency in Urgency}
            for impact in Impact
        },
        "deadlines": {priority.value: deadlines[priority] for priority in Priority},
    }


def _own_snapshot(db: Session, unit_id: int) -> dict[str, Any] | None:
    matrix, _ = rules_repository.matrix_with_version(db, unit_id)
    deadlines = rules_repository.deadlines(db, unit_id)
    if len(matrix) < len(CELLS) or len(deadlines) < len(Priority):
        return None
    return _snapshot(matrix, deadlines)


def save(
    db: Session,
    actor: User,
    unit_id: int,
    matrix: Mapping[tuple[Impact, Urgency], Priority],
    deadlines: Mapping[Priority, int],
    *,
    expected_version: int,
) -> int:
    """Guarda las reglas de una facultad y devuelve su versión vigente.

    El admin solo edita la suya y el superadmin, cualquiera. `expected_version` es la versión
    que tenía delante quien edita (0 si la facultad aún usaba las de la FISI). Guardar lo mismo
    que ya había no crea una versión.
    """
    ensure_admin(actor)
    if not can_view_unit(actor, unit_id):
        raise NotAuthorized("Solo puedes editar las reglas de tu facultad.")
    matrix = _checked_matrix(matrix)
    deadlines = _checked_deadlines(deadlines)
    after = _snapshot(matrix, deadlines)
    with atomic(db):
        if not rules_repository.lock_unit(db, unit_id):
            raise NotFound("No existe esa facultad.")
        version = rules_repository.latest_version(db, unit_id)
        if expected_version != version:
            raise ConcurrencyConflict(STALE_MESSAGE)
        before = _own_snapshot(db, unit_id)
        if before == after:
            return version
        version += 1
        rules_repository.replace(db, unit_id, matrix, deadlines)
        rules_repository.add_change(
            db,
            RuleChange(
                unit_id=unit_id,
                version=version,
                changed_by=actor.id,
                before_json=before,
                after_json=after,
                correlation_id=uuid.uuid4(),
            ),
        )
    logger.info(
        "Reglas de la facultad %s: versión %s guardada por el usuario %s",
        unit_id,
        version,
        actor.id,
    )
    return version
