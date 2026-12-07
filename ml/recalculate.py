"""Vuelve a calcular las métricas con las etiquetas actuales y las predicciones guardadas (C-8).

Uso:
    python -m ml.recalculate

No llama a ninguna API. Toma de ml/results/**/predicciones.csv lo que respondió cada clasificador
y lo compara con las etiquetas que hoy tiene el dataset. Conserva las mismas solicitudes en cada
tramo (desarrollo y validación): `ml.evaluate` ordena por categoría, así que volver a correrlo
tras una corrección cambiaría qué filas caen en cada tramo.

La latencia, los tokens y los pedidos son los de la corrida original. Las predicciones siguen
valiendo porque dependen del texto, no de la etiqueta; si cambiara un texto, se detiene.
"""

import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ml import evaluate, review_dataset

# Carpeta de resultados -> informe que se regenera
EVALUATIONS = {
    evaluate.RESULTS: evaluate.REPORT,
    evaluate.RESULTS / "validacion": Path("docs/evidencias/modelo_v2_validacion.md"),
}
# Datos de la ejecución original, que no dependen de las etiquetas
EXECUTION = ("requests", "resumed", "tokens", "stopped", "latency_ms")


def stored_runs(
    path: Path, by_key: dict[str, evaluate.Row]
) -> tuple[list[evaluate.Row], dict[str, evaluate.Run]]:
    with path.open(encoding="utf-8", newline="") as file:
        lines = list(csv.DictReader(file))
    keys = list(dict.fromkeys(x["clave"] for x in sorted(lines, key=lambda x: int(x["fila"]))))
    missing = [key for key in keys if key not in by_key]
    if missing:
        raise ValueError(
            f"{len(missing)} solicitudes de {path} ya no están en el dataset: cambió su texto "
            "y las predicciones guardadas no sirven para ellas"
        )
    position = {key: index for index, key in enumerate(keys)}
    runs: dict[str, evaluate.Run] = {}
    for line in lines:
        run = runs.setdefault(line["clasificador"], evaluate.Run())
        index = position[line["clave"]]
        run.latencies[index] = float(line["latencia_ms"])
        run.tokens_by_row[index] = int(line["tokens"]) if line["tokens"] else None
        if line["error"]:
            run.failed[index] = line["error"]
        else:
            run.predictions[index] = {key: line[f"{key}_predicha"] for key in evaluate.FIELDS}
    return [by_key[key] for key in keys], runs


def recalculate(
    folder: Path, dataset: Path, reviewed: dict[str, int], now: datetime
) -> tuple[dict, list[evaluate.Row], dict[str, evaluate.Run]]:
    old = json.loads((folder / "evaluacion.json").read_text(encoding="utf-8"))
    by_key = {row.key: row for row in evaluate.load_rows(dataset)}
    rows, runs = stored_runs(folder / "predicciones.csv", by_key)
    results = evaluate.evaluate(rows, runs)
    for name, variant in results["variants"].items():
        variant.update(
            {k: old["variants"][name][k] for k in EXECUTION if k in old["variants"][name]}
        )
    note = (
        f"Recalculado el {now:%d/%m/%Y %H:%M} con las predicciones guardadas del "
        f"{old.get('first_generated_at') or old['generated_at']}, sin llamar a Gemini."
    )
    kept = [n for n in old.get("notes") or [] if not n.startswith("Recalculado")]
    meta = {k: old.get(k) for k in ("title", "dataset", "first_row", "slice", "model", "examples")}
    results |= meta | {
        "generated_at": now.strftime("%d/%m/%Y %H:%M"),
        "first_generated_at": old.get("first_generated_at") or old["generated_at"],
        "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "review": reviewed,
        "notes": [*kept, note],
    }
    return results, rows, runs


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recalcula las métricas sin llamar a la API.")
    parser.add_argument("--datos", type=Path, default=evaluate.DATASET)
    parser.add_argument("--decisiones", type=Path, default=review_dataset.DECISIONS)
    parser.add_argument("--destino", type=Path, help="escribe en esta carpeta, para comparar")
    args = parser.parse_args(argv)

    cases = review_dataset.build_cases(evaluate.load_rows(args.datos), {})
    reviewed = review_dataset.status(cases, review_dataset.load_decisions(args.decisiones))
    now = datetime.now(ZoneInfo("America/Lima"))
    for folder, report in EVALUATIONS.items():
        results, rows, runs = recalculate(folder, args.datos, reviewed, now)
        if args.destino:
            folder = args.destino / folder.name
            report = args.destino / report.name
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(evaluate.report(results), encoding="utf-8")
        evaluate.export(results, rows, runs, folder)
        print(f"{report}: {results['compared']} solicitudes comparadas")
    print(f"Etiquetas revisadas: {reviewed['revisadas']} de {reviewed['total']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
