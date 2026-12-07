"""Evaluación controlada del clasificador contra el dataset etiquetado (C-8, C-9).

Uso:
    python -m ml.evaluate                                   # solo reglas, sin gastar nada
    python -m ml.evaluate --gemini --limite 100             # además, Gemini real
    python -m ml.evaluate --gemini --limite 100 --con-ejemplos --max-solicitudes 200

Gemini real solo se usa con --gemini y nunca pasa de --max-solicitudes ni de --max-tokens. Un
error suyo no se reemplaza por reglas: se cuenta (en producción habría sido un respaldo) y las
comparaciones usan solo las solicitudes que todos respondieron.

Deja el informe en docs/evidencias/modelo_v2.md y los datos en ml/results/: evaluacion.json (lo
lee el panel), metricas.csv y predicciones.csv. Una corrida sin Gemini no pisa una que sí lo tenía.
"""

import argparse
import csv
import hashlib
import json
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import zip_longest
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.core.config import get_settings
from backend.integrations import factory
from backend.integrations.base import ClassificationExample, ClassificationProvider, TicketText
from backend.integrations.gemini_provider import GeminiProvider
from backend.models.enums import Category, Impact, Priority, Urgency
from backend.services.priority_rules import compute_priority
from ml import metrics

DATASET = Path("ml/data/tickets_v2.csv")
EXAMPLES = Path("ml/data/ejemplos_v1.csv")
RESULTS = Path("ml/results")
REPORT = Path("docs/evidencias/modelo_v2.md")
RULES = "Reglas"
GEMINI = "Gemini"
GEMINI_WITH_EXAMPLES = "Gemini con ejemplos"
FIELDS = {
    "category": ("Categoría", [label.value for label in Category]),
    "priority": ("Prioridad (matriz)", [label.value for label in Priority]),
    "impact": ("Impacto", [label.value for label in Impact]),
    "urgency": ("Urgencia", [label.value for label in Urgency]),
}


@dataclass(frozen=True)
class Row:
    text: TicketText
    labels: dict[str, str]


@dataclass
class Run:
    """Lo que respondió un clasificador, por posición de la solicitud evaluada."""

    predictions: dict[int, dict[str, str]] = field(default_factory=dict)
    failed: dict[int, str] = field(default_factory=dict)
    latencies: dict[int, float] = field(default_factory=dict)  # milisegundos
    requests: int = 0
    tokens: int = 0
    stopped: str | None = None

    @property
    def errors(self) -> Counter[str]:
        return Counter(self.failed.values())


def make_labels(category: Category, impact: Impact, urgency: Urgency) -> dict[str, str]:
    return {
        "category": category.value,
        "impact": impact.value,
        "urgency": urgency.value,
        "priority": compute_priority(impact, urgency).value,
    }


def load_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            Row(
                TicketText(row["title"], row["description"], row["location"] or None),
                make_labels(
                    Category(row["category"]), Impact(row["impact"]), Urgency(row["urgency"])
                ),
            )
            for row in csv.DictReader(file)
        ]


def spread(rows: Sequence[Row]) -> list[Row]:
    """Intercala las categorías para que cualquier tramo inicial las incluya todas."""
    groups: dict[str, list[Row]] = {}
    for row in rows:
        groups.setdefault(row.labels["category"], []).append(row)
    return [row for turn in zip_longest(*groups.values()) for row in turn if row is not None]


def load_examples(path: Path) -> tuple[ClassificationExample, ...]:
    """Ejemplos para el pedido. Van en su propio archivo, fuera de lo que se evalúa."""
    return tuple(
        ClassificationExample(
            title=row.text.title,
            description=row.text.description,
            category=Category(row.labels["category"]),
            impact=Impact(row.labels["impact"]),
            urgency=Urgency(row.labels["urgency"]),
        )
        for row in load_rows(path)
    )


def run(
    provider: ClassificationProvider,
    rows: Sequence[Row],
    *,
    pause: float = 0.0,
    max_errors: int = 5,
    max_requests: int | None = None,
    max_tokens: int | None = None,
    examples: tuple[ClassificationExample, ...] = (),
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.perf_counter,
) -> Run:
    """Clasifica cada solicitud hasta terminar, agotar un límite o fallar varias veces seguidas."""
    result = Run()
    streak = 0
    for index, row in enumerate(rows):
        if max_requests is not None and result.requests >= max_requests:
            result.stopped = "límite de solicitudes"
            break
        if max_tokens is not None and result.tokens >= max_tokens:
            result.stopped = "límite de tokens"
            break
        if index and pause:
            sleep(pause)
        started = clock()
        try:
            output = provider.classify(replace(row.text, examples=examples))
        except Exception as exc:  # se cuenta el tipo, sin el detalle del proveedor
            output = None
            result.failed[index] = type(exc).__name__
        result.latencies[index] = (clock() - started) * 1000
        usage = getattr(provider, "last_usage", None) or {}
        result.requests += usage.get("requests", 1)
        result.tokens += usage.get("total_tokens", 0)
        if output is None:
            streak += 1
            if streak >= max_errors:
                result.stopped = "errores seguidos"
                break
            continue
        streak = 0
        result.predictions[index] = make_labels(output.category, output.impact, output.urgency)
    return result


def evaluate(rows: Sequence[Row], runs: dict[str, Run]) -> dict[str, object]:
    """Todas las cifras del informe salen de aquí."""
    answered = [result for result in runs.values() if result.predictions]
    common = set(range(len(rows)))
    for result in answered:
        common &= result.predictions.keys()
    indexes = sorted(common) if answered else []

    variants = {}
    for name, result in runs.items():
        attempted = len(result.latencies)
        times = list(result.latencies.values())
        variant: dict[str, object] = {
            "attempted": attempted,
            "answered": len(result.predictions),
            "errors": dict(result.errors),
            "error_rate": len(result.failed) / attempted if attempted else None,
            "stopped": result.stopped,
            "requests": result.requests,
            "tokens": result.tokens,
            "latency_ms": {
                "mean": sum(times) / len(times),
                "p50": metrics.percentile(times, 0.5),
                "p95": metrics.percentile(times, 0.95),
            }
            if times
            else None,
            "fields": {},
        }
        if result.predictions and indexes:
            for key, (_, labels) in FIELDS.items():
                pairs = [(rows[i].labels[key], result.predictions[i][key]) for i in indexes]
                variant["fields"][key] = metrics.summary(pairs) | {
                    "labels": labels,
                    "confusion": metrics.confusion(pairs, labels),
                }
        variants[name] = variant
    return {"evaluated": len(rows), "compared": len(indexes), "variants": variants}


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|---" * len(header) + "|"]
    return lines + ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]


def report(results: dict[str, object]) -> str:
    variants: dict = results["variants"]
    scored = {name: v for name, v in variants.items() if v["fields"]}
    lines = [
        "# Evaluación del clasificador (C-8)",
        "",
        f"Generado por `python -m ml.evaluate` el {results['generated_at']} (hora de Lima). "
        "Es una evaluación controlada: no son cifras de uso del sistema.",
        "",
        f"- Datos: `{results['dataset']}` (sha256 `{results['dataset_sha256'][:12]}`), "
        f"{results['evaluated']} solicitudes evaluadas y {results['compared']} comparadas.",
        "- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. "
        "Falta que el equipo las revise: hasta entonces las cifras son preliminares.",
    ]
    if results.get("model"):
        lines.append(f"- Modelo de Gemini: `{results['model']}`.")
    if results.get("examples"):
        lines.append(
            f"- Ejemplos en el pedido: {results['examples']}, de un archivo aparte del evaluado."
        )
    if results.get("note"):
        lines.append(f"- {results['note']}")

    lines += ["", "## Ejecución", ""]
    rows = []
    for name, v in variants.items():
        latency = v["latency_ms"]
        errors = ", ".join(f"{kind} ×{count}" for kind, count in v["errors"].items())
        rows.append(
            (
                name,
                f"{v['answered']} de {v['attempted']}",
                _percent(v["error_rate"]) + (f" ({errors})" if errors else ""),
                f"{latency['mean']:.0f} / {latency['p95']:.0f}" if latency else "—",
                v["requests"] if name != RULES else "—",
                v["tokens"] or "—",
                v["stopped"] or "no",
            )
        )
    header = (
        "Clasificador",
        "Respondidas",
        "Errores (serían respaldo)",
        "Latencia media / P95 (ms)",
        "Solicitudes",
        "Tokens",
        "Se detuvo",
    )
    lines += _table(header, rows)

    if not scored or not results["compared"]:
        return "\n".join([*lines, "", "No hay solicitudes comunes para comparar."]) + "\n"

    lines += ["", f"## Resultados sobre {results['compared']} solicitudes", ""]
    header = (
        "Campo",
        "Clasificador",
        "Exactitud",
        "Precisión macro",
        "Recall macro",
        "F1 macro",
        "F1 ponderado",
    )
    rows = [
        (
            label,
            name,
            _percent(v["fields"][key]["accuracy"]),
            f"{v['fields'][key]['macro']['precision']:.3f}",
            f"{v['fields'][key]['macro']['recall']:.3f}",
            f"{v['fields'][key]['macro']['f1']:.3f}",
            f"{v['fields'][key]['weighted']['f1']:.3f}",
        )
        for key, (label, _) in FIELDS.items()
        for name, v in scored.items()
    ]
    lines += _table(header, rows)

    for key in ("category", "priority"):
        label, labels = FIELDS[key]
        for name, v in scored.items():
            data = v["fields"][key]
            lines += ["", f"## {label} por clase: {name}", ""]
            lines += _table(
                ("Clase", "Precisión", "Recall", "F1", "Casos"),
                [
                    (
                        c,
                        f"{s['precision']:.3f}",
                        f"{s['recall']:.3f}",
                        f"{s['f1']:.3f}",
                        s["support"],
                    )
                    for c, s in data["classes"].items()
                ],
            )
            lines += ["", f"Matriz de confusión ({label.lower()}, filas = real):", ""]
            lines += _table(
                ("Real \\ Predicha", *labels),
                [(c, *data["confusion"][i]) for i, c in enumerate(labels)],
            )
    return "\n".join(lines) + "\n"


def export(results: dict, rows: Sequence[Row], runs: dict[str, Run], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evaluacion.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (folder / "metricas.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("clasificador", "campo", "clase", "precision", "recall", "f1", "casos"))
        for name, variant in results["variants"].items():
            for key, data in variant["fields"].items():
                for label, s in data["classes"].items():
                    values = (f"{s[k]:.4f}" for k in ("precision", "recall", "f1"))
                    writer.writerow((name, key, label, *values, s["support"]))
                for average in ("macro", "weighted"):
                    values = (f"{data[average][k]:.4f}" for k in ("precision", "recall", "f1"))
                    writer.writerow((name, key, average, *values, results["compared"]))
    with (folder / "predicciones.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            ("clasificador", "fila", "titulo", "error", "latencia_ms")
            + tuple(f"{key}_real" for key in FIELDS)
            + tuple(f"{key}_predicha" for key in FIELDS)
        )
        for name, result in runs.items():
            for index, latency in result.latencies.items():
                predicted = result.predictions.get(index, {})
                writer.writerow(
                    (name, index + 1, rows[index].text.title, result.failed.get(index, ""))
                    + (f"{latency:.1f}",)
                    + tuple(rows[index].labels[key] for key in FIELDS)
                    + tuple(predicted.get(key, "") for key in FIELDS)
                )


def _has_gemini(folder: Path) -> bool:
    path = folder / "evaluacion.json"
    if not path.exists():
        return False
    saved = json.loads(path.read_text(encoding="utf-8"))
    return bool(saved["variants"].get(GEMINI, {}).get("answered"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa el clasificador con el dataset.")
    parser.add_argument("--datos", type=Path, default=DATASET)
    parser.add_argument("--salida", type=Path, default=REPORT)
    parser.add_argument("--resultados", type=Path, default=RESULTS)
    parser.add_argument("--limite", type=int, help="evalúa solo las primeras N solicitudes")
    parser.add_argument("--gemini", action="store_true", help="llama a la API real de Gemini")
    parser.add_argument("--con-ejemplos", action="store_true", help="mide además con ejemplos")
    parser.add_argument("--max-solicitudes", type=int, default=100, help="tope de pedidos")
    parser.add_argument("--max-tokens", type=int, help="tope de tokens")
    parser.add_argument("--pausa", type=float, default=5.0, help="segundos entre pedidos")
    parser.add_argument("--max-errores", type=int, default=5, help="errores seguidos para parar")
    args = parser.parse_args(argv)

    rows = spread(load_rows(args.datos))[: args.limite]
    runs = {RULES: run(factory.get_fallback_classifier(), rows)}
    model = note = None
    examples: tuple[ClassificationExample, ...] = ()
    if not args.gemini:
        note = "Gemini: no se midió en esta corrida (falta pedirlo con `--gemini`)."
    else:
        settings = get_settings()
        key = settings.gemini_api_key
        if key is None or not key.get_secret_value():
            note = "Gemini: **pendiente**, falta `GEMINI_API_KEY`."
        else:
            provider = GeminiProvider(factory.gemini_client(settings), settings.gemini_model or "")
            budget = args.max_solicitudes
            options = {
                "pause": args.pausa,
                "max_errors": args.max_errores,
                "max_tokens": args.max_tokens,
            }
            print(f"Consultando Gemini (hasta {budget} solicitudes)...", flush=True)
            runs[GEMINI] = run(provider, rows, max_requests=budget, **options)
            if args.con_ejemplos:
                examples = load_examples(EXAMPLES)
                left = max(budget - runs[GEMINI].requests, 0)
                runs[GEMINI_WITH_EXAMPLES] = run(
                    provider, rows, max_requests=left, examples=examples, **options
                )
            model = provider.model_version

    now = datetime.now(ZoneInfo("America/Lima")).strftime("%d/%m/%Y %H:%M")
    results = evaluate(rows, runs) | {
        "generated_at": now,
        "dataset": args.datos.as_posix(),
        "dataset_sha256": hashlib.sha256(args.datos.read_bytes()).hexdigest(),
        "model": model,
        "examples": len(examples),
        "note": note,
    }
    text = report(results)
    print(text)
    if GEMINI not in runs and _has_gemini(args.resultados):
        print("Ya hay una evaluación con Gemini guardada: esta corrida no la reemplaza.")
        return 0
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(text, encoding="utf-8")
    export(results, rows, runs, args.resultados)
    print(f"Guardado en {args.salida} y {args.resultados}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
