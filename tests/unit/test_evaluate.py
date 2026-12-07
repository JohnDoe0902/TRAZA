"""C-8: el dataset es válido y la evaluación mide sin inventar respuestas ni gastar cuota."""

import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from backend.integrations.base import ClassificationResult, TicketText
from backend.integrations.privacy import redact_personal_data
from backend.integrations.rule_provider import RuleProvider
from backend.models.enums import Category, Impact, Urgency
from ml import evaluate, metrics

ROOT = Path(__file__).parents[2]
DATASET = ROOT / evaluate.DATASET


def rows() -> list[evaluate.Row]:
    return evaluate.load_rows(DATASET)


class FailingProvider:
    def __init__(self) -> None:
        self.calls = 0

    def classify(self, text: TicketText) -> ClassificationResult:
        self.calls += 1
        raise TimeoutError


class CountingProvider:
    """Responde siempre lo mismo y declara dos pedidos y 30 tokens por solicitud."""

    last_usage = {"requests": 2, "total_tokens": 30}

    def classify(self, text: TicketText) -> ClassificationResult:
        return ClassificationResult(
            category=Category.REDES,
            impact=Impact.INDIVIDUAL,
            urgency=Urgency.MEDIA,
            human_review_required=False,
            confidence=None,
            rationale="Prueba.",
        )


def test_c8_el_dataset_tiene_200_solicitudes_distintas_y_sin_datos_personales() -> None:
    loaded = rows()

    assert len(loaded) == 200
    assert len({row.text.title for row in loaded}) == 200
    assert set(Counter(row.labels["category"] for row in loaded)) == {c.value for c in Category}
    for row in loaded:
        content = f"{row.text.title}\n{row.text.description}"
        assert redact_personal_data(content) == content


def test_c9_los_ejemplos_no_estan_entre_lo_que_se_evalua() -> None:
    examples = evaluate.load_examples(ROOT / evaluate.EXAMPLES)
    evaluated = rows()

    assert {example.category for example in examples} == set(Category)
    assert not {e.title for e in examples} & {row.text.title for row in evaluated}
    assert not {e.description for e in examples} & {row.text.description for row in evaluated}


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
    assert result.stopped == "errores seguidos"


@pytest.mark.parametrize(
    ("limits", "answered", "reason"),
    [
        ({"max_requests": 6}, 3, "límite de solicitudes"),
        ({"max_tokens": 60}, 2, "límite de tokens"),
        ({"max_requests": 0}, 0, "límite de solicitudes"),
    ],
)
def test_c8_los_limites_de_consumo_se_respetan(
    limits: dict[str, int], answered: int, reason: str
) -> None:
    result = evaluate.run(CountingProvider(), rows(), **limits)

    assert len(result.predictions) == answered
    assert result.stopped == reason


def test_c8_precision_recall_y_f1() -> None:
    pairs = [("A", "A"), ("A", "A"), ("A", "B"), ("B", "B")]

    summary = metrics.summary(pairs)

    assert summary["accuracy"] == 0.75
    assert summary["classes"]["A"] == pytest.approx(
        {"precision": 1.0, "recall": 2 / 3, "f1": 0.8, "support": 3}
    )
    assert summary["classes"]["B"]["precision"] == 0.5
    assert summary["macro"]["f1"] == pytest.approx((0.8 + 2 / 3) / 2)
    assert summary["weighted"]["f1"] == pytest.approx((0.8 * 3 + 2 / 3) / 4)
    assert metrics.confusion(pairs, ["A", "B"]) == [[2, 1], [0, 1]]
    assert metrics.percentile([10, 20, 30, 40], 0.5) == 25


def test_c8_compara_sobre_las_mismas_solicitudes() -> None:
    text = TicketText(title="Sin internet", description="No hay conexión.")
    labels = evaluate.make_labels(Category.REDES, Impact.INDIVIDUAL, Urgency.MEDIA)
    sample = [evaluate.Row(text, labels)] * 3
    gemini = evaluate.Run(
        predictions={0: labels},
        failed={1: "RateLimitError", 2: "RateLimitError"},
        latencies={0: 10.0, 1: 20.0, 2: 30.0},
    )

    results = evaluate.evaluate(
        sample, {evaluate.RULES: evaluate.run(RuleProvider(), sample), "Gemini": gemini}
    )

    assert results["compared"] == 1
    assert results["variants"]["Gemini"]["errors"] == {"RateLimitError": 2}
    assert results["variants"]["Gemini"]["error_rate"] == pytest.approx(2 / 3)
    assert results["variants"]["Gemini"]["latency_ms"]["mean"] == 20


def run_main(tmp_path: Path, *extra: str) -> str:
    out = tmp_path / "modelo.md"
    args = ["--datos", str(DATASET), "--salida", str(out), "--resultados", str(tmp_path)]
    assert evaluate.main([*args, "--limite", "12", *extra]) == 0
    return out.read_text(encoding="utf-8")


def test_c8_sin_pedirlo_no_se_llama_a_gemini_y_se_exportan_csv_y_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    written = run_main(tmp_path)

    assert "no se midió en esta corrida" in written
    assert "12 solicitudes evaluadas" in written
    results = json.loads((tmp_path / "evaluacion.json").read_text(encoding="utf-8"))
    assert list(results["variants"]) == [evaluate.RULES]
    with (tmp_path / "predicciones.csv").open(encoding="utf-8") as file:
        assert len(list(csv.DictReader(file))) == 12
    assert "macro" in (tmp_path / "metricas.csv").read_text(encoding="utf-8")


def test_c8_pedir_gemini_sin_clave_lo_deja_pendiente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "falta `GEMINI_API_KEY`" in run_main(tmp_path, "--gemini")


def test_c8_una_corrida_sin_gemini_no_pisa_la_que_si_lo_tenia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = json.dumps({"variants": {"Gemini": {"answered": 3}}})
    (tmp_path / "evaluacion.json").write_text(saved, encoding="utf-8")

    evaluate.main(["--datos", str(DATASET), "--resultados", str(tmp_path), "--limite", "6"])

    assert (tmp_path / "evaluacion.json").read_text(encoding="utf-8") == saved
