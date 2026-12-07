"""Mide TRAZA con 100, 1 000 y 10 000 tickets y con 10, 25 y 50 usuarios a la vez.

Uso, desde la raíz del repositorio y con PostgreSQL local encendido:
    python scripts/carga/matriz.py --salida docs/evidencias/rendimiento
    python scripts/carga/matriz.py --perfil panel --salida docs/evidencias/rendimiento_panel

El perfil «mixto» reparte solicitantes, técnicos y administradores; el perfil «panel» solo
simula administradores que consultan el panel, su API y el CSV. Además de Locust, mide la CPU y
la memoria del proceso web y de PostgreSQL mientras dura cada combinación. De la memoria se
informan la mediana (uso sostenido) y el máximo, que recoge los picos de los inicios de sesión.

Crea una base `traza_carga_<volumen>` por volumen y la reutiliza si ya existe. Cada medición
corre sobre una copia que se borra al terminar. Levanta su propia web y su propio worker en el
puerto 8001, con reglas en vez de Gemini. Nunca apunta a un servidor que no sea este equipo.
"""

import argparse
import csv
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import psutil
import psycopg
from sqlalchemy.engine import URL, make_url

sys.path.insert(0, os.getcwd())
from backend.core.config import get_settings  # noqa: E402

PORT = "8001"
RUN_DATABASE = "traza_carga_corrida"
PYTHON = sys.executable
PROFILES = {"mixto": ["Requester", "Technician", "Admin"], "panel": ["PanelAdmin"]}


def _cpu(process: psutil.Process) -> float:
    """CPU desde la última lectura, en % de un núcleo; 0 si el proceso ya terminó."""
    try:
        return process.cpu_percent(None)
    except psutil.Error:
        return 0.0


def _rss(process: psutil.Process) -> float:
    try:
        return process.memory_info().rss / 2**20
    except psutil.Error:
        return 0.0


class Usage:
    """Muestrea cada segundo la CPU y la memoria de la web y de PostgreSQL."""

    def __init__(self, web: subprocess.Popen) -> None:
        self.web = psutil.Process(web.pid)
        self.samples: list[tuple[float, float, float]] = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)

    @staticmethod
    def postgres() -> list[psutil.Process]:
        return [p for p in psutil.process_iter(["name"]) if p.info["name"] == "postgres.exe"]

    def web_tree(self, known: dict[int, psutil.Process]) -> list[psutil.Process]:
        """La web y sus hijos de ahora: en Windows el python del venv lanza otro proceso."""
        try:
            current = [self.web, *self.web.children(recursive=True)]
        except psutil.Error:
            return []
        # Se reutiliza cada objeto: cpu_percent mide desde su lectura anterior
        return [known.setdefault(process.pid, process) for process in current]

    def loop(self) -> None:
        time.sleep(2)  # el proceso hijo de la web aparece después de arrancar
        known: dict[int, psutil.Process] = {}
        postgres = self.postgres()
        for process in self.web_tree(known) + postgres:
            _cpu(process)
        while not self.stop.wait(1):
            tree = self.web_tree(known)
            web = sum(_cpu(process) for process in tree)
            pg = sum(_cpu(process) for process in postgres)
            self.samples.append((web, pg, sum(_rss(process) for process in tree)))

    def __enter__(self) -> "Usage":
        self.thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop.set()
        self.thread.join(timeout=5)

    def summary(self) -> dict[str, float]:
        if not self.samples:
            names = ("cpu_web_media", "cpu_web_max", "cpu_pg_media")
            return dict.fromkeys((*names, "ram_web_mediana_mb", "ram_web_max_mb"), 0)
        web, pg, memory = zip(*self.samples, strict=True)
        return {
            "cpu_web_media": round(sum(web) / len(web)),
            "cpu_web_max": round(max(web)),
            "cpu_pg_media": round(sum(pg) / len(pg)),
            "ram_web_mediana_mb": round(statistics.median(memory)),
            "ram_web_max_mb": round(max(memory)),
        }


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


def measure(
    url: URL, users: int, seconds: int, work: Path, profile: str
) -> tuple[dict[str, dict[str, str]], dict[str, float]]:
    """Levanta web y worker, corre Locust y devuelve sus filas por pedido y el uso de recursos."""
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
        usage = Usage(processes[0])
        with usage:
            subprocess.run(
                [
                    PYTHON,
                    "-m",
                    "locust",
                    "-f",
                    "scripts/carga/locustfile.py",
                    *PROFILES[profile],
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
        rows = {f"{row['Type']} {row['Name']}".strip(): row for row in csv.DictReader(file)}
    return rows, usage.summary()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--volumenes", type=int, nargs="+", default=[100, 1000, 10000])
    parser.add_argument("--usuarios", type=int, nargs="+", default=[10, 25, 50])
    parser.add_argument("--segundos", type=int, default=60)
    parser.add_argument("--salida", type=Path, required=True)
    parser.add_argument("--perfil", choices=PROFILES, default="mixto")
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
                    rows, usage = measure(url, users, args.segundos, Path(work), args.perfil)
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
                    if name == "Aggregated":
                        summary.append(record | usage)
                    else:
                        detail.append(record)
                total = summary[-1]
                print(
                    f"{volume:>6} tickets {users:>3} usuarios: {total['pedidos']} pedidos, "
                    f"{total['fallos']} fallos, p95 {total['p95_ms']} ms, "
                    f"p99 {total['p99_ms']} ms, {total['pedidos_s']} pedidos/s, "
                    f"CPU web {total['cpu_web_media']} %, RAM web mediana "
                    f"{total['ram_web_mediana_mb']} MB (máx. {total['ram_web_max_mb']})",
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
