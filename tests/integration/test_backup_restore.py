"""CP-29: la copia de seguridad se restaura completa (B-11).

Corre docker/backup.sh de verdad dentro del contenedor de la base. Es el mismo script que usa
el servicio backup del servidor. Luego restaura la copia en una base aparte y cuenta las filas.
Necesita el servicio db de docker compose encendido con los datos del seed. Si no está se
salta. Pasa en CI porque allí se usa otro PostgreSQL. También revisa que una copia que falla
porque la base aún no responde se intente otra vez como pasa al reiniciar la máquina, y que
las fotos adjuntas se copien al lado de la base con la misma fecha (D-100).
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
# Hace de volumen de las fotos. Los nombres son como los que pone la web (D-99)
PHOTOS_DIR = "/tmp/traza-cp29-fotos"
PHOTOS = ("3f2a9c.jpg", "b71e04.png")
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
    # Lo que trae el paquete de fotos más nuevo, según tar -tf
    archived: list[str]

    @property
    def dumps(self) -> list[str]:
        return [name for name in self.files if name.endswith(".dump")]

    @property
    def archives(self) -> list[str]:
        return [name for name in self.files if name.endswith("-fotos.tar")]


def photo_names(listing: list[str]) -> list[str]:
    """Las fotos de un tar -tf, sin la carpeta raíz ./ y sin el ./ de adelante."""
    return sorted(line.removeprefix("./") for line in listing if not line.endswith("/"))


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
    in_db("rm", "-rf", WORK_DIR, PHOTOS_DIR)


@pytest.fixture(scope="module")
def backup_run() -> Iterator[BackupRun]:
    if not db_service_running():
        pytest.skip("El servicio db de docker compose no está encendido")
    before = count_rows(SOURCE_DB)
    if before["tickets"] == 0:
        pytest.skip("La base traza no tiene tickets. Corre python -m backend.scripts.seed")

    clean_up()
    # Copias viejas de mentira, de la base y de las fotos, para ver que se borran las que
    # pasan del límite
    old = "; ".join(
        f"touch -d '2020-01-0{day} 00:00' {WORK_DIR}/traza-2020010{day}-000000.dump"
        f" {WORK_DIR}/traza-2020010{day}-000000-fotos.tar"
        for day in range(1, OLD_COPIES + 1)
    )
    photos = " ".join(f"{PHOTOS_DIR}/{name}" for name in PHOTOS)
    in_db("sh", "-c", f"mkdir -p {WORK_DIR} {PHOTOS_DIR}; {old}; touch {photos}")
    try:
        output = in_db(
            "sh",
            "-s",
            "once",
            stdin=(ROOT / "docker" / "backup.sh").read_bytes(),
            env={
                "BACKUP_DIR": WORK_DIR,
                "BACKUP_KEEP": str(KEEP),
                "BACKUP_ATTACHMENTS_DIR": PHOTOS_DIR,
                "PGUSER": "traza",
                "PGDATABASE": SOURCE_DB,
            },
        )
        after = count_rows(SOURCE_DB)
        files = sorted(in_db("ls", "-1", WORK_DIR).split())
        newest_dump = [name for name in files if name.endswith(".dump")][-1]
        newest_archive = [name for name in files if name.endswith("-fotos.tar")][-1]
        archived = in_db("tar", "-tf", f"{WORK_DIR}/{newest_archive}").split()
        in_db("createdb", "-U", "traza", RESTORED_DB)
        in_db(
            "pg_restore",
            "-U",
            "traza",
            "-d",
            RESTORED_DB,
            "--no-owner",
            "--exit-on-error",
            f"{WORK_DIR}/{newest_dump}",
        )
        restored = count_rows(RESTORED_DB)
        yield BackupRun(output, files, before, restored, after, archived)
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
    assert len(backup_run.dumps) == KEEP
    assert "traza-20200101-000000.dump" not in backup_run.dumps
    assert "traza-20200102-000000.dump" not in backup_run.dumps
    # La nueva queda con su nombre final y sin temporales a medias
    assert backup_run.dumps[-1].startswith("traza-20")
    assert not backup_run.dumps[-1].startswith("traza-2020")
    assert sorted(backup_run.dumps + backup_run.archives) == backup_run.files
    assert "Copia lista" in backup_run.output


def test_las_fotos_se_copian_con_la_fecha_de_la_base_y_el_mismo_limite(
    backup_run: BackupRun,
) -> None:
    # Las fotos no están en la base y pg_dump no las ve (D-99). Van en un paquete aparte con
    # la misma fecha para saber qué fotos van con qué copia de la base (D-100)
    assert backup_run.archives[-1] == backup_run.dumps[-1].removesuffix(".dump") + "-fotos.tar"
    assert photo_names(backup_run.archived) == sorted(PHOTOS)
    assert len(backup_run.archives) == KEEP
    assert "traza-20200102-000000-fotos.tar" not in backup_run.archives
    assert f"Fotos listas: {backup_run.archives[-1]} ({len(PHOTOS)} fotos," in backup_run.output


# --- Reintentos cuando la base aún no responde -----------------------------------------------

# Misma imagen que el servicio backup del servidor. La contraseña es la de desarrollo del compose
BACKUP_IMAGE = "postgres:16-alpine"
DB_CONTAINER = "traza-db"
RETRY_DB = "traza_reintento"
RETRY_DIR = "/tmp/traza-reintento"
FILES_MARK = "== archivos =="
RETRY_ENV = {
    "BACKUP_DIR": RETRY_DIR,
    "BACKUP_RETRY_SECONDS": "1",
    "PGHOST": "127.0.0.1",
    "PGUSER": "traza",
    "PGPASSWORD": "traza",
    "PGDATABASE": RETRY_DB,
}


def run_script(shell: str, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    """Corre backup.sh en un contenedor aparte que comparte la red de la base.

    No corre dentro de la base porque ahí un proceso cortado con una señal hace que
    PostgreSQL se reinicie entero.
    """
    options = [arg for name, value in env.items() for arg in ("-e", f"{name}={value}")]
    return subprocess.run(
        ["docker", "run", "--rm", "-i", f"--network=container:{DB_CONTAINER}", *options]
        + [BACKUP_IMAGE, "sh", "-c", shell],
        input=(ROOT / "docker" / "backup.sh").read_bytes(),
        capture_output=True,
        timeout=60,
        check=False,
    )


def run_loop_for(seconds: int, env: dict[str, str], meanwhile: str = "") -> tuple[str, list[str]]:
    """El modo normal nunca termina porque después de copiar espera al próximo ciclo.

    Por eso se corta con timeout. `meanwhile` corre en segundo plano al mismo tiempo.
    Devuelve lo que escribió el script y los archivos que dejó.
    """
    shell = f"timeout {seconds} sh -s loop; echo '{FILES_MARK}'; ls -A {RETRY_DIR}"
    if meanwhile:
        shell = f"({meanwhile}) & {shell}"
    output, _, files = run_script(shell, env).stdout.decode().partition(FILES_MARK)
    return output, files.split()


@pytest.fixture
def retry_area() -> Iterator[None]:
    if not db_service_running():
        pytest.skip("El servicio db de docker compose no está encendido")
    in_db("dropdb", "-U", "traza", "--if-exists", "--force", RETRY_DB)
    yield
    in_db("dropdb", "-U", "traza", "--if-exists", "--force", RETRY_DB)


@pytest.mark.usefixtures("retry_area")
def test_la_copia_se_intenta_otra_vez_si_la_base_aun_no_responde() -> None:
    # Como al reiniciar la máquina. La base aparece después del primer intento
    output, files = run_loop_for(
        6, {**RETRY_ENV, "BACKUP_RETRIES": "5"}, meanwhile=f"sleep 1; createdb {RETRY_DB}"
    )
    assert "La copia falló" in output
    assert "Intento 2 de 5 en 1 s" in output
    assert "Copia lista" in output
    assert "Sin copia en este ciclo" not in output
    assert len(files) == 1
    assert files[0].endswith(".dump")


@pytest.mark.usefixtures("retry_area")
def test_la_copia_se_rinde_al_llegar_al_limite_de_intentos() -> None:
    # La base nunca aparece. No queda ninguna copia y el script espera al próximo ciclo
    output, files = run_loop_for(3, {**RETRY_ENV, "BACKUP_RETRIES": "2"})
    assert output.count("La copia falló") == 2
    assert "Intento 2 de 2 en 1 s" in output
    assert "Sin copia en este ciclo después de 2 intentos" in output
    assert files == []


@pytest.mark.parametrize("name", ["BACKUP_RETRIES", "BACKUP_RETRY_SECONDS"])
@pytest.mark.usefixtures("retry_area")
def test_los_reintentos_deben_ser_numeros_mayores_que_cero(name: str) -> None:
    result = run_script("sh -s once", {**RETRY_ENV, name: "0"})
    assert result.returncode == 2
    message = "BACKUP_RETRIES y BACKUP_RETRY_SECONDS deben ser números mayores que cero"
    assert message in result.stdout.decode()


# --- Fotos con la imagen del servidor (D-100) -------------------------------------------------


@pytest.mark.usefixtures("retry_area")
def test_con_la_imagen_del_servidor_las_fotos_van_junto_a_la_base() -> None:
    # El servidor usa el tar de busybox y no el de la imagen de la base
    photos = " ".join(f"/fotos/{name}" for name in PHOTOS)
    shell = (
        f"createdb {RETRY_DB} && mkdir /fotos && touch {photos} && sh -s once;"
        f" echo '{FILES_MARK}'; ls -A {RETRY_DIR}; echo '{FILES_MARK}';"
        f" tar -tf {RETRY_DIR}/traza-*-fotos.tar"
    )
    result = run_script(shell, {**RETRY_ENV, "BACKUP_ATTACHMENTS_DIR": "/fotos"})
    output, files, archived = result.stdout.decode().split(FILES_MARK)
    dump = next(name for name in files.split() if name.endswith(".dump"))
    assert sorted(files.split()) == sorted([dump, dump.removesuffix(".dump") + "-fotos.tar"])
    assert photo_names(archived.split()) == sorted(PHOTOS)
    assert f"({len(PHOTOS)} fotos," in output


@pytest.mark.usefixtures("retry_area")
def test_si_las_fotos_no_se_pueden_copiar_no_queda_ninguna_copia() -> None:
    # Una copia de la base sin sus fotos parecería completa sin estarlo (D-100)
    shell = (
        f'createdb {RETRY_DB} && sh -s once; echo "salida $?";'
        f" echo '{FILES_MARK}'; ls -A {RETRY_DIR}"
    )
    result = run_script(shell, {**RETRY_ENV, "BACKUP_ATTACHMENTS_DIR": "/no-existe"})
    output, _, files = result.stdout.decode().partition(FILES_MARK)
    assert "No existe la carpeta de fotos /no-existe" in output
    assert "La copia de las fotos falló" in output
    assert "salida 1" in output
    assert files.split() == []
