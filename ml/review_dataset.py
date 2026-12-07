"""Revisión humana de las etiquetas del dataset de evaluación (C-8).

Uso:
    python -m ml.review_dataset estado
    python -m ml.review_dataset revisar --revisor FH            # los casos marcados
    python -m ml.review_dataset revisar --revisor FH --todas    # además, el resto del dataset
    python -m ml.review_dataset aplicar                         # muestra qué cambiaría
    python -m ml.review_dataset aplicar --confirmar             # corrige el CSV del dataset

No llama a ninguna API: las predicciones son las ya guardadas en ml/results/. Cada decisión se
guarda al momento en ml/data/decisiones_revision.csv, con quién, cuándo y por qué, así que se
puede salir y seguir después. Nada cuenta como revisado si no está en ese archivo, y el dataset
solo cambia con `aplicar --confirmar`. Después: python -m ml.recalculate
"""

import argparse
import csv
import io
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.models.enums import Category, Impact, Urgency
from ml import audit_dataset, evaluate

DECISIONS = Path("ml/data/decisiones_revision.csv")
PREDICTION_FILES = (
    evaluate.RESULTS / "predicciones.csv",
    evaluate.RESULTS / "validacion" / "predicciones.csv",
)
CONFIRMED = "CONFIRMADA"
CORRECTED = "CORREGIDA"
DOUBT = "DUDOSA"  # queda para decidir en equipo: no cuenta como revisada
REVIEWED = (CONFIRMED, CORRECTED)
LABELS = ("category", "impact", "urgency")
CHOICES = {"category": Category, "impact": Impact, "urgency": Urgency}
SPANISH = {"category": "categoria", "impact": "impacto", "urgency": "urgencia"}
COLUMNS = (
    ("clave", "titulo", "decision")
    + tuple(f"{SPANISH[k]}_antes" for k in LABELS)
    + tuple(f"{SPANISH[k]}_final" for k in LABELS)
    + ("justificacion", "revisor", "fecha")
)


@dataclass(frozen=True)
class Case:
    row: evaluate.Row
    reasons: tuple[str, ...]
    predictions: dict[str, dict[str, str] | None]  # None = el clasificador falló


def stored_predictions(paths: Sequence[Path]) -> dict[str, dict[str, dict[str, str] | None]]:
    """Lo que respondió cada clasificador, por clave de solicitud."""
    found: dict[str, dict[str, dict[str, str] | None]] = {}
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as file:
            for line in csv.DictReader(file):
                prediction = (
                    None
                    if line["error"]
                    else {key: line[f"{key}_predicha"] for key in evaluate.FIELDS}
                )
                found.setdefault(line["clave"], {}).setdefault(line["clasificador"], prediction)
    return found


def build_cases(
    rows: Sequence[evaluate.Row], predictions: dict[str, dict[str, dict[str, str] | None]]
) -> list[Case]:
    """Primero los casos con algún motivo para mirarlos; después, el resto."""
    cases = []
    for row in rows:
        answered = predictions.get(row.key, {})
        reasons = audit_dataset.label_flags(row)
        gemini = answered.get(evaluate.GEMINI)
        if gemini and gemini["category"] != row.labels["category"]:
            reasons.append(f"Gemini sugiere {gemini['category']} en vez de la etiqueta")
        cases.append(Case(row, tuple(reasons), answered))
    return sorted(cases, key=lambda case: not case.reasons)


def load_decisions(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {line["clave"]: line for line in csv.DictReader(file)}


def save_decisions(path: Path, decisions: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(decisions.values())
    temporary.replace(path)  # nunca queda a medias


def describe(case: Case) -> str:
    row = case.row
    lines = [
        f"Título:      {row.text.title}",
        f"Descripción: {row.text.description}",
        f"Ubicación:   {row.text.location or '—'}",
        "",
        "Etiqueta actual:   " + _labels(row.labels),
    ]
    for name, prediction in case.predictions.items():
        shown = _labels(prediction) if prediction else "no respondió"
        lines.append(f"{name + ':':<26} {shown}")
    lines += ["", "Por qué mirarlo:"]
    lines += [f"  - {reason}" for reason in case.reasons] or ["  - revisión general"]
    return "\n".join(lines)


def _labels(labels: dict[str, str]) -> str:
    return " · ".join(labels[key] for key in LABELS) + f"  (prioridad {labels['priority']})"


def _choose(key: str, current: str, ask: Callable[[str], str], say: Callable[[str], None]) -> str:
    options = [member.value for member in CHOICES[key]]
    shown = "  ".join(f"{number}={value}" for number, value in enumerate(options, start=1))
    while True:
        answer = ask(f"{SPANISH[key]} [{current}] {shown} (Enter = dejar): ").strip().upper()
        if not answer:
            return current
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        if answer in options:
            return answer
        say("No es una opción.")


def _reason(required: bool, ask: Callable[[str], str], say: Callable[[str], None]) -> str:
    while True:
        text = ask("Justificación" + (": " if required else " (opcional): ")).strip()
        if text or not required:
            return text
        say("Escribe por qué.")


def decide(
    case: Case,
    reviewer: str,
    ask: Callable[[str], str],
    say: Callable[[str], None],
    now: Callable[[], datetime],
) -> dict[str, str] | str:
    """La decisión sobre un caso, o «saltar» / «salir»."""
    while True:
        action = ask("[c]onfirmar  [m]odificar  [d]udosa  [s]altar  [q] salir: ").strip().lower()
        if action in ("s", "q"):
            return "salir" if action == "q" else "saltar"
        if action in ("c", "m", "d"):
            break
    before = {key: case.row.labels[key] for key in LABELS}
    final = dict(before)
    decision = {"c": CONFIRMED, "m": CORRECTED, "d": DOUBT}[action]
    if action == "m":
        final = {key: _choose(key, before[key], ask, say) for key in LABELS}
        if final == before:
            say("No cambiaste nada: queda como confirmada.")
            decision = CONFIRMED
    # Confirmar un caso señalado también se explica: había una duda concreta
    justification = _reason(decision != CONFIRMED or bool(case.reasons), ask, say)
    return (
        {"clave": case.row.key, "titulo": case.row.text.title, "decision": decision}
        | {f"{SPANISH[k]}_antes": before[k] for k in LABELS}
        | {f"{SPANISH[k]}_final": final[k] for k in LABELS}
        | {
            "justificacion": justification,
            "revisor": reviewer,
            "fecha": now().isoformat(timespec="seconds"),
        }
    )


def pending(cases: Sequence[Case], decisions: dict[str, dict[str, str]]) -> list[Case]:
    return [c for c in cases if decisions.get(c.row.key, {}).get("decision") not in REVIEWED]


def review(
    cases: Sequence[Case],
    path: Path,
    reviewer: str,
    *,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
    now: Callable[[], datetime] = lambda: datetime.now(ZoneInfo("America/Lima")),
) -> int:
    decisions = load_decisions(path)
    queue = pending(cases, decisions)
    saved = 0
    for number, case in enumerate(queue, start=1):
        say(f"\n─── Caso {number} de {len(queue)} " + "─" * 40)
        say(describe(case))
        previous = decisions.get(case.row.key)
        if previous:
            say(f"Quedó dudosa ({previous['revisor']}): {previous['justificacion']}")
        result = decide(case, reviewer, ask, say, now)
        if result == "salir":
            break
        if result == "saltar":
            continue
        decisions[case.row.key] = result
        save_decisions(path, decisions)
        saved += 1
    say(f"\nGuardadas {saved} decisiones en {path}.")
    return saved


def status(cases: Sequence[Case], decisions: dict[str, dict[str, str]]) -> dict[str, int]:
    def count(group: Sequence[Case], *values: str) -> int:
        return sum(decisions.get(c.row.key, {}).get("decision") in values for c in group)

    flagged = [c for c in cases if c.reasons or c.row.key in decisions]
    return {
        "total": len(cases),
        "marcados": len(flagged),
        "revisadas": count(cases, *REVIEWED),
        "marcados_revisados": count(flagged, *REVIEWED),
        "corregidas": count(cases, CORRECTED),
        "dudosas": count(cases, DOUBT),
    }


def corrections(
    rows: Sequence[evaluate.Row], decisions: dict[str, dict[str, str]]
) -> dict[str, dict[str, str]]:
    """Etiquetas nuevas por clave, solo de decisiones completas y firmadas.

    Si la etiqueta del dataset ya no es la que se revisó, no se pisa: se avisa.
    """
    changes = {}
    for row in rows:
        entry = decisions.get(row.key)
        if not entry or entry["decision"] != CORRECTED:
            continue
        if not entry["revisor"].strip() or not entry["justificacion"].strip():
            raise ValueError(f"«{entry['titulo']}»: falta quién la revisó o por qué")
        current = {key: row.labels[key] for key in LABELS}
        before = {key: entry[f"{SPANISH[key]}_antes"] for key in LABELS}
        final = {key: CHOICES[key](entry[f"{SPANISH[key]}_final"]).value for key in LABELS}
        if current == final:
            continue  # ya aplicada
        if current != before:
            raise ValueError(f"«{entry['titulo']}»: la etiqueta cambió desde que se revisó")
        changes[row.key] = final
    return changes


def apply(dataset: Path, changes: dict[str, dict[str, str]]) -> None:
    rows = evaluate.load_rows(dataset)
    with dataset.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        columns = list(reader.fieldnames or [])
        lines = list(reader)
    for row, line in zip(rows, lines, strict=True):
        line.update(changes.get(row.key, {}))
    ending = "\r\n" if b"\r\n" in dataset.read_bytes() else "\n"
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator=ending)
    writer.writeheader()
    writer.writerows(lines)
    dataset.write_bytes(output.getvalue().encode("utf-8"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Revisión humana de las etiquetas (C-8).")
    parser.add_argument("accion", choices=("estado", "revisar", "aplicar"))
    parser.add_argument("--revisor", help="iniciales de quien revisa (obligatorio en revisar)")
    parser.add_argument("--todas", action="store_true", help="incluye los casos sin marcas")
    parser.add_argument("--confirmar", action="store_true", help="escribe las correcciones")
    parser.add_argument("--datos", type=Path, default=evaluate.DATASET)
    parser.add_argument("--decisiones", type=Path, default=DECISIONS)
    args = parser.parse_args(argv)
    # Al redirigir la salida en Windows, cp1252 no tiene todos los símbolos
    sys.stdout.reconfigure(errors="replace")

    rows = evaluate.load_rows(args.datos)
    cases = build_cases(rows, stored_predictions(PREDICTION_FILES))
    decisions = load_decisions(args.decisiones)

    if args.accion == "estado":
        s = status(cases, decisions)
        print(
            f"Revisadas {s['revisadas']} de {s['total']} solicitudes "
            f"({s['marcados_revisados']} de {s['marcados']} marcadas).\n"
            f"Corregidas: {s['corregidas']}. Dudosas, para el equipo: {s['dudosas']}. "
            f"Pendientes: {s['total'] - s['revisadas']}."
        )
        return 0
    if args.accion == "revisar":
        if not (args.revisor or "").strip():
            parser.error("revisar necesita --revisor con tus iniciales")
        chosen = [c for c in cases if args.todas or c.reasons or c.row.key in decisions]
        review(chosen, args.decisiones, args.revisor.strip())
        return 0

    changes = corrections(rows, decisions)
    titles = {row.key: row.text.title for row in rows}
    for key, labels in changes.items():
        print(f"- {titles[key]} → {' · '.join(labels[k] for k in LABELS)}")
    if not changes:
        print("No hay correcciones por aplicar.")
    elif not args.confirmar:
        print(f"\n{len(changes)} correcciones. Nada se escribió: repite con --confirmar.")
    else:
        apply(args.datos, changes)
        print(f"\n{len(changes)} correcciones en {args.datos}. Ahora: python -m ml.recalculate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
