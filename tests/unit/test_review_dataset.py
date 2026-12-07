"""C-8: revisar etiquetas sin perder decisiones ni cambiar nada que nadie aprobó."""

import csv
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from ml import audit_dataset, evaluate, recalculate, review_dataset

HEADER = "title,description,location,category,impact,urgency\n"
FLAGGED = "Antivirus vencido,Dice que la licencia del antivirus venció.,,SOFTWARE,INDIVIDUAL,BAJA\n"
CLEAN = "Impresora atascada,El papel se quedó dentro de la impresora.,,HARDWARE,INDIVIDUAL,BAJA\n"
NOW = datetime(2026, 12, 8, 10, 0)


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    path = tmp_path / "tickets.csv"
    path.write_text(HEADER + CLEAN + FLAGGED, encoding="utf-8", newline="")
    return path


def answers(*replies: str) -> Callable[[str], str]:
    queue = iter(replies)
    return lambda prompt: next(queue)


def run_review(dataset: Path, decisions: Path, *replies: str) -> int:
    cases = review_dataset.build_cases(evaluate.load_rows(dataset), {})
    return review_dataset.review(
        cases, decisions, "FH", ask=answers(*replies), say=lambda text: None, now=lambda: NOW
    )


def test_primero_salen_los_casos_marcados_y_se_ve_por_que(dataset: Path) -> None:
    first = review_dataset.build_cases(evaluate.load_rows(dataset), {})[0]

    shown = review_dataset.describe(first)
    assert "Antivirus vencido" in shown
    assert "señales de seguridad" in shown


def test_una_correccion_queda_firmada_y_solo_se_aplica_al_confirmar(
    dataset: Path, tmp_path: Path
) -> None:
    decisions = tmp_path / "decisiones.csv"
    original = dataset.read_bytes()
    # Modificar: categoría SEGURIDAD, sin tocar impacto ni urgencia; salir en el segundo
    run_review(dataset, decisions, "m", "SEGURIDAD", "", "", "El antivirus protege el equipo", "q")

    entry = next(iter(review_dataset.load_decisions(decisions).values()))
    assert entry["decision"] == "CORREGIDA"
    assert (entry["categoria_antes"], entry["categoria_final"]) == ("SOFTWARE", "SEGURIDAD")
    assert (entry["revisor"], entry["fecha"]) == ("FH", "2026-12-08T10:00:00")
    assert dataset.read_bytes() == original

    args = ["aplicar", "--datos", str(dataset), "--decisiones", str(decisions)]
    review_dataset.main(args)
    assert dataset.read_bytes() == original
    review_dataset.main([*args, "--confirmar"])

    labels = [row.labels["category"] for row in evaluate.load_rows(dataset)]
    assert labels == ["HARDWARE", "SEGURIDAD"]
    assert b"\r\n" not in dataset.read_bytes()
    # Repetirlo no hace nada ni falla
    assert review_dataset.corrections(evaluate.load_rows(dataset), {entry["clave"]: entry}) == {}


def test_un_caso_senalado_no_se_confirma_sin_justificacion(dataset: Path, tmp_path: Path) -> None:
    decisions = tmp_path / "decisiones.csv"
    said: list[str] = []
    cases = review_dataset.build_cases(evaluate.load_rows(dataset), {})

    review_dataset.review(
        cases[:1], decisions, "FH", ask=answers("c", "", "Es una licencia"), say=said.append
    )

    assert "Escribe por qué." in said
    entry = next(iter(review_dataset.load_decisions(decisions).values()))
    assert entry["justificacion"] == "Es una licencia"


def test_lo_dudoso_y_lo_saltado_siguen_pendientes(dataset: Path, tmp_path: Path) -> None:
    decisions = tmp_path / "decisiones.csv"

    run_review(dataset, decisions, "d", "No hay acuerdo", "s")

    cases = review_dataset.build_cases(evaluate.load_rows(dataset), {})
    status = review_dataset.status(cases, review_dataset.load_decisions(decisions))
    assert (status["revisadas"], status["dudosas"]) == (0, 1)
    assert len(review_dataset.pending(cases, review_dataset.load_decisions(decisions))) == 2


def test_no_se_pisa_una_etiqueta_que_cambio_despues_de_revisarla(
    dataset: Path, tmp_path: Path
) -> None:
    decisions = tmp_path / "decisiones.csv"
    run_review(dataset, decisions, "m", "SEGURIDAD", "", "", "motivo", "q")
    dataset.write_text(
        dataset.read_text(encoding="utf-8").replace("SOFTWARE", "OTROS"), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="cambió desde que se revisó"):
        review_dataset.corrections(
            evaluate.load_rows(dataset), review_dataset.load_decisions(decisions)
        )


def test_la_auditoria_conserva_lo_escrito_a_mano(dataset: Path, tmp_path: Path) -> None:
    path = tmp_path / "revision.csv"
    rows = evaluate.load_rows(dataset)
    result = audit_dataset.audit(rows, [])
    audit_dataset.write_review(rows, result, {}, path)
    text = path.read_text(encoding="utf-8").rstrip("\r\n")
    path.write_text(text.removesuffix(",,") + ",corregir,SEGURIDAD\n", encoding="utf-8")

    audit_dataset.write_review(rows, result, {}, path)

    with path.open(encoding="utf-8", newline="") as file:
        line = next(csv.DictReader(file))
    assert (line["decision_equipo"], line["etiqueta_corregida"]) == ("corregir", "SEGURIDAD")


class Fixed:
    """Un clasificador que siempre dice lo mismo, para tener predicciones guardadas."""

    model_version = None

    def classify(self, text: object):
        from backend.integrations.base import ClassificationResult

        return ClassificationResult(
            category="SEGURIDAD",
            impact="INDIVIDUAL",
            urgency="BAJA",
            human_review_required=False,
            confidence=None,
            rationale="fijo",
        )


def test_recalcular_usa_las_etiquetas_nuevas_sin_clasificar_de_nuevo(
    dataset: Path, tmp_path: Path
) -> None:
    folder = tmp_path / "results"
    rows = evaluate.load_rows(dataset)
    runs = {evaluate.GEMINI: evaluate.run(Fixed(), rows)}
    results = evaluate.evaluate(rows, runs) | {
        "title": None,
        "generated_at": "07/12/2026 15:00",
        "dataset": dataset.as_posix(),
        "dataset_sha256": "x",
        "first_row": 0,
    }
    evaluate.export(results, rows, runs, folder)
    assert results["variants"][evaluate.GEMINI]["fields"]["category"]["accuracy"] == 0
    decisions = tmp_path / "decisiones.csv"
    run_review(dataset, decisions, "m", "SEGURIDAD", "", "", "motivo", "q")
    review_dataset.apply(
        dataset,
        review_dataset.corrections(
            evaluate.load_rows(dataset), review_dataset.load_decisions(decisions)
        ),
    )
    reviewed = {"total": 2, "revisadas": 1, "corregidas": 1}

    new, new_rows, new_runs = recalculate.recalculate(folder, dataset, reviewed, NOW)

    assert new["variants"][evaluate.GEMINI]["fields"]["category"]["accuracy"] == 0.5
    assert new["first_generated_at"] == "07/12/2026 15:00"
    text = evaluate.report(new)
    assert "Revisadas por personas: 1 de 2" in text and "sin llamar a Gemini" in text
    # Un segundo recálculo no acumula notas
    evaluate.export(new, new_rows, new_runs, folder)
    again = recalculate.recalculate(folder, dataset, reviewed, NOW)[0]
    assert len(again["notes"]) == 1
    assert json.dumps(again["variants"]) == json.dumps(new["variants"])


def test_recalcular_se_detiene_si_cambio_el_texto(dataset: Path, tmp_path: Path) -> None:
    path = tmp_path / "predicciones.csv"
    path.write_text("clasificador,fila,clave,error\nReglas,1,desconocida,\n", encoding="utf-8")

    with pytest.raises(ValueError, match="ya no están en el dataset"):
        recalculate.stored_runs(path, {})
