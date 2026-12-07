"""CP-29: la copia de seguridad se restaura completa (B-11).

Corre docker/backup.sh de verdad dentro del contenedor de la base. Es el mismo script que usa
el servicio backup del servidor. Luego restaura la copia en una base aparte y cuenta las filas.
Necesita el servicio db de docker compose encendido con los datos del seed. Si no está se
salta. Pasa en CI porque allí se usa otro PostgreSQL.
"""

import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE_DB = "traza"
RESTORED_DB = "traza_cp29"
WORK_DIR = "/tmp/traza-cp29"
TABLES = ("users", "tickets", "ticket_events", "notifications", "confirmations")
KEEP = 7
OLD_COPIES = 8


@dataclass(frozen=True)
class BackupRun:
    output: str
    files: list[str]
    before: dict[str, int]
    restored: dict[str, int]
    after: dict[str, int]


def in_db(*command: str, stdin: bytes | None = None, env: dict[str, str] | None = None) -> str:
    options = [arg for name, value in (env or {}).items() for arg in ("-e", f"{name}={value}")]
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", *options, "db", *command],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    return result.stdout.decode()


def count_rows(database: str) -> dict[str, int]:
    query = " UNION ALL ".join(f"SELECT '{table}', count(*) FROM {table}" for table in TABLES)
    out = in_db("psql", "-U", "traza", "-d", database, "-qtA", "-F", " ", "-c", query)
    return {name: int(total) for name, total in (line.split() for line in out.splitlines())}


def db_service_running() -> bool:
    if shutil.which("docker") is None:
        return False
    result = subprocess.run(
        ["docker", "compose", "ps", "--status", "running", "--services"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result.returncode == 0 and "db" in result.stdout.split()


def clean_up() -> None:
    in_db("dropdb", "-U", "traza", "--if-exists", "--force", RESTORED_DB)
    in_db("rm", "-rf", WORK_DIR)


@pytest.fixture(scope="module")
def backup_run() -> Iterator[BackupRun]:
    if not db_service_running():
        pytest.skip("El servicio db de docker compose no está encendido")
    before = count_rows(SOURCE_DB)
    if before["tickets"] == 0:
        pytest.skip("La base traza no tiene tickets. Corre python -m backend.scripts.seed")

    clean_up()
    # Copias viejas de mentira para ver que se borran las que pasan del límite
    old = "; ".join(
        f"touch -d '2020-01-0{day} 00:00' {WORK_DIR}/traza-2020010{day}-000000.dump"
        for day in range(1, OLD_COPIES + 1)
    )
    in_db("sh", "-c", f"mkdir -p {WORK_DIR}; {old}")
    try:
        output = in_db(
            "sh",
            "-s",
            "once",
            stdin=(ROOT / "docker" / "backup.sh").read_bytes(),
            env={
                "BACKUP_DIR": WORK_DIR,
                "BACKUP_KEEP": str(KEEP),
                "PGUSER": "traza",
                "PGDATABASE": SOURCE_DB,
            },
        )
        after = count_rows(SOURCE_DB)
        files = sorted(in_db("ls", "-1", WORK_DIR).split())
        in_db("createdb", "-U", "traza", RESTORED_DB)
        in_db(
            "pg_restore",
            "-U",
            "traza",
            "-d",
            RESTORED_DB,
            "--no-owner",
            "--exit-on-error",
            f"{WORK_DIR}/{files[-1]}",
        )
        restored = count_rows(RESTORED_DB)
        yield BackupRun(output, files, before, restored, after)
    finally:
        clean_up()


def test_cp29_la_copia_se_restaura_con_tickets_y_bitacora(backup_run: BackupRun) -> None:
    assert backup_run.restored["tickets"] > 0
    assert backup_run.restored["ticket_events"] >= backup_run.restored["tickets"]
    for table in TABLES:
        # La app no borra filas. Todo lo que había al empezar la copia tiene que volver
        # y nada que no existiera al terminarla
        before, restored, after = (
            backup_run.before[table],
            backup_run.restored[table],
            backup_run.after[table],
        )
        assert before <= restored <= after, table


def test_la_copia_deja_solo_las_ultimas_siete(backup_run: BackupRun) -> None:
    assert len(backup_run.files) == KEEP
    assert "traza-20200101-000000.dump" not in backup_run.files
    assert "traza-20200102-000000.dump" not in backup_run.files
    # La nueva queda con su nombre final y sin temporales a medias
    assert backup_run.files[-1].startswith("traza-20")
    assert not backup_run.files[-1].startswith("traza-2020")
    assert all(name.endswith(".dump") for name in backup_run.files)
    assert "Copia lista" in backup_run.output
