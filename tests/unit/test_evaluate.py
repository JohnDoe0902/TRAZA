"""C-8: el dataset es válido y la evaluación mide sin inventar respuestas."""

from collections import Counter
from pathlib import Path

import pytest

from backend.integrations.base import ClassificationResult, TicketText
from backend.integrations.privacy import redact_personal_data
from backend.integrations.rule_provider import RuleProvider
from backend.models.enums import Category, Impact, Urgency
from ml import evaluate

DATASET = Path(__file__).parents[2] / evaluate.DATASET


def rows() -> list[evaluate.Row]:
    return evaluate.load_rows(DATASET)


class FailingProvider:
    def __init__(self) -> None:
        self.calls = 0

    def classify(self, text: TicketText) -> ClassificationResult:
        self.calls += 1
        raise TimeoutError


def test_c8_el_dataset_tiene_200_solicitudes_distintas_y_sin_datos_personales() -> None:
    loaded = rows()

    assert len(loaded) == 200
    assert len({row.text.title for row in loaded}) == 200
    assert set(Counter(row.labels["category"] for row in loaded)) == {c.value for c in Category}
    for row in loaded:
        content = f"{row.text.title}\n{row.text.description}"
        assert redact_personal_data(content) == content


def test_c8_intercalar_pone_todas_las_categorias_al_inicio_sin_perder_filas() -> None:
    ordered = evaluate.spread(rows())

    assert len(ordered) == 200
    assert {row.labels["category"] for row in ordered[:6]} == {c.value for c in Category}


def test_c8_los_errores_no_se_rellenan_y_la_cuota_agotada_detiene() -> None:
    provider = FailingProvider()
    waits: list[float] = []

    result = evaluate.run(provider, rows(), pause=2, max_errors=3, sleep=waits.append)

    assert provider.calls == 3 and waits == [2, 2]
    assert result.predictions == {}
    assert result.errors == Counter({"TimeoutError": 3})
    assert result.stopped


def test_c8_exactitud_y_f1_macro() -> None:
    pairs = [("A", "A"), ("A", "A"), ("A", "B"), ("B", "B")]

    assert evaluate.accuracy(pairs) == 0.75
    # F1 de A = 0.8 y F1 de B = 2/3
    assert evaluate.macro_f1(pairs) == pytest.approx((0.8 + 2 / 3) / 2)


def test_c8_el_informe_compara_sobre_las_mismas_solicitudes() -> None:
    text = TicketText(title="Sin internet", description="No hay conexión.")
    labels = evaluate.make_labels(Category.REDES, Impact.INDIVIDUAL, Urgency.MEDIA)
    sample = [evaluate.Row(text, labels)] * 3
    gemini = evaluate.Run(predictions={0: labels}, errors=Counter({"RateLimitError": 2}))

    report = evaluate.report(
        sample,
        {evaluate.RULES: evaluate.run(RuleProvider(), sample), "Gemini": gemini},
        dataset=evaluate.DATASET,
    )

    assert "## Resultados sobre 1 solicitudes" in report
    assert "Gemini: respondió 1 de 3; errores: RateLimitError ×2." in report
    assert "revise" in report


def test_c8_sin_clave_el_informe_deja_gemini_pendiente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "modelo.md"

    assert evaluate.main(["--datos", str(DATASET), "--salida", str(out), "--limite", "12"]) == 0

    written = out.read_text(encoding="utf-8")
    assert "falta `GEMINI_API_KEY`" in written
    assert "12 solicitudes evaluadas" in written
    assert "Gemini: exactitud" not in written
