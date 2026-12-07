"""Mide TRAZA con 100, 1 000 y 10 000 tickets y con 10, 25 y 50 usuarios a la vez.

Uso, desde la raíz del repositorio y con PostgreSQL local encendido:
    python scripts/carga/matriz.py --salida docs/evidencias/rendimiento

Crea una base `traza_carga_<volumen>` por volumen y la reutiliza si ya existe. Cada medición
corre sobre una copia que se borra al terminar. Levanta su propia web y su propio worker en el
puerto 8001, con reglas en vez de Gemini. Nunca apunta a un servidor que no sea este equipo.
"""

import argparse
import csv
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psycopg
from sqlalchemy.engine import URL, make_url

sys.path.insert(0, os.getcwd())
from backend.core.config import get_settings  # noqa: E402

PORT = "8001"
RUN_DATABASE = "traza_carga_corrida"
PYTHON = sys.executable


def connect(url: URL, database: str) -> psycopg.Connection:
    return psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        dbname=database,
        autocommit=True,
    )


def exists(server: psycopg.Connection, database: str) -> bool:
    query = "SELECT 1 FROM pg_database WHERE datname = %s"
    return server.execute(query, (database,)).fetchone() is not None


def environment(url: URL, database: str) -> dict[str, str]:
    return os.environ | {
        "DATABASE_URL": url.set(database=database).render_as_string(hide_password=False),
        "APP_ENV": "development",
        "CLASSIFIER_PROVIDER": "rules",
        "MESSAGE_COMPOSER": "templates",
        "NOTIFICATION_PROVIDER": "simulated",
        "SENTRY_DSN": "",
        "CARGA_PASSWORD": get_settings().seed_password.get_secret_value(),
        "CARGA_CUENTAS": "200",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": os.getcwd(),
    }


def run(env: dict[str, str], *args: str) -> str:
    done = subprocess.run([PYTHON, *args], env=env, capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"Falló {' '.join(args)}:\n{done.stderr[-2000:]}")
    return done.stdout


def prepare(server: psycopg.Connection, url: URL, volume: int) -> str:
    database = f"traza_carga_{volume}"
    if not exists(server, database):
        server.execute(f"CREATE DATABASE {database}")
        env = environment(url, database)
        run(env, "-m", "alembic", "upgrade", "head")
        run(env, "-m", "backend.scripts.seed")
        run(env, "scripts/carga/poblar.py", str(volume))
    return database


def measure(url: URL, users: int, seconds: int, work: Path) -> dict[str, dict[str, str]]:
    """Levanta web y worker, corre Locust y devuelve sus filas por nombre de pedido."""
    env = environment(url, RUN_DATABASE)
    processes = []
    log = (work / "servidor.log").open("wb")
    try:
        for args in (
            ["-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", PORT],
            ["-m", "backend.workers.process_outbox"],
        ):
            processes.append(subprocess.Popen([PYTHON, *args], env=env, stdout=log, stderr=log))
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
                break
            except OSError:
                time.sleep(1)
        subprocess.run(
            [
                PYTHON,
                "-m",
                "locust",
                "-f",
                "scripts/carga/locustfile.py",
                "--headless",
                "--users",
                str(users),
                "--spawn-rate",
                "10",
                "--run-time",
                f"{seconds}s",
                "--host",
                f"http://127.0.0.1:{PORT}",
                "--csv",
                str(work / "locust"),
                "--only-summary",
            ],
            env=env,
            capture_output=True,
        )
    finally:
        for process in processes:
            process.terminate()
            process.wait(timeout=30)
        log.close()
    failures = (work / "locust_failures.csv").read_text(encoding="utf-8").strip().splitlines()
    if len(failures) > 1:
        print("  fallos:", " | ".join(failures[1:6]), flush=True)
    with (work / "locust_stats.csv").open(encoding="utf-8") as file:
        return {f"{row['Type']} {row['Name']}".strip(): row for row in csv.DictReader(file)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--volumenes", type=int, nargs="+", default=[100, 1000, 10000])
    parser.add_argument("--usuarios", type=int, nargs="+", default=[10, 25, 50])
    parser.add_argument("--segundos", type=int, default=60)
    parser.add_argument("--salida", type=Path, required=True)
    args = parser.parse_args()

    url = make_url(get_settings().database_url)
    if url.host not in ("localhost", "127.0.0.1"):
        sys.exit("La medición solo corre contra PostgreSQL de este equipo.")
    args.salida.mkdir(parents=True, exist_ok=True)
    summary, detail, queries = [], [], []

    with connect(url, url.database) as server:
        for volume in args.volumenes:
            base = prepare(server, url, volume)
            output = run(environment(url, base), "scripts/carga/consultas.py")
            lines = [line for line in output.splitlines() if line.count(",") == 5]
            queries += [{"tickets": volume} | row for row in csv.DictReader(lines)]

            for users in args.usuarios:
                server.execute(f"DROP DATABASE IF EXISTS {RUN_DATABASE} WITH (FORCE)")
                server.execute(f"CREATE DATABASE {RUN_DATABASE} TEMPLATE {base}")
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
                    rows = measure(url, users, args.segundos, Path(work))
                for name, row in rows.items():
                    record = {
                        "tickets": volume,
                        "usuarios": users,
                        "pedido": name,
                        "pedidos": int(row["Request Count"]),
                        "fallos": int(row["Failure Count"]),
                        "media_ms": round(float(row["Average Response Time"])),
                        "p50_ms": row["50%"],
                        "p95_ms": row["95%"],
                        "p99_ms": row["99%"],
                        "pedidos_s": round(float(row["Requests/s"]), 1),
                    }
                    (summary if name == "Aggregated" else detail).append(record)
                total = summary[-1]
                print(
                    f"{volume:>6} tickets {users:>3} usuarios: {total['pedidos']} pedidos, "
                    f"{total['fallos']} fallos, p95 {total['p95_ms']} ms, "
                    f"p99 {total['p99_ms']} ms, {total['pedidos_s']} pedidos/s",
                    flush=True,
                )
        server.execute(f"DROP DATABASE IF EXISTS {RUN_DATABASE} WITH (FORCE)")

    for name, records in (("resumen", summary), ("por_pedido", detail), ("consultas", queries)):
        with (args.salida / f"{name}.csv").open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)


if __name__ == "__main__":
    main()
