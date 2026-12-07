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


class FlakyProvider:
    """Responde, falla con cuota y luego se cae: sirve para cortar una corrida a la mitad."""

    def __init__(self, fail_from: int | None = None) -> None:
        self.calls = 0
        self.fail_from = fail_from
        self.last_usage = {"requests": 1, "total_tokens": 10}

    def classify(self, text: TicketText) -> ClassificationResult:
        self.calls += 1
        if self.fail_from is not None and self.calls >= self.fail_from:
            raise type("RateLimitError", (Exception,), {})()
        return CountingProvider().classify(text)


def test_c8_una_corrida_cortada_se_reanuda_sin_repetir_pedidos(tmp_path: Path) -> None:
    sample = rows()[:6]
    config = {"model": "m", "instructions": "v1", "examples": []}
    first = FlakyProvider(fail_from=4)
    cut = evaluate.run(
        first, sample, max_errors=2, checkpoint=evaluate.Checkpoint(tmp_path / "g.jsonl", config)
    )
    assert cut.stopped == "errores seguidos" and len(cut.predictions) == 3

    second = FlakyProvider()
    resumed = evaluate.run(
        second,
        sample,
        checkpoint=evaluate.Checkpoint(tmp_path / "g.jsonl", config),
        retry_errors=True,
    )

    # Solo se piden las 3 que faltaban: las 2 que fallaron por cuota y la que no se pidió
    assert second.calls == 3 and resumed.requests == 3 and resumed.resumed == 3
    assert len(resumed.predictions) == 6 and not resumed.failed

    third = FlakyProvider()
    again = evaluate.run(
        third, sample, checkpoint=evaluate.Checkpoint(tmp_path / "g.jsonl", config)
    )
    assert third.calls == 0 and again.resumed == 6 and len(again.predictions) == 6


def test_c8_los_errores_guardados_no_se_repiten_salvo_que_se_pida(tmp_path: Path) -> None:
    sample = rows()[:3]
    config = {"model": "m"}
    evaluate.run(
        FailingProvider(),
        sample,
        checkpoint=evaluate.Checkpoint(tmp_path / "g.jsonl", config),
    )
    provider = FlakyProvider()

    result = evaluate.run(
        provider, sample, checkpoint=evaluate.Checkpoint(tmp_path / "g.jsonl", config)
    )

    assert provider.calls == 0
    assert result.errors == Counter({"TimeoutError": 3})


def test_c8_otro_modelo_u_otras_instrucciones_no_reutilizan_respuestas(tmp_path: Path) -> None:
    sample = rows()[:2]
    path = tmp_path / "g.jsonl"
    evaluate.run(FlakyProvider(), sample, checkpoint=evaluate.Checkpoint(path, {"model": "a"}))
    provider = FlakyProvider()

    evaluate.run(provider, sample, checkpoint=evaluate.Checkpoint(path, {"model": "b"}))

    assert provider.calls == 2


def test_c8_informe_separa_errores_por_tipo_sin_respuesta_y_p99() -> None:
    text = TicketText(title="Sin internet", description="No hay conexión.")
    labels = evaluate.make_labels(Category.REDES, Impact.INDIVIDUAL, Urgency.MEDIA)
    sample = [evaluate.Row(text, labels)] * 5
    gemini = evaluate.Run(
        predictions={0: labels},
        failed={1: "RateLimitError", 2: "TimeoutError", 3: "ProviderOutputError"},
        latencies={0: 10.0, 1: 20.0, 2: 30.0, 3: 40.0},
        tokens_by_row={0: 100, 1: None, 2: None, 3: 50},
        stopped="errores seguidos",
    )

    variant = evaluate.evaluate(sample, {"Gemini": gemini})["variants"]["Gemini"]

    assert variant["errors_by_kind"] == {
        "cuota agotada": 1,
        "tiempo agotado": 1,
        "respuesta inválida": 1,
    }
    assert variant["not_attempted"] == 1
    assert variant["success_rate"] == pytest.approx(1 / 4)
    assert variant["latency_ms"]["p99"] == pytest.approx(metrics.percentile([10, 20, 30, 40], 0.99))
    assert variant["tokens_known"] == {"rows": 2, "total": 150, "mean": 75}


def test_c8_metricas_coinciden_con_un_calculo_a_mano_de_tres_clases() -> None:
    # Real A A A B B C; predicha A B A B C C
    pairs = [("A", "A"), ("A", "B"), ("A", "A"), ("B", "B"), ("B", "C"), ("C", "C")]

    summary = metrics.summary(pairs)

    # A: P=2/2 R=2/3; B: P=1/2 R=1/2; C: P=1/2 R=1/1
    f1 = {"A": 0.8, "B": 0.5, "C": 2 / 3}
    for label, value in f1.items():
        assert summary["classes"][label]["f1"] == pytest.approx(value)
    assert summary["accuracy"] == pytest.approx(4 / 6)
    assert summary["macro"]["precision"] == pytest.approx((1 + 0.5 + 0.5) / 3)
    assert summary["macro"]["recall"] == pytest.approx((2 / 3 + 0.5 + 1) / 3)
    assert summary["weighted"]["f1"] == pytest.approx((0.8 * 3 + 0.5 * 2 + 2 / 3) / 6)
    assert metrics.confusion(pairs, ["A", "B", "C"]) == [[2, 1, 0], [0, 1, 1], [0, 0, 1]]


def test_c8_el_tramo_de_validacion_no_se_superpone_con_el_de_desarrollo(tmp_path: Path) -> None:
    ordered = evaluate.spread(rows())
    development, validation = ordered[:100], ordered[100:]

    assert not {r.key for r in development} & {r.key for r in validation}
    out = tmp_path / "modelo.md"
    args = ["--datos", str(DATASET), "--salida", str(out), "--resultados", str(tmp_path)]
    assert evaluate.main([*args, "--desde", "100"]) == 0
    assert "filas 101 a 200" in out.read_text(encoding="utf-8")


def test_c9_las_instrucciones_v2_solo_cambian_las_categorias() -> None:
    from ml import prompts

    v1, v2 = prompts.INSTRUCTIONS["v1"], prompts.INSTRUCTIONS["v2"]
    assert v1.replace(prompts.V1_CATEGORIES, "") == v2.replace(prompts.V2_CATEGORIES, "")
    assert "human_review_required = true" in v2
