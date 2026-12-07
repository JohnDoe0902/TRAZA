"""Puntaje SUS de las respuestas del piloto.

Uso: python scripts/piloto/sus.py respuestas.csv

El CSV es el que exporta Google Forms. Toma las columnas cuyo título empieza con "1." hasta "10.",
cada una con un número del 1 (totalmente en desacuerdo) al 5 (totalmente de acuerdo).
"""

import csv
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from statistics import mean, median

QUESTION = re.compile(r"^\s*(\d{1,2})\.")


def score(answers: Sequence[int]) -> float:
    """De 0 a 100. Las preguntas impares son favorables y las pares desfavorables."""
    if len(answers) != 10 or any(answer not in range(1, 6) for answer in answers):
        raise ValueError("Se necesitan 10 respuestas del 1 al 5")
    points = sum(
        answer - 1 if number % 2 else 5 - answer for number, answer in enumerate(answers, start=1)
    )
    return points * 2.5


def scores(lines: Iterable[str]) -> list[float]:
    reader = csv.DictReader(lines)
    columns = {}
    for name in reader.fieldnames or []:
        found = QUESTION.match(name)
        if found:
            columns[int(found.group(1))] = name
    if sorted(columns) != list(range(1, 11)):
        raise ValueError('El CSV necesita las preguntas numeradas del "1." al "10."')
    return [score([int(row[columns[number]]) for number in range(1, 11)]) for row in reader]


def main() -> int:
    if len(sys.argv) != 2:
        print("Uso: python scripts/piloto/sus.py respuestas.csv")
        return 2
    with Path(sys.argv[1]).open(encoding="utf-8-sig", newline="") as file:
        results = scores(file)
    if not results:
        print("No hay respuestas todavía.")
        return 1
    for number, value in enumerate(results, start=1):
        print(f"P{number}: {value:.1f}")
    print(
        f"\nParticipantes: {len(results)} · promedio {mean(results):.1f} · "
        f"mediana {median(results):.1f} · mínimo {min(results):.1f} · máximo {max(results):.1f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
