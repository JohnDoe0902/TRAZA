"""Docker completo (B-9) y servidor con HTTPS (B-10).

La imagen no lleva claves y el compose levanta todo en orden. En el servidor solo Caddy
queda expuesto a internet. Las pruebas del compose usan `docker compose config` y se saltan
si Docker no está instalado. Se pide sin leer el .env para que ninguna clave aparezca.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP_SERVICES = ("migrate", "web", "worker", "bot")


def dockerfile_lines() -> list[str]:
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def dockerignore() -> set[str]:
    text = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    return {line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}


def compose_config(*files: str) -> dict[str, Any]:
    if shutil.which("docker") is None:
        pytest.skip("Docker no está instalado")
    options = [arg for name in files for arg in ("-f", name)]
    result = subprocess.run(
        ["docker", "compose", *options, "--profile", "telegram", "config", "--format", "json"]
        + ["--no-env-resolution"],
        cwd=ROOT,
        env={**os.environ, "DOMAIN": "traza-prueba.duckdns.org"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip("docker compose no está disponible")
    return json.loads(result.stdout)["services"]


@pytest.fixture(scope="module")
def compose() -> dict[str, Any]:
    return compose_config("docker-compose.yml")


@pytest.fixture(scope="module")
def prod() -> dict[str, Any]:
    return compose_config("docker-compose.yml", "docker-compose.prod.yml")


# --- Imagen -----------------------------------------------------------------------------------


@pytest.mark.parametrize("secret", [".env", ".env.*", ".git", ".venv", "tests"])
def test_la_imagen_no_lleva_claves_ni_pruebas(secret: str) -> None:
    assert secret in dockerignore()


def test_la_imagen_usa_python_313_y_un_usuario_sin_privilegios() -> None:
    lines = dockerfile_lines()
    assert lines[0].startswith("FROM python:3.13")
    users = [line.split()[1] for line in lines if line.startswith("USER ")]
    assert users and users[-1] not in ("root", "0")


def test_la_imagen_no_copia_todo_el_proyecto() -> None:
    # COPY . . metería lo que el .dockerignore olvide. Se copia carpeta por carpeta
    copies = [line for line in dockerfile_lines() if line.startswith("COPY ")]
    assert all(not line.startswith("COPY . ") for line in copies)
    assert all(".env" not in line for line in copies)


# --- Compose ----------------------------------------------------------------------------------


def test_compose_tiene_todos_los_servicios(compose: dict[str, Any]) -> None:
    assert set(compose) == {"db", *APP_SERVICES}


@pytest.mark.parametrize("service", APP_SERVICES)
def test_la_app_usa_la_base_del_servicio_db(compose: dict[str, Any], service: str) -> None:
    assert "@db:5432/" in compose[service]["environment"]["DATABASE_URL"]


@pytest.mark.parametrize("service", ("web", "worker", "bot"))
def test_arrancan_despues_de_las_migraciones(compose: dict[str, Any], service: str) -> None:
    depends = compose[service]["depends_on"]
    assert depends["migrate"]["condition"] == "service_completed_successfully"
    assert depends["db"]["condition"] == "service_healthy"
    assert compose[service]["restart"] == "unless-stopped"


def test_migrate_aplica_migraciones_y_seed_una_vez(compose: dict[str, Any]) -> None:
    command = " ".join(compose["migrate"]["command"])
    assert "alembic upgrade head" in command
    assert "backend.scripts.seed" in command
    assert compose["migrate"]["restart"] == "no"


def test_la_web_revisa_su_salud(compose: dict[str, Any]) -> None:
    assert "/health" in " ".join(compose["web"]["healthcheck"]["test"])


def test_el_bot_solo_con_el_perfil_telegram(compose: dict[str, Any]) -> None:
    assert compose["bot"]["profiles"] == ["telegram"]
    assert "profiles" not in compose["worker"]


@pytest.mark.parametrize("service", APP_SERVICES)
def test_las_claves_llegan_solo_desde_el_env(compose: dict[str, Any], service: str) -> None:
    assert not any("TOKEN" in name or "KEY" in name for name in compose[service]["environment"])
    assert [Path(f["path"]).name for f in compose[service]["env_file"]] == [".env"]


# --- Servidor con HTTPS (B-10) ----------------------------------------------------------------


def published(service: dict[str, Any]) -> set[int]:
    return {int(port["published"]) for port in service.get("ports", [])}


def test_en_el_servidor_solo_caddy_sale_a_internet(prod: dict[str, Any]) -> None:
    exposed = {name for name, service in prod.items() if published(service)}
    assert exposed == {"caddy"}
    assert published(prod["caddy"]) == {80, 443}


@pytest.mark.parametrize("service", APP_SERVICES)
def test_en_el_servidor_la_app_corre_en_produccion(prod: dict[str, Any], service: str) -> None:
    # En producción la cookie de sesión solo viaja por https y el simulador se apaga
    assert prod[service]["environment"]["APP_ENV"] == "production"


def test_la_web_confia_en_los_encabezados_de_caddy(prod: dict[str, Any]) -> None:
    command = prod["web"]["command"]
    assert "--proxy-headers" in command
    assert "--forwarded-allow-ips=*" in command


def test_caddy_toma_el_dominio_del_env_y_reenvia_a_la_web(prod: dict[str, Any]) -> None:
    assert prod["caddy"]["environment"]["DOMAIN"] == "traza-prueba.duckdns.org"
    assert prod["caddy"]["depends_on"]["web"]["condition"] == "service_healthy"
    caddyfile = (ROOT / "docker" / "Caddyfile").read_text(encoding="utf-8")
    assert "{$DOMAIN}" in caddyfile
    assert "reverse_proxy web:8000" in caddyfile
    assert "Strict-Transport-Security" in caddyfile


def test_duckdns_usa_el_token_del_env_sin_escribirlo(prod: dict[str, Any]) -> None:
    command = " ".join(prod["duckdns"]["command"])
    assert "${DUCKDNS_TOKEN}" in command
    assert [Path(f["path"]).name for f in prod["duckdns"]["env_file"]] == [".env"]


@pytest.mark.parametrize("name", ["DOMAIN", "DUCKDNS_SUBDOMAIN", "DUCKDNS_TOKEN"])
def test_env_example_explica_las_variables_del_servidor(name: str) -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert f"{name}=" in lines
