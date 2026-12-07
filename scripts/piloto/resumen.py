"""Tasa de tareas completadas y tiempos del piloto.

Uso: python scripts/piloto/resumen.py tiempos.csv

El CSV sigue docs/piloto/plantillas/tiempos.csv: participante, tarea (T1 a T6), segundos,
resultado (sola, con ayuda, no logró) y observacion. Imprime una tabla en Markdown para el
informe. El puntaje SUS lo calcula scripts/piloto/sus.py.
"""

import csv
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median

TASKS = ("T1", "T2", "T3", "T4", "T5", "T6")
ALONE, HELPED, FAILED = "sola", "con ayuda", "no logró"
RESULTS = (ALONE, HELPED, FAILED)


@dataclass(frozen=True)
class Attempt:
    participant: str
    task: str
    seconds: float | None
    result: str


@dataclass(frozen=True)
class Summary:
    attempts: int
    alone: int
    helped: int
    failed: int
    mean_seconds: float | None  # solo de las tareas completadas
    median_seconds: float | None

    @property
    def completion(self) -> float | None:
        return (self.alone + self.helped) / self.attempts if self.attempts else None


def read(lines: Iterable[str]) -> list[Attempt]:
    attempts, seen = [], set()
    for number, row in enumerate(csv.DictReader(lines), start=2):
        participant, task = row["participante"].strip(), row["tarea"].strip().upper()
        result = row["resultado"].strip().lower()
        if not any((participant, task, result, row["segundos"].strip())):
            continue
        if not participant or task not in TASKS or result not in RESULTS:
            raise ValueError(f"Línea {number}: revisa participante, tarea y resultado {RESULTS}")
        if (participant, task) in seen:
            raise ValueError(f"Línea {number}: {participant} ya tiene la tarea {task}")
        seen.add((participant, task))
        text = row["segundos"].strip()
        seconds = float(text.replace(",", ".")) if text else None
        if (seconds is None and result != FAILED) or (seconds is not None and seconds <= 0):
            raise ValueError(f"Línea {number}: falta el tiempo en segundos o no es positivo")
        attempts.append(Attempt(participant, task, seconds, result))
    return attempts


def summarize(attempts: Sequence[Attempt]) -> Summary:
    count = {result: sum(a.result == result for a in attempts) for result in RESULTS}
    times = [a.seconds for a in attempts if a.result != FAILED and a.seconds is not None]
    return Summary(
        attempts=len(attempts),
        alone=count[ALONE],
        helped=count[HELPED],
        failed=count[FAILED],
        mean_seconds=mean(times) if times else None,
        median_seconds=median(times) if times else None,
    )


def table(attempts: Sequence[Attempt]) -> str:
    def row(label: str, s: Summary) -> str:
        completion = "—" if s.completion is None else f"{s.completion:.0%}"
        times = (
            "— | —" if s.mean_seconds is None else f"{s.mean_seconds:.0f} | {s.median_seconds:.0f}"
        )
        return (
            f"| {label} | {s.attempts} | {completion} | {s.alone} | {s.helped} | {s.failed} "
            f"| {times} |"
        )

    lines = [
        "| Tarea | Intentos | Completadas | Sin ayuda | Con ayuda | No logradas "
        "| Media (s) | Mediana (s) |",
        "|---|---|---|---|---|---|---|---|",
        *[row(task, summarize([a for a in attempts if a.task == task])) for task in TASKS],
        row("**Total**", summarize(attempts)),
    ]
    return "\n".join(lines)


def main() -> int:
    if len(sys.argv) != 2:
        print("Uso: python scripts/piloto/resumen.py tiempos.csv")
        return 2
    sys.stdout.reconfigure(errors="replace")
    with Path(sys.argv[1]).open(encoding="utf-8-sig", newline="") as file:
        attempts = read(file)
    if not attempts:
        print("No hay tiempos registrados todavía.")
        return 1
    participants = len({a.participant for a in attempts})
    print(f"Participantes: {participants}\n\n{table(attempts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
