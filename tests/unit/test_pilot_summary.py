"""Las cifras del piloto van directo al informe. Los datos de aquí son inventados para probar."""

from pathlib import Path

import pytest

from scripts.piloto import resumen, sus

HEADER = "participante,tarea,segundos,resultado,observacion"
TEMPLATES = Path(__file__).resolve().parents[2] / "docs" / "piloto" / "plantillas"


def test_tasa_media_y_mediana_de_las_completadas() -> None:
    attempts = resumen.read(
        [
            HEADER,
            "P1,T1,10,sola,",
            "P2,T1,20,con ayuda,",
            "P3,T1,90,sola,",
            "P4,T1,500,no logró,se rindió",
            "P1,T2,,no logró,",
        ]
    )

    total = resumen.summarize([a for a in attempts if a.task == "T1"])
    assert (total.alone, total.helped, total.failed) == (2, 1, 1)
    assert total.completion == 0.75
    assert (total.mean_seconds, total.median_seconds) == (40, 20)
    assert "| T2 | 1 | 0% | 0 | 0 | 1 | — | — |" in resumen.table(attempts)


@pytest.mark.parametrize(
    "line",
    ["P1,T9,10,sola,", "P1,T1,10,bien,", "P1,T1,,sola,", "P1,T1,-3,sola,", ",T1,10,sola,"],
)
def test_no_acepta_registros_incompletos(line: str) -> None:
    with pytest.raises(ValueError):
        resumen.read([HEADER, line])


def test_no_acepta_una_tarea_repetida() -> None:
    with pytest.raises(ValueError, match="ya tiene la tarea"):
        resumen.read([HEADER, "P1,T1,10,sola,", "P1,T1,12,sola,"])


def test_las_plantillas_estan_vacias_y_los_scripts_las_leen() -> None:
    with (TEMPLATES / "tiempos.csv").open(encoding="utf-8-sig") as file:
        assert resumen.read(file) == []
    with (TEMPLATES / "sus_respuestas.csv").open(encoding="utf-8-sig") as file:
        assert sus.scores(file) == []


def test_sus_con_un_ejemplo_calculado_a_mano() -> None:
    # Impares (n - 1): 3+4+2+3+4 = 16. Pares (5 - n): 3+4+1+3+2 = 13. 29 × 2,5 = 72,5
    assert sus.score([4, 2, 5, 1, 3, 4, 4, 2, 5, 3]) == 72.5
