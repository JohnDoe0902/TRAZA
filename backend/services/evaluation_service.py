"""Resumen de la última evaluación controlada del clasificador, para mostrarlo en el panel.

Lee lo que deja `python -m ml.evaluate`. No son cifras de uso: salen de un dataset etiquetado.
"""

import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[2] / "ml" / "results" / "evaluacion.json"


def latest(path: Path = RESULTS) -> dict[str, object] | None:
    """None si no hay evaluación guardada o el archivo no se puede leer."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = []
        for name, variant in data["variants"].items():
            fields = variant["fields"]
            latency = variant["latency_ms"]
            rows.append(
                {
                    "name": name,
                    "answered": variant["answered"],
                    "attempted": variant["attempted"],
                    "error_rate": variant["error_rate"],
                    "latency_ms": latency["mean"] if latency else None,
                    "category": _scores(fields.get("category")),
                    "priority": _scores(fields.get("priority")),
                }
            )
        return {
            "generated_at": data["generated_at"],
            "compared": data["compared"],
            "model": data["model"],
            "rows": rows,
        }
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _scores(field: dict | None) -> tuple[float, float] | None:
    """(exactitud, F1 macro) de un campo."""
    return (field["accuracy"], field["macro"]["f1"]) if field else None
