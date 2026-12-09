"""D-108: volver_a.sh lleva el servidor a una versión anterior y la comprueba en /health.

Se corre el script de verdad con bash en un repositorio de prueba con su propio "GitHub" (un
repositorio aparte). docker y desplegar.sh son de mentira: anotan cómo los llamaron. Que
/health muestre la versión ya lo prueba D-107; aquí se prueba que se despliega la versión
correcta y que, si algo no cuadra, no se toca nada. Se salta si no hay bash o git.
"""

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "servidor" / "volver_a.sh"
BASH = shutil.which("bash")
GIT = shutil.which("git")
BACK_TO_MAIN = "git switch main && bash scripts/servidor/desplegar.sh"

pytestmark = pytest.mark.skipif(BASH is None or GIT is None, reason="hacen falta bash y git")

# Desde D-107 el desplegar.sh de verdad espera la versión con has_version
DEPLOY = """#!/usr/bin/env bash
# has_version
echo "desplegar $* $(git rev-parse --short HEAD)" >>"$FAKE_LOG"
exit "${FAKE_DEPLOY_EXIT:-0}"
"""
DEPLOY_BEFORE_D107 = """#!/usr/bin/env bash
echo "desplegar viejo" >>"$FAKE_LOG"
"""
DOCKER = """#!/usr/bin/env bash
echo "docker $*" >>"$FAKE_LOG"
echo "copia de mentira"
exit "${FAKE_DOCKER_EXIT:-0}"
"""


@dataclass
class Repo:
    path: Path
    origin: Path
    env: dict[str, str]
    log: Path

    def git(self, *args: str) -> str:
        result = subprocess.run(
            [GIT, *args], cwd=self.path, env=self.env, capture_output=True, check=True
        )
        return result.stdout.decode().strip()

    def write(self, name: str, text: str) -> None:
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def volver_a(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [BASH, "scripts/servidor/volver_a.sh", *args],
            cwd=self.path,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )

    def calls(self) -> list[str]:
        if not self.log.exists():
            return []
        return self.log.read_text(encoding="utf-8").splitlines()


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker = fake_bin / "docker"
    docker.write_text(DOCKER, encoding="utf-8", newline="\n")
    docker.chmod(0o755)
    empty_config = tmp_path / "gitconfig"
    empty_config.write_text("", encoding="utf-8")
    # Sin la configuración de git de la máquina, que puede cambiar los fines de línea
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env |= {
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "FAKE_LOG": (tmp_path / "llamadas.log").as_posix(),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(empty_config),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": "Prueba",
        "GIT_AUTHOR_EMAIL": "prueba@traza.test",
        "GIT_COMMITTER_NAME": "Prueba",
        "GIT_COMMITTER_EMAIL": "prueba@traza.test",
    }
    path = tmp_path / "traza"
    path.mkdir()
    origin = tmp_path / "github.git"
    repo = Repo(path=path, origin=origin, env=env, log=tmp_path / "llamadas.log")
    subprocess.run([GIT, "init", "-q", "--bare", str(origin)], env=env, check=True)
    repo.git("init", "-q", "-b", "main")
    repo.git("remote", "add", "origin", origin.as_posix())
    repo.write(".gitattributes", "* text eol=lf\n")
    repo.write(".gitignore", ".env\nbackups/\n")
    repo.write("migrations/versions/0001_inicio.py", "# primera migración\n")
    repo.write("scripts/servidor/desplegar.sh", DEPLOY)
    repo.write("app.txt", "versión 1\n")
    repo.commit("Versión 1")
    repo.git("tag", "v1.0")
    # La 1.0 no trae volver_a.sh, como eeb8265: el script se borra mientras corre
    repo.write("app.txt", "versión 2\n")
    repo.write("scripts/servidor/volver_a.sh", SCRIPT.read_text(encoding="utf-8"))
    repo.commit("Versión 2")
    repo.git("push", "-q", "origin", "main", "--tags")
    repo.write(".env", "DOMAIN=traza.example\n")
    return repo


def test_d108_vuelve_a_la_version_y_la_despliega_sin_pull(repo: Repo) -> None:
    v1 = repo.git("rev-parse", "--short", "v1.0")

    result = repo.volver_a("v1.0")

    assert result.returncode == 0, result.stderr
    assert repo.git("rev-parse", "--short", "HEAD") == v1
    assert not (repo.path / "scripts/servidor/volver_a.sh").exists()
    copy, deploy = repo.calls()
    # Primero la copia de la base y después el despliegue de la 1.0, sin traer cambios
    assert copy.startswith("docker compose -f docker-compose.yml -f docker-compose.prod.yml exec")
    assert "pg_dump" in copy
    assert deploy == f"desplegar --sin-pull {v1}"
    [backup] = (repo.path / "backups").glob("antes-de-volver-*.dump")
    assert backup.read_text(encoding="utf-8") == "copia de mentira\n"
    assert "Volvió a v1.0 en" in result.stdout
    assert BACK_TO_MAIN in result.stdout


def test_d108_trae_de_github_la_etiqueta_que_no_estaba(repo: Repo) -> None:
    v1 = repo.git("rev-parse", "v1.0")
    # La etiqueta se creó en GitHub después del último pull del servidor
    subprocess.run(
        [GIT, "--git-dir", str(repo.origin), "tag", "v1.1", v1], env=repo.env, check=True
    )

    result = repo.volver_a("v1.1")

    assert result.returncode == 0, result.stderr
    assert repo.git("rev-parse", "HEAD") == v1


def test_d108_sin_github_usa_las_versiones_del_servidor(repo: Repo) -> None:
    repo.git("remote", "set-url", "origin", (repo.origin.parent / "no-existe.git").as_posix())

    result = repo.volver_a("v1.0")

    assert result.returncode == 0, result.stderr
    assert "GitHub no respondió" in result.stdout
    assert repo.git("rev-parse", "HEAD") == repo.git("rev-parse", "v1.0")


def changed_file(repo: Repo) -> None:
    repo.write("app.txt", "cambio hecho a mano en el servidor\n")


def new_migration(repo: Repo) -> None:
    repo.write("migrations/versions/0002_fotos.py", "# segunda migración\n")
    repo.commit("Agrega una migración")


def version_before_d107(repo: Repo) -> None:
    repo.write("scripts/servidor/desplegar.sh", DEPLOY_BEFORE_D107)
    repo.commit("Despliegue de antes de D-107")
    repo.git("tag", "v0.9")
    repo.write("scripts/servidor/desplegar.sh", DEPLOY)
    repo.commit("Despliegue con D-107")


def tag_current(repo: Repo) -> None:
    repo.git("tag", "v2.0")


def env_without_domain(repo: Repo) -> None:
    repo.write(".env", "SECRET_KEY=x\n")


def nothing(repo: Repo) -> None:
    pass


@pytest.mark.parametrize(
    ("prepare", "args", "message"),
    [
        (nothing, (), "falta la versión"),
        (env_without_domain, ("v1.0",), "no tiene DOMAIN"),
        (nothing, ("v9.9",), "no existe la versión v9.9"),
        (tag_current, ("v2.0",), "ya está en v2.0"),
        (changed_file, ("v1.0",), "archivos del repo cambiados"),
        (version_before_d107, ("v0.9",), "anterior a D-107"),
        (new_migration, ("v1.0",), "otras migraciones"),
    ],
    ids=["sin-version", "sin-dominio", "no-existe", "misma", "cambios", "sin-d107", "migraciones"],
)
def test_d108_si_algo_no_cuadra_no_toca_nada(
    repo: Repo, prepare: Callable[[Repo], None], args: tuple[str, ...], message: str
) -> None:
    prepare(repo)
    head = repo.git("rev-parse", "HEAD")

    result = repo.volver_a(*args)

    assert result.returncode == 1
    assert message in result.stderr
    assert repo.git("symbolic-ref", "--short", "HEAD") == "main"
    assert repo.git("rev-parse", "HEAD") == head
    assert repo.calls() == []
    assert not (repo.path / "backups").exists()


def test_d108_sin_copia_de_la_base_no_cambia_el_codigo(repo: Repo) -> None:
    repo.env["FAKE_DOCKER_EXIT"] = "1"
    head = repo.git("rev-parse", "HEAD")

    result = repo.volver_a("v1.0")

    assert result.returncode == 1
    assert "no se pudo copiar la base" in result.stderr
    assert repo.git("rev-parse", "HEAD") == head
    assert list((repo.path / "backups").glob("*.dump")) == []
    assert not any(call.startswith("desplegar") for call in repo.calls())


def test_d108_si_el_despliegue_falla_dice_como_regresar(repo: Repo) -> None:
    repo.env["FAKE_DEPLOY_EXIT"] = "1"

    result = repo.volver_a("v1.0")

    assert result.returncode == 1
    assert "el despliegue de v1.0 falló" in result.stderr
    assert BACK_TO_MAIN in result.stderr
