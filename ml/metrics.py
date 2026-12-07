"""Métricas de clasificación sin librerías extra. Una etiqueta sin aciertos posibles vale 0."""

from collections import Counter
from collections.abc import Sequence

Pairs = Sequence[tuple[str, str]]  # (real, predicha)


def accuracy(pairs: Pairs) -> float:
    return sum(expected == got for expected, got in pairs) / len(pairs)


def per_class(pairs: Pairs) -> dict[str, dict[str, float]]:
    """Precisión, recall, F1 y soporte de cada etiqueta que aparece como real o predicha."""
    report = {}
    for label in sorted({label for pair in pairs for label in pair}):
        hits = sum(expected == label == got for expected, got in pairs)
        support = sum(expected == label for expected, _ in pairs)
        predicted = sum(got == label for _, got in pairs)
        report[label] = {
            "precision": hits / predicted if predicted else 0.0,
            "recall": hits / support if support else 0.0,
            "f1": 2 * hits / (support + predicted),
            "support": support,
        }
    return report


def summary(pairs: Pairs) -> dict[str, object]:
    """Exactitud y promedios macro (cada clase pesa igual) y ponderado (pesa su soporte)."""
    classes = per_class(pairs)
    keys = ("precision", "recall", "f1")
    return {
        "accuracy": accuracy(pairs),
        "macro": {key: sum(c[key] for c in classes.values()) / len(classes) for key in keys},
        "weighted": {
            key: sum(c[key] * c["support"] for c in classes.values()) / len(pairs) for key in keys
        },
        "classes": classes,
    }


def macro_f1(pairs: Pairs) -> float:
    return summary(pairs)["macro"]["f1"]


def confusion(pairs: Pairs, labels: Sequence[str]) -> list[list[int]]:
    counts = Counter(pairs)
    return [[counts[(expected, got)] for got in labels] for expected in labels]


def percentile(values: Sequence[float], share: float) -> float:
    """Percentil con interpolación lineal, igual que percentile_cont de PostgreSQL."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * share
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)
