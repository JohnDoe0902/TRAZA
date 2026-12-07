"""Mide el clasificador contra el dataset etiquetado y escribe la evidencia (C-8, C-9).

Uso: python -m ml.evaluate [--limite 60] [--pausa 5] [--ejemplos 5]

Las reglas siempre se miden. Gemini solo si hay GEMINI_API_KEY: llama a la API real y consume
cuota, por eso nunca se ejecuta en pytest. Un error de Gemini no se reemplaza por reglas: se
cuenta, y la comparación usa solo las solicitudes que Gemini sí respondió.
"""

import argparse
import csv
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
from backend.models.enums import Category, Impact, Urgency
from backend.services.priority_rules import compute_priority

DATASET = Path("ml/data/tickets_v2.csv")
REPORT = Path("docs/evidencias/modelo_v2.md")
RULES = "Reglas"
FIELDS = {
    "category": "Categoría",
    "impact": "Impacto",
    "urgency": "Urgencia",
    "priority": "Prioridad (matriz)",
}


@dataclass(frozen=True)
class Row:
    text: TicketText
    labels: dict[str, str]


@dataclass
class Run:
    """Lo que respondió un clasificador, por posición de la solicitud evaluada."""

    predictions: dict[int, dict[str, str]] = field(default_factory=dict)
    errors: Counter[str] = field(default_factory=Counter)
    stopped: bool = False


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


def as_example(row: Row) -> ClassificationExample:
    return ClassificationExample(
        title=row.text.title,
        description=row.text.description,
        category=Category(row.labels["category"]),
        impact=Impact(row.labels["impact"]),
        urgency=Urgency(row.labels["urgency"]),
    )


def run(
    provider: ClassificationProvider,
    rows: Sequence[Row],
    *,
    pause: float = 0.0,
    max_errors: int = 5,
    examples: tuple[ClassificationExample, ...] = (),
    sleep: Callable[[float], None] = time.sleep,
) -> Run:
    """Clasifica cada solicitud. Varios errores seguidos suelen ser cuota agotada: se detiene."""
    result = Run()
    streak = 0
    for index, row in enumerate(rows):
        if index and pause:
            sleep(pause)
        try:
            output = provider.classify(replace(row.text, examples=examples))
        except Exception as exc:  # se cuenta el tipo, sin el detalle del proveedor
            result.errors[type(exc).__name__] += 1
            streak += 1
            if streak >= max_errors:
                result.stopped = True
                break
            continue
        streak = 0
        result.predictions[index] = make_labels(output.category, output.impact, output.urgency)
    return result


def accuracy(pairs: Sequence[tuple[str, str]]) -> float:
    return sum(expected == got for expected, got in pairs) / len(pairs)


def macro_f1(pairs: Sequence[tuple[str, str]]) -> float:
    """Promedio simple del F1 de cada clase, para que las pocas pesen igual que las muchas."""
    labels = {label for pair in pairs for label in pair}
    scores = []
    for label in labels:
        hits = sum(expected == label == got for expected, got in pairs)
        total = sum(expected == label for expected, _ in pairs)
        predicted = sum(got == label for _, got in pairs)
        scores.append(2 * hits / (total + predicted))
    return sum(scores) / len(scores)


def confusion(pairs: Sequence[tuple[str, str]]) -> list[str]:
    names = [category.value for category in Category]
    counts = Counter(pairs)
    lines = [
        "| Real \\ Predicha | " + " | ".join(names) + " |",
        "|---" * (len(names) + 1) + "|",
    ]
    for expected in names:
        cells = " | ".join(str(counts[(expected, got)]) for got in names)
        lines.append(f"| {expected} | {cells} |")
    return lines


def report(
    rows: Sequence[Row],
    runs: dict[str, Run],
    *,
    dataset: Path,
    model: str | None = None,
    examples: int = 0,
    note: str | None = None,
) -> str:
    answered = {name: result for name, result in runs.items() if result.predictions}
    common = set(range(len(rows)))
    for result in answered.values():
        common &= result.predictions.keys()
    indexes = sorted(common)

    def pairs(name: str, key: str) -> list[tuple[str, str]]:
        return [(rows[i].labels[key], answered[name].predictions[i][key]) for i in indexes]

    today = datetime.now(ZoneInfo("America/Lima")).strftime("%d/%m/%Y %H:%M")
    lines = [
        "# Evaluación del clasificador (C-8)",
        "",
        f"Generado por `python -m ml.evaluate` el {today} (hora de Lima).",
        "",
        f"- Datos: `{dataset.as_posix()}`, {len(rows)} solicitudes evaluadas.",
        "- Las solicitudes son sintéticas y sus etiquetas se redactaron con ayuda de IA. "
        "Falta que el equipo las revise: hasta entonces las cifras son preliminares.",
    ]
    if model:
        lines.append(f"- Modelo de Gemini: `{model}`.")
    if examples:
        lines.append(f"- Ejemplos enviados a Gemini: {examples}, fuera de las evaluadas.")
    if note:
        lines.append(f"- {note}")
    for name, result in runs.items():
        if name == RULES:
            continue
        detail = f"- {name}: respondió {len(result.predictions)} de {len(rows)}"
        if result.errors:
            kinds = ", ".join(f"{kind} ×{count}" for kind, count in result.errors.most_common())
            detail += f"; errores: {kinds}"
        if result.stopped:
            detail += "; se detuvo por errores seguidos"
        lines.append(detail + ".")

    if not indexes:
        return "\n".join([*lines, "", "No hay solicitudes comunes para comparar."]) + "\n"

    lines += ["", f"## Resultados sobre {len(indexes)} solicitudes", ""]
    header = "| Campo | " + " | ".join(f"{n}: exactitud | {n}: F1 macro" for n in answered) + " |"
    lines += [header, "|---" * (1 + 2 * len(answered)) + "|"]
    for key, label in FIELDS.items():
        cells = " | ".join(
            f"{accuracy(pairs(name, key)):.1%} | {macro_f1(pairs(name, key)):.3f}"
            for name in answered
        )
        lines.append(f"| {label} | {cells} |")
    for name in answered:
        lines += ["", f"## Matriz de confusión de categoría: {name}", ""]
        lines += confusion(pairs(name, "category"))
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa el clasificador con el dataset.")
    parser.add_argument("--datos", type=Path, default=DATASET)
    parser.add_argument("--salida", type=Path, default=REPORT)
    parser.add_argument("--limite", type=int, help="evalúa solo las primeras N (cuida la cuota)")
    parser.add_argument("--pausa", type=float, default=5.0, help="segundos entre pedidos a Gemini")
    parser.add_argument("--ejemplos", type=int, default=0, help="compara además con N ejemplos")
    parser.add_argument("--max-errores", type=int, default=5, help="errores seguidos para parar")
    parser.add_argument("--solo-reglas", action="store_true")
    args = parser.parse_args(argv)

    ordered = spread(load_rows(args.datos))
    examples = tuple(as_example(row) for row in ordered[: args.ejemplos])
    rows = ordered[args.ejemplos :][: args.limite]

    runs = {RULES: run(factory.get_fallback_classifier(), rows)}
    model = note = None
    settings = get_settings()
    key = settings.gemini_api_key
    if args.solo_reglas:
        note = "Gemini: no se midió en esta corrida (`--solo-reglas`)."
    elif key is None or not key.get_secret_value():
        note = "Gemini: **pendiente**, falta `GEMINI_API_KEY`."
    else:
        provider = GeminiProvider(factory.gemini_client(settings), settings.gemini_model or "")
        options = {"pause": args.pausa, "max_errors": args.max_errores}
        print(f"Consultando Gemini: {len(rows)} solicitudes...")
        runs["Gemini"] = run(provider, rows, **options)
        if examples:
            print(f"Consultando Gemini con {len(examples)} ejemplos...")
            runs["Gemini con ejemplos"] = run(provider, rows, examples=examples, **options)
        model = provider.model_version

    text = report(
        rows,
        runs,
        dataset=args.datos,
        model=model,
        examples=len(examples) if "Gemini con ejemplos" in runs else 0,
        note=note,
    )
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(text, encoding="utf-8")
    print(text)
    print(f"Guardado en {args.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
