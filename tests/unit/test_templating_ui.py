"""Mapas de la interfaz: cada estado y prioridad tiene su tono, su paso y su nivel.

Si mañana se agrega un estado y nadie le asigna tono o paso, las plantillas fallarían
con un KeyError al mostrar ese ticket; estas pruebas lo detectan antes.
"""

import pytest

from backend.core.templating import (
    PRIORITY_LEVELS,
    STATUS_STEPS,
    STATUS_TONES,
    TRACE_STEPS,
    initials,
)
from backend.models.enums import Priority, TicketStatus


def test_cada_estado_tiene_tono_y_paso_de_la_traza() -> None:
    assert set(STATUS_TONES) == set(TicketStatus)
    assert set(STATUS_STEPS) == set(TicketStatus)
    assert all(0 <= step < len(TRACE_STEPS) for step in STATUS_STEPS.values())


def test_la_traza_termina_en_cerrado_y_solo_cerrado_llega_al_final() -> None:
    last = len(TRACE_STEPS) - 1
    at_the_end = [status for status, step in STATUS_STEPS.items() if step == last]
    assert TRACE_STEPS[last] == "Cerrado"
    assert at_the_end == [TicketStatus.CERRADO]


def test_cada_prioridad_tiene_nivel_de_1_a_4_en_orden() -> None:
    assert [PRIORITY_LEVELS[priority] for priority in Priority] == [1, 2, 3, 4]


@pytest.mark.parametrize(
    ("full_name", "expected"),
    [("Ana Torres Ruiz", "AR"), ("rosa", "R"), ("  ", "?"), (None, "?")],
)
def test_iniciales_del_avatar(full_name: str | None, expected: str) -> None:
    assert initials(full_name) == expected
