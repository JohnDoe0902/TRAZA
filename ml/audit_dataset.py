"""Auditoría del dataset de evaluación (C-8): distribución, duplicados, filtraciones y etiquetas
que una persona debe revisar.

Uso:
    python -m ml.audit_dataset

No llama a ninguna API. Si existe el punto de control de Gemini (`ml/results/parcial/
gemini-base.jsonl`), agrega a la lista de revisión las solicitudes donde Gemini y la etiqueta
no coinciden en categoría: no dice quién tiene razón, solo que conviene mirarlas.

Deja `ml/data/revision_humana.csv` (con columnas vacías para la decisión del equipo) y
`docs/evidencias/auditoria_dataset.md`.
"""

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Sequence
from itertools import combinations
from pathlib import Path

from backend.integrations.privacy import redact_personal_data
from ml import evaluate

REVIEW = Path("ml/data/revision_humana.csv")
REPORT = Path("docs/evidencias/auditoria_dataset.md")
NEAR_DUPLICATE = 0.6  # Jaccard de palabras a partir del cual dos textos se parecen demasiado

# Textos del seed (especificación, sección 19). Se usan en try_classifier: no deben repetirse.
SEED_TEXTS = (
    "Laboratorio de cómputo 3 sin internet, tengo clase en una hora",
    "Impresora personal sin tinta",
    "No puedo entrar a la plataforma interna",
    "Tres compañeros sin acceso al sistema de trámites",
    "Posible exposición de credenciales por un correo sospechoso",
)

# Señales por categoría, a partir de las definiciones del clasificador y de la sección 14.3
SIGNALS = {
    "REDES": r"internet|wifi|red |redes|conexi[oó]n|navega|señal|switch|router|punto de acceso",
    "HARDWARE": r"impresora|monitor|proyector|teclado|mouse|cpu|pantalla|disco|bater[ií]a|"
    r"laptop|computadora|equipo|escáner|parlante|cable",
    "SOFTWARE": r"sistema|programa|aplicaci[oó]n|instalar|licencia|actualiza|plataforma|"
    r"software|versi[oó]n",
    "ACCESOS": r"contraseña|clave|cuenta|usuario|permiso|acceso|sesi[oó]n|bloquead",
    "SEGURIDAD": r"phishing|virus|malware|sospechos|cifrad|robo|robaron|sustraj|hacke|"
    r"credenciales|enga[ñn]o|rescate",
}
URGENT = r"examen|en (?:\w+ )?minutos|ahora|hoy|fecha l[ií]mite|en una hora|clase empieza"
MANY = r"\btodos\b|\btodas\b|nadie|ninguna?\b|ning[uú]n|laboratorio|oficina entera|todo el"
MANY_WITHOUT_ACCESS = (
    r"(?:nadie|ninguno|ning[uú]n|todos|todo el|oficina entera|compañeros|docentes|alumnos)"
    r".*(?:sin acceso|no pueden? (?:entrar|iniciar)|(?<!pueden )puede (?:entrar|iniciar)"
    r"|no entran|sin usuario)"
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", normalize(text)) if len(w) > 3}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def content(row: evaluate.Row) -> str:
    return f"{row.text.title}. {row.text.description}"


def label_flags(row: evaluate.Row) -> list[str]:
    """Motivos objetivos para que una persona mire la etiqueta. No la cambian."""
    text = normalize(content(row))
    labels = row.labels
    flags = []
    hits = [c for c, pattern in SIGNALS.items() if re.search(normalize(pattern), text)]
    others = [c for c in hits if c != labels["category"]]
    if labels["category"] != "SEGURIDAD" and "SEGURIDAD" in hits:
        flags.append("menciona señales de seguridad y no está como SEGURIDAD")
    if labels["category"] == "OTROS" and others:
        flags.append(f"OTROS pero menciona {', '.join(others)}")
    elif labels["category"] not in (*hits, "SEGURIDAD") and others:
        # SEGURIDAD no se reconoce por palabras (engaños, equipos extraños): no se marca así
        flags.append(f"{labels['category']} sin señales propias; menciona {', '.join(others)}")
    if re.search(MANY_WITHOUT_ACCESS, text) and labels["category"] == "ACCESOS":
        flags.append(
            "varias personas sin acceso a un sistema: la especificación (TRZ-0004) lo trata "
            "como SOFTWARE"
        )
    if re.search(URGENT, text) and labels["urgency"] == "BAJA":
        flags.append("menciona un plazo inmediato y la urgencia es BAJA")
    if re.search(MANY, text) and labels["impact"] == "INDIVIDUAL":
        flags.append("menciona a varias personas o un ambiente y el impacto es INDIVIDUAL")
    return flags


def gemini_disagreements(rows: Sequence[evaluate.Row], path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    answered = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry.get("prediction"):
            answered[entry["key"]] = entry["prediction"]["category"]
    return {
        row.key: answered[row.key]
        for row in rows
        if row.key in answered and answered[row.key] != row.labels["category"]
    }


def audit(rows: Sequence[evaluate.Row], examples: Sequence[evaluate.Row]) -> dict[str, object]:
    texts = [content(row) for row in rows]
    exact = [
        (i, j)
        for i, j in combinations(range(len(rows)), 2)
        if normalize(texts[i]) == normalize(texts[j])
    ]
    same_title = [
        (i, j)
        for i, j in combinations(range(len(rows)), 2)
        if normalize(rows[i].text.title) == normalize(rows[j].text.title)
    ]
    bags = [words(t) for t in texts]
    near = [
        (i, j, round(jaccard(bags[i], bags[j]), 2))
        for i, j in combinations(range(len(rows)), 2)
        if jaccard(bags[i], bags[j]) >= NEAR_DUPLICATE
    ]
    example_leaks = [
        (e.text.title, rows[i].text.title, round(jaccard(words(content(e)), bags[i]), 2))
        for e in examples
        for i in range(len(rows))
        if jaccard(words(content(e)), bags[i]) >= NEAR_DUPLICATE
        or normalize(e.text.title) == normalize(rows[i].text.title)
    ]
    seed_leaks = [
        (seed, rows[i].text.title)
        for seed in SEED_TEXTS
        for i in range(len(rows))
        if jaccard(words(seed), bags[i]) >= NEAR_DUPLICATE
    ]
    personal = [i for i, t in enumerate(texts) if redact_personal_data(t) != t]
    return {
        "rows": len(rows),
        "distribution": {
            key: dict(sorted(Counter(r.labels[key] for r in rows).items()))
            for key in evaluate.FIELDS
        },
        "category_priority": Counter((r.labels["category"], r.labels["priority"]) for r in rows),
        "exact_duplicates": exact,
        "same_title": same_title,
        "near_duplicates": near,
        "example_leaks": example_leaks,
        "seed_leaks": seed_leaks,
        "personal_data": personal,
        "flags": {i: label_flags(row) for i, row in enumerate(rows) if label_flags(row)},
    }


def _filled_by_hand(path: Path) -> dict[str, tuple[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {
            line["clave"]: (line["decision_equipo"], line["etiqueta_corregida"])
            for line in csv.DictReader(file)
            if line["decision_equipo"] or line["etiqueta_corregida"]
        }


def write_review(
    rows: Sequence[evaluate.Row], result: dict, disagreements: dict[str, str], path: Path
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    filled = _filled_by_hand(path)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            (
                "fila",
                "clave",
                "titulo",
                "descripcion",
                "categoria",
                "impacto",
                "urgencia",
                "motivos",
                "gemini_sugiere",
                "decision_equipo",
                "etiqueta_corregida",
            )
        )
        for i, row in enumerate(rows):
            reasons = list(result["flags"].get(i, []))
            if row.key in disagreements:
                reasons.append("Gemini no coincide en categoría")
            if not reasons:
                continue
            count += 1
            writer.writerow(
                (
                    i + 2,  # línea del CSV original, contando el encabezado
                    row.key,
                    row.text.title,
                    row.text.description,
                    row.labels["category"],
                    row.labels["impact"],
                    row.labels["urgency"],
                    "; ".join(reasons),
                    disagreements.get(row.key, ""),
                    *filled.get(row.key, ("", "")),
                )
            )
    return count


def _group(flag: str) -> str:
    if flag.startswith("OTROS pero"):
        return "OTROS que menciona equipos, programas o cuentas"
    if "sin señales propias" in flag:
        return "sin palabras de su categoría y con palabras de otra"
    return flag


def report(
    rows: Sequence[evaluate.Row], result: dict, disagreements: dict[str, str], reviewed: int
) -> str:
    def title(i: int) -> str:
        return f"«{rows[i].text.title}» (línea {i + 2})"

    dist = result["distribution"]
    lines = [
        "# Auditoría del dataset de evaluación",
        "",
        "Generado por `python -m ml.audit_dataset`. Revisa `ml/data/tickets_v2.csv` sin llamar "
        "a ninguna API. Las señales son reglas simples para elegir qué mirar: **no corrigen "
        "etiquetas**; esa decisión es del equipo.",
        "",
        "## Tamaño y distribución",
        "",
        f"- Solicitudes: {result['rows']}.",
    ]
    for key, (label, _) in evaluate.FIELDS.items():
        values = ", ".join(f"{k} {v}" for k, v in dist[key].items())
        lines.append(f"- {label}: {values}.")
    lines += [
        "",
        "## Duplicados y filtraciones",
        "",
        f"- Textos idénticos: {len(result['exact_duplicates'])}.",
        f"- Títulos repetidos: {len(result['same_title'])}.",
        f"- Pares muy parecidos (Jaccard ≥ {NEAR_DUPLICATE} en palabras de más de 3 letras): "
        f"{len(result['near_duplicates'])}.",
    ]
    for i, j, score in result["near_duplicates"]:
        lines.append(f"  - {title(i)} y {title(j)}: {score}")
    lines += [
        f"- Ejemplos del pedido (`ejemplos_v1.csv`) repetidos o casi repetidos en lo evaluado: "
        f"{len(result['example_leaks'])}.",
        f"- Textos del seed (los de `try_classifier`) dentro del dataset: "
        f"{len(result['seed_leaks'])}.",
        f"- Solicitudes con correos o teléfonos: {len(result['personal_data'])}.",
        "",
        "## Etiquetas para validación humana",
        "",
        f"{reviewed} solicitudes quedan en `ml/data/revision_humana.csv`. Se revisan con "
        "`python -m ml.review_dataset revisar` (ver `docs/evidencias/revision_etiquetas.md`).",
        "",
    ]
    reasons = Counter(_group(flag) for flags in result["flags"].values() for flag in flags)
    if disagreements:
        reasons["Gemini no coincide en categoría"] = len(disagreements)
    lines += evaluate._table(
        ("Motivo", "Solicitudes"), sorted(reasons.items(), key=lambda x: -x[1])
    )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audita el dataset de evaluación.")
    parser.add_argument("--datos", type=Path, default=evaluate.DATASET)
    parser.add_argument("--revision", type=Path, default=REVIEW)
    parser.add_argument("--salida", type=Path, default=REPORT)
    parser.add_argument("--gemini", type=Path, default=evaluate.CHECKPOINTS / "gemini-base.jsonl")
    args = parser.parse_args(argv)
    # Al redirigir la salida en Windows, cp1252 no tiene todos los símbolos
    sys.stdout.reconfigure(errors="replace")

    rows = evaluate.load_rows(args.datos)
    examples = evaluate.load_rows(evaluate.EXAMPLES)
    result = audit(rows, examples)
    disagreements = gemini_disagreements(rows, args.gemini)
    reviewed = write_review(rows, result, disagreements, args.revision)
    text = report(rows, result, disagreements, reviewed)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
