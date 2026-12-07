"""Cuánta seguridad se escapa cuando Gemini cae y qué ganaría cada opción (D-89).

Uso:
    python -m ml.security_fallback

No llama a ninguna API. La lista ampliada es la que ya usa la auditoría del dataset
(`audit_dataset.SIGNALS`): se escribió para marcar casos, no para acertar estos. No cambia
`rule_provider`.
"""

import re
import sys
from collections.abc import Callable, Sequence

from backend.integrations.rule_provider import RuleProvider, normalize
from backend.models.enums import Category
from ml import audit_dataset, evaluate


def current_rules(row: evaluate.Row) -> bool:
    return RuleProvider().classify(row.text).category == Category.SEGURIDAD


def wider_keywords(row: evaluate.Row) -> bool:
    pattern = normalize(audit_dataset.SIGNALS["SEGURIDAD"])
    return current_rules(row) or bool(
        re.search(pattern, normalize(f"{row.text.title}\n{row.text.description}"))
    )


def every_fallback(row: evaluate.Row) -> bool:
    return True


OPTIONS: dict[str, Callable[[evaluate.Row], bool]] = {
    "Hoy (5 palabras)": current_rules,
    "(b) Más palabras": wider_keywords,
    "(a) Todo respaldo a revisión": every_fallback,
}


def measure(rows: Sequence[evaluate.Row]) -> dict[str, dict[str, int]]:
    """De los respaldos posibles: seguridad retenida, escapada y otros tickets retenidos."""
    results = {}
    for name, held in OPTIONS.items():
        security = [row for row in rows if row.labels["category"] == "SEGURIDAD"]
        others = [row for row in rows if row.labels["category"] != "SEGURIDAD"]
        caught = sum(held(row) for row in security)
        results[name] = {
            "seguridad": len(security),
            "retenida": caught,
            "escapada": len(security) - caught,
            "otros": len(others),
            "otros_retenidos": sum(held(row) for row in others),
        }
    return results


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    ordered = evaluate.spread(evaluate.load_rows(evaluate.DATASET))
    groups = {"200 casos": ordered, "filas 101 a 200": ordered[100:]}
    for label, rows in groups.items():
        print(f"\n{label}")
        for name, r in measure(rows).items():
            print(
                f"  {name:<30} seguridad retenida {r['retenida']:>3} de {r['seguridad']}, "
                f"escapan {r['escapada']:>2}; otros a revisión {r['otros_retenidos']:>3} "
                f"de {r['otros']}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
