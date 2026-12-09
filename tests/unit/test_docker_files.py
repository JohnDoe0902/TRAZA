"""Docker completo (B-9) más el servidor con HTTPS (B-10) y sus copias con monitoreo (B-11).

La imagen no lleva claves y el compose levanta todo en orden. En el servidor solo Caddy
queda expuesto a internet. Las pruebas del compose usan `docker compose config` y se saltan
si Docker no está instalado. Se pide sin leer el .env para que ninguna clave aparezca. Las
variables salen del .env.example para que el .env de cada uno no cambie el resultado.
"""

import ipaddress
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


def compose_config(*files: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    if shutil.which("docker") is None:
        pytest.skip("Docker no está instalado")
    options = ["--env-file", ".env.example"]
    options += [arg for name in files for arg in ("-f", name)]
    result = subprocess.run(
        ["docker", "compose", *options, "--profile", "telegram", "config", "--format", "json"]
        + ["--no-env-resolution"],
        cwd=ROOT,
        env={**os.environ, "DOMAIN": "traza-prueba.duckdns.org", **(env or {})},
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


def test_los_qr_de_las_aulas_llevan_el_dominio_del_servidor(prod: dict[str, Any]) -> None:
    # Sin esto el QR que se imprime en el servidor lleva http://localhost:8000 (D-100)
    assert prod["web"]["environment"]["PUBLIC_BASE_URL"] == "https://traza-prueba.duckdns.org"


def test_d107_la_web_recibe_la_version_que_exporta_el_despliegue() -> None:
    files = ("docker-compose.yml", "docker-compose.prod.yml")
    services = compose_config(*files, env={"APP_VERSION": "v2.0-3-g6d1116a"})

    assert services["web"]["environment"]["APP_VERSION"] == "v2.0-3-g6d1116a"
    # Solo la web la necesita: es la que responde /health
    for name in ("worker", "bot", "migrate"):
        assert "APP_VERSION" not in services[name]["environment"]


def test_d107_el_despliegue_espera_la_version_nueva_en_health() -> None:
    script = (ROOT / "scripts" / "servidor" / "desplegar.sh").read_text(encoding="utf-8")
    assert 'APP_VERSION="$(git describe --tags --always --dirty)"' in script
    assert "export APP_VERSION" in script
    # Da por bueno el despliegue solo cuando /health trae esa versión
    assert 'if has_version "${body}"; then' in script


def test_duckdns_usa_el_token_del_env_sin_escribirlo(prod: dict[str, Any]) -> None:
    command = " ".join(prod["duckdns"]["command"])
    assert "${DUCKDNS_TOKEN}" in command
    assert [Path(f["path"]).name for f in prod["duckdns"]["env_file"]] == [".env"]


@pytest.mark.parametrize("name", ["DOMAIN", "DUCKDNS_SUBDOMAIN", "DUCKDNS_TOKEN"])
def test_env_example_explica_las_variables_del_servidor(name: str) -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert f"{name}=" in lines


# --- Copias de seguridad y monitoreo (B-11) ---------------------------------------------------


def test_la_copia_diaria_guarda_las_ultimas_siete(prod: dict[str, Any]) -> None:
    backup = prod["backup"]
    assert backup["image"].startswith("postgres:16")
    assert backup["environment"]["PGHOST"] == "db"
    assert backup["environment"]["BACKUP_KEEP"] == "7"
    assert backup["environment"]["BACKUP_EVERY_HOURS"] == "24"
    assert backup["depends_on"]["db"]["condition"] == "service_healthy"
    assert backup["restart"] == "unless-stopped"


def test_la_primera_copia_espera_a_las_migraciones(prod: dict[str, Any]) -> None:
    # En el primer despliegue la copia salió vacía porque se hizo antes de crear las tablas
    depends_on = prod["backup"]["depends_on"]
    assert depends_on["migrate"]["condition"] == "service_completed_successfully"


def test_la_copia_usa_el_script_del_repo(prod: dict[str, Any]) -> None:
    mounts = {Path(v["source"]).name: v["target"] for v in prod["backup"]["volumes"]}
    assert mounts["backup.sh"] == "/usr/local/bin/backup.sh"
    assert prod["backup"]["command"] == ["sh", "/usr/local/bin/backup.sh"]


def test_las_copias_quedan_en_el_servidor_y_no_en_git_ni_en_la_imagen(
    prod: dict[str, Any],
) -> None:
    # Tienen datos reales de los usuarios
    mounts = {Path(v["source"]).name: v["target"] for v in prod["backup"]["volumes"]}
    assert mounts["backups"] == "/backups"
    assert "backups" in dockerignore()
    assert "backups/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_la_copia_lee_las_fotos_del_mismo_volumen_que_la_web(prod: dict[str, Any]) -> None:
    # Las fotos no están en la base así que pg_dump no las ve (D-99). La copia monta el
    # volumen de la web solo para leer y le dice a backup.sh dónde quedó (D-100)
    web = {v["source"]: v for v in prod["web"]["volumes"]}
    backup = {v["source"]: v for v in prod["backup"]["volumes"]}
    assert web["traza-adjuntos"]["target"] == "/app/data/adjuntos"
    assert backup["traza-adjuntos"]["read_only"] is True
    target = backup["traza-adjuntos"]["target"]
    assert prod["backup"]["environment"]["BACKUP_ATTACHMENTS_DIR"] == target


def test_el_aviso_de_la_copia_a_kuma_es_opcional(prod: dict[str, Any]) -> None:
    assert prod["backup"]["environment"]["BACKUP_PUSH_URL"] == ""


def test_uptime_kuma_queda_adentro_y_su_panel_sale_por_caddy(prod: dict[str, Any]) -> None:
    kuma = prod["uptime-kuma"]
    assert not published(kuma)
    assert kuma["environment"]["UPTIME_KUMA_DB_TYPE"] == "sqlite"
    assert [v["target"] for v in kuma["volumes"]] == ["/app/data"]
    caddyfile = (ROOT / "docker" / "Caddyfile").read_text(encoding="utf-8")
    assert "estado.{$DOMAIN}" in caddyfile
    assert "reverse_proxy uptime-kuma:3001" in caddyfile
    assert caddyfile.count("import seguridad") == 2


def test_kuma_llega_al_dominio_sin_salir_a_internet(prod: dict[str, Any]) -> None:
    # Dentro de Docker el dominio apunta a Caddy. Así se revisa el https real sin depender
    # de que la nube deje a la máquina hablarse a sí misma por su IP pública
    assert prod["caddy"]["networks"]["default"]["aliases"] == ["traza-prueba.duckdns.org"]


# --- Simulacro de fallos (D-76) ---------------------------------------------------------------

BLACKHOLE = "192.0.2.1"
TELEGRAM_CUT = "docker/fallos/sin-telegram.yml"
GEMINI_CUT = "docker/fallos/sin-gemini.yml"


def hosts(service: dict[str, Any]) -> dict[str, str]:
    """Los extra_hosts como {host: ip}. Según la versión compose los da como lista o como mapa."""
    raw = service.get("extra_hosts") or []
    if isinstance(raw, dict):
        return {host: ip if isinstance(ip, str) else ip[0] for host, ip in raw.items()}
    return dict(entry.replace("=", ":", 1).split(":", 1) for entry in raw)


def cuts(services: dict[str, Any]) -> dict[str, dict[str, str]]:
    return {name: hosts(service) for name, service in services.items() if hosts(service)}


def without_hosts(service: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in service.items() if key != "extra_hosts"}


@pytest.fixture(scope="module")
def sin_telegram() -> dict[str, Any]:
    return compose_config("docker-compose.yml", "docker-compose.prod.yml", TELEGRAM_CUT)


@pytest.fixture(scope="module")
def sin_gemini() -> dict[str, Any]:
    return compose_config("docker-compose.yml", "docker-compose.prod.yml", GEMINI_CUT)


def test_sin_simulacro_ningun_servicio_cambia_direcciones(prod: dict[str, Any]) -> None:
    assert cuts(prod) == {}


def test_el_corte_de_telegram_solo_toca_al_worker_y_al_bot(
    prod: dict[str, Any], sin_telegram: dict[str, Any]
) -> None:
    telegram = {"api.telegram.org": BLACKHOLE}
    assert cuts(sin_telegram) == {"worker": telegram, "bot": telegram}
    # Fuera de eso quedan iguales. Mismo comando, mismas variables y mismo .env
    for name in ("worker", "bot"):
        assert without_hosts(sin_telegram[name]) == without_hosts(prod[name])


def test_el_corte_de_gemini_solo_toca_al_worker(
    prod: dict[str, Any], sin_gemini: dict[str, Any]
) -> None:
    assert cuts(sin_gemini) == {"worker": {"generativelanguage.googleapis.com": BLACKHOLE}}
    assert without_hosts(sin_gemini["worker"]) == without_hosts(prod["worker"])


def test_el_script_usa_los_mismos_cortes() -> None:
    # El script sabe qué fallo está activo buscando esta IP en los contenedores
    script = (ROOT / "scripts" / "servidor" / "simular_fallo.sh").read_text(encoding="utf-8")
    assert f'BLACKHOLE="{BLACKHOLE}"' in script
    assert TELEGRAM_CUT in script
    assert GEMINI_CUT in script
    # 192.0.2.0/24 está reservada para documentación (RFC 5737) y ningún servidor la usa
    assert ipaddress.ip_address(BLACKHOLE) in ipaddress.ip_network("192.0.2.0/24")
