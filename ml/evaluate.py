"""Evaluación controlada del clasificador contra el dataset etiquetado (C-8, C-9).

Uso:
    python -m ml.evaluate                                   # solo reglas, sin gastar nada
    python -m ml.evaluate --gemini --limite 200             # además, Gemini real
    python -m ml.evaluate --gemini --desde 100 --variantes base,v2,ejemplos \\
        --salida docs/evidencias/modelo_v2_validacion.md --resultados ml/results/validacion

Gemini real solo se usa con --gemini y nunca pasa de --max-solicitudes ni de --max-tokens por
corrida. Un error suyo no se reemplaza por reglas: se cuenta (en producción habría sido un
respaldo) y las comparaciones usan solo las solicitudes que todos respondieron.

Cada respuesta de Gemini se anota en `ml/results/parcial/<variante>.jsonl` apenas llega. Una
corrida cortada (cuota, red, Ctrl+C) se reanuda sin repetir lo ya respondido; los errores
tampoco se repiten salvo que se pida --reintentar-errores. Lo anotado vale solo para el mismo
modelo, las mismas instrucciones y los mismos ejemplos.

Variantes de Gemini: `base` (instrucciones en uso), `v2` (candidatas de `ml/prompts.py`) y
`ejemplos` (base con los ejemplos de `ml/data/ejemplos_v1.csv`, como hace C-9).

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
from ml import metrics, prompts

DATASET = Path("ml/data/tickets_v2.csv")
EXAMPLES = Path("ml/data/ejemplos_v1.csv")
RESULTS = Path("ml/results")
CHECKPOINTS = RESULTS / "parcial"
REPORT = Path("docs/evidencias/modelo_v2.md")
RULES = "Reglas"
GEMINI = "Gemini"
GEMINI_WITH_EXAMPLES = "Gemini con ejemplos"
GEMINI_V2 = "Gemini instrucciones v2"
# Variante pedida en la línea de órdenes -> (nombre en el informe, instrucciones, con ejemplos)
VARIANTS = {
    "base": (GEMINI, "v1", False),
    "v2": (GEMINI_V2, "v2", False),
    "ejemplos": (GEMINI_WITH_EXAMPLES, "v1", True),
}
FIELDS = {
    "category": ("Categoría", [label.value for label in Category]),
    "priority": ("Prioridad (matriz)", [label.value for label in Priority]),
    "impact": ("Impacto", [label.value for label in Impact]),
    "urgency": ("Urgencia", [label.value for label in Urgency]),
}
# Tipo de excepción -> tipo de falla que se informa. Lo que no está aquí cuenta como «otro».
ERROR_KINDS = {
    "TimeoutError": "tiempo agotado",
    "APITimeoutError": "tiempo agotado",
    "RateLimitError": "cuota agotada",
    "InternalServerError": "error del servidor",
    "APIConnectionError": "error del servidor",
    "APIStatusError": "error del servidor",
    "ProviderOutputError": "respuesta inválida",
    "ValidationError": "respuesta inválida",
}


@dataclass(frozen=True)
class Row:
    text: TicketText
    labels: dict[str, str]

    @property
    def key(self) -> str:
        """Identifica la solicitud por su contenido, no por su posición en el archivo."""
        content = "\x1f".join((self.text.title, self.text.description, self.text.location or ""))
        return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


@dataclass
class Run:
    """Lo que respondió un clasificador, por posición de la solicitud evaluada."""

    predictions: dict[int, dict[str, str]] = field(default_factory=dict)
    failed: dict[int, str] = field(default_factory=dict)
    latencies: dict[int, float] = field(default_factory=dict)  # milisegundos
    tokens_by_row: dict[int, int | None] = field(default_factory=dict)
    requests: int = 0  # pedidos hechos en esta corrida (los reanudados no cuentan)
    tokens: int = 0  # tokens gastados en esta corrida
    resumed: int = 0  # respuestas tomadas del punto de control
    stopped: str | None = None

    @property
    def errors(self) -> Counter[str]:
        return Counter(self.failed.values())


class Checkpoint:
    """Respuestas ya obtenidas de una variante, en un JSONL que crece línea a línea."""

    def __init__(self, path: Path, config: dict[str, object]) -> None:
        self.path = path
        self.config = hashlib.sha256(
            json.dumps(config, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:16]
        self.saved: dict[str, dict] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line) if line.strip() else None
                if entry and entry.get("config") == self.config:
                    self.saved[entry["key"]] = entry  # vale la última de cada solicitud

    def get(self, row: Row, retry_errors: bool = False) -> dict | None:
        entry = self.saved.get(row.key)
        if entry is None or (retry_errors and entry["error"]):
            return None
        return entry

    def add(self, row: Row, entry: dict) -> None:
        entry = {"key": row.key, "config": self.config} | entry
        self.saved[row.key] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")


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


def error_kind(name: str) -> str:
    return ERROR_KINDS.get(name, "otro")


def run(
    provider: ClassificationProvider,
    rows: Sequence[Row],
    *,
    pause: float = 0.0,
    max_errors: int = 5,
    max_requests: int | None = None,
    max_tokens: int | None = None,
    examples: tuple[ClassificationExample, ...] = (),
    checkpoint: Checkpoint | None = None,
    retry_errors: bool = False,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.perf_counter,
) -> Run:
    """Clasifica cada solicitud hasta terminar, agotar un límite o fallar varias veces seguidas.

    Lo que ya está en el punto de control se reutiliza sin llamar al proveedor ni esperar.
    """
    result = Run()
    streak = 0
    asked = False
    for index, row in enumerate(rows):
        saved = checkpoint.get(row, retry_errors) if checkpoint else None
        if saved is not None:
            result.resumed += 1
            result.latencies[index] = saved["latency_ms"]
            result.tokens_by_row[index] = saved.get("tokens")
            if saved["error"]:
                result.failed[index] = saved["error"]
            else:
                result.predictions[index] = saved["prediction"]
            continue
        if max_requests is not None and result.requests >= max_requests:
            result.stopped = "límite de solicitudes"
            break
        if max_tokens is not None and result.tokens >= max_tokens:
            result.stopped = "límite de tokens"
            break
        if asked and pause:
            sleep(pause)
        asked = True
        started = clock()
        try:
            output = provider.classify(replace(row.text, examples=examples))
        except Exception as exc:  # se cuenta el tipo, sin el detalle del proveedor
            output = None
            result.failed[index] = type(exc).__name__
        result.latencies[index] = (clock() - started) * 1000
        usage = getattr(provider, "last_usage", None) or {}
        result.requests += usage.get("requests", 1)
        spent = usage.get("total_tokens")
        result.tokens += spent or 0
        result.tokens_by_row[index] = spent
        prediction = (
            None if output is None else make_labels(output.category, output.impact, output.urgency)
        )
        if checkpoint is not None:
            checkpoint.add(
                row,
                {
                    "error": result.failed.get(index),
                    "latency_ms": round(result.latencies[index], 1),
                    "tokens": spent,
                    "prediction": prediction,
                    "at": datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds"),
                },
            )
        if prediction is None:
            streak += 1
            if streak >= max_errors:
                result.stopped = "errores seguidos"
                break
            continue
        streak = 0
        result.predictions[index] = prediction
    return result


def _latency(times: Sequence[float]) -> dict[str, float] | None:
    if not times:
        return None
    return {
        "mean": sum(times) / len(times),
        "p50": metrics.percentile(times, 0.5),
        "p95": metrics.percentile(times, 0.95),
        "p99": metrics.percentile(times, 0.99),
        "max": max(times),
    }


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
        known_tokens = [t for t in result.tokens_by_row.values() if t is not None]
        variant: dict[str, object] = {
            "attempted": attempted,
            "answered": len(result.predictions),
            "success_rate": len(result.predictions) / attempted if attempted else None,
            "errors": dict(result.errors),
            "errors_by_kind": dict(Counter(error_kind(e) for e in result.failed.values())),
            "error_rate": len(result.failed) / attempted if attempted else None,
            # Las que no se llegaron a pedir porque la corrida se detuvo
            "not_attempted": len(rows) - attempted,
            "stopped": result.stopped,
            "requests": result.requests,
            "resumed": result.resumed,
            "tokens": result.tokens,
            "tokens_known": {
                "rows": len(known_tokens),
                "total": sum(known_tokens),
                "mean": sum(known_tokens) / len(known_tokens) if known_tokens else None,
            },
            "latency_ms": _latency(list(result.latencies.values())),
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


def _execution(variants: dict) -> list[str]:
    rows, failures = [], []
    for name, v in variants.items():
        latency = v["latency_ms"]
        tokens = v.get("tokens_known") or {}
        rows.append(
            (
                name,
                f"{v['answered']} de {v['attempted']}",
                _percent(v.get("success_rate")),
                v.get("not_attempted", 0),
                f"{latency['mean']:.0f} / {latency['p50']:.0f} / {latency['p95']:.0f} / "
                f"{latency['p99']:.0f}"
                if latency
                else "—",
                "—" if name == RULES else f"{v['requests']} (+{v.get('resumed', 0)} reanudadas)",
                "—" if not tokens.get("rows") else f"{tokens['total']} en {tokens['rows']} filas",
                v["stopped"] or "no",
            )
        )
        if v["errors"]:
            kinds = ", ".join(f"{k} ×{n}" for k, n in v["errors_by_kind"].items())
            raw = ", ".join(f"`{k}` ×{n}" for k, n in v["errors"].items())
            failures.append((name, sum(v["errors"].values()), kinds, raw))
    header = (
        "Clasificador",
        "Respondidas",
        "Tasa de éxito",
        "Sin pedir",
        "Latencia media / P50 / P95 / P99 (ms)",
        "Pedidos nuevos",
        "Tokens",
        "Se detuvo",
    )
    lines = _table(header, rows)
    lines += ["", "Fallas (en el sistema habrían ido al respaldo por reglas):", ""]
    if failures:
        lines += _table(("Clasificador", "Fallas", "Por tipo", "Excepción"), failures)
    else:
        lines.append("Ninguna.")
    return lines


def _review_note(review: dict[str, int] | None) -> str:
    if not review or not review["revisadas"]:
        return (
            "Falta que el equipo las revise (`python -m ml.review_dataset`): hasta entonces las "
            "cifras son preliminares."
        )
    note = (
        f"Revisadas por personas: {review['revisadas']} de {review['total']} "
        f"({review['corregidas']} corregidas), en `ml/data/decisiones_revision.csv`."
    )
    if review["revisadas"] < review["total"]:
        note += " Mientras falten, las cifras son preliminares."
    return note


def report(results: dict[str, object]) -> str:
    variants: dict = results["variants"]
    scored = {name: v for name, v in variants.items() if v["fields"]}
    title = results.get("title") or "Evaluación del clasificador (C-8)"
    lines = [
        f"# {title}",
        "",
        f"Generado por `python -m ml.evaluate` el {results['generated_at']} (hora de Lima). "
        "Es una evaluación controlada: no son cifras de uso del sistema.",
        "",
        f"- Datos: `{results['dataset']}` (sha256 `{results['dataset_sha256'][:12]}`), "
        f"{results['evaluated']} solicitudes evaluadas ({results.get('slice', 'todas')}) y "
        f"{results['compared']} comparadas: las que todos los clasificadores respondieron.",
        "- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. "
        + _review_note(results.get("review")),
    ]
    if results.get("model"):
        lines.append(f"- Modelo de Gemini: `{results['model']}`.")
    if results.get("examples"):
        lines.append(
            f"- Ejemplos en el pedido: {results['examples']}, de un archivo aparte del evaluado."
        )
    for note in results.get("notes") or []:
        lines.append(f"- {note}")

    lines += ["", "## Ejecución", "", *_execution(variants)]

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
            ("clasificador", "fila", "clave", "titulo", "error", "tipo_error", "latencia_ms")
            + ("tokens",)
            + tuple(f"{key}_real" for key in FIELDS)
            + tuple(f"{key}_predicha" for key in FIELDS)
        )
        offset = results.get("first_row", 0)
        for name, result in runs.items():
            for index, latency in result.latencies.items():
                predicted = result.predictions.get(index, {})
                error = result.failed.get(index, "")
                tokens = result.tokens_by_row.get(index)
                writer.writerow(
                    (name, offset + index + 1, rows[index].key, rows[index].text.title, error)
                    + (error_kind(error) if error else "", f"{latency:.1f}")
                    + ("" if tokens is None else tokens,)
                    + tuple(rows[index].labels[key] for key in FIELDS)
                    + tuple(predicted.get(key, "") for key in FIELDS)
                )


def _has_gemini(folder: Path) -> bool:
    path = folder / "evaluacion.json"
    if not path.exists():
        return False
    saved = json.loads(path.read_text(encoding="utf-8"))
    return bool(saved["variants"].get(GEMINI, {}).get("answered"))


def _variants(text: str) -> list[str]:
    chosen = [name.strip() for name in text.split(",") if name.strip()]
    unknown = set(chosen) - set(VARIANTS)
    if unknown or not chosen:
        raise argparse.ArgumentTypeError(f"variantes válidas: {', '.join(VARIANTS)}")
    return chosen


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa el clasificador con el dataset.")
    parser.add_argument("--datos", type=Path, default=DATASET)
    parser.add_argument("--salida", type=Path, default=REPORT)
    parser.add_argument("--resultados", type=Path, default=RESULTS)
    parser.add_argument("--parcial", type=Path, default=CHECKPOINTS, help="puntos de control")
    parser.add_argument("--titulo", help="título del informe")
    parser.add_argument("--desde", type=int, default=0, help="salta las primeras N solicitudes")
    parser.add_argument("--limite", type=int, help="evalúa solo N solicitudes")
    parser.add_argument("--gemini", action="store_true", help="llama a la API real de Gemini")
    parser.add_argument(
        "--variantes", type=_variants, default=["base"], help="base, v2 y/o ejemplos"
    )
    parser.add_argument("--con-ejemplos", action="store_true", help="igual a sumar «ejemplos»")
    parser.add_argument("--max-solicitudes", type=int, default=100, help="tope de pedidos nuevos")
    parser.add_argument("--max-tokens", type=int, help="tope de tokens nuevos")
    parser.add_argument("--pausa", type=float, default=5.0, help="segundos entre pedidos")
    parser.add_argument("--max-errores", type=int, default=5, help="errores seguidos para parar")
    parser.add_argument("--reintentar-errores", action="store_true", help="repite las fallas")
    parser.add_argument("--sin-reanudar", action="store_true", help="ignora lo ya respondido")
    args = parser.parse_args(argv)
    if args.con_ejemplos and "ejemplos" not in args.variantes:
        args.variantes.append("ejemplos")

    ordered = spread(load_rows(args.datos))
    end = None if args.limite is None else args.desde + args.limite
    rows = ordered[args.desde : end]
    runs = {RULES: run(factory.get_fallback_classifier(), rows)}
    model = None
    notes: list[str] = []
    examples: tuple[ClassificationExample, ...] = ()
    if not args.gemini:
        notes.append("Gemini: no se midió en esta corrida (falta pedirlo con `--gemini`).")
    else:
        settings = get_settings()
        key = settings.gemini_api_key
        if key is None or not key.get_secret_value():
            notes.append("Gemini: **pendiente**, falta `GEMINI_API_KEY`.")
        else:
            model = settings.gemini_model or ""
            client = factory.gemini_client(settings)
            budget = args.max_solicitudes
            tokens_left = args.max_tokens
            for variant in args.variantes:
                name, version, with_examples = VARIANTS[variant]
                used = load_examples(EXAMPLES) if with_examples else ()
                examples = used or examples
                provider = GeminiProvider(client, model, prompts.INSTRUCTIONS[version])
                config = {
                    "model": model,
                    "instructions": prompts.INSTRUCTIONS[version],
                    "examples": [e.title for e in used],
                }
                checkpoint = (
                    None
                    if args.sin_reanudar
                    else Checkpoint(args.parcial / f"gemini-{variant}.jsonl", config)
                )
                print(f"{name}: hasta {budget} pedidos nuevos...", flush=True)
                runs[name] = run(
                    provider,
                    rows,
                    pause=args.pausa,
                    max_errors=args.max_errores,
                    max_requests=budget,
                    max_tokens=tokens_left,
                    examples=used,
                    checkpoint=checkpoint,
                    retry_errors=args.reintentar_errores,
                )
                budget = max(budget - runs[name].requests, 0)
                if tokens_left is not None:
                    tokens_left = max(tokens_left - runs[name].tokens, 0)
                model = provider.model_version or model

    now = datetime.now(ZoneInfo("America/Lima")).strftime("%d/%m/%Y %H:%M")
    last = args.desde + len(rows)
    results = evaluate(rows, runs) | {
        "title": args.titulo,
        "generated_at": now,
        "dataset": args.datos.as_posix(),
        "dataset_sha256": hashlib.sha256(args.datos.read_bytes()).hexdigest(),
        "first_row": args.desde,
        "slice": f"filas {args.desde + 1} a {last} en el orden intercalado",
        "model": model,
        "examples": len(examples),
        "notes": notes,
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
