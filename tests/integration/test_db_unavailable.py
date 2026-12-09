"""Base de datos que no responde: TRAZA falla rápido y lo dice, en vez de quedarse colgada.

Se simula con un puerto que acepta la conexión y nunca contesta, como hace el proxy de
Docker Desktop cuando el contenedor de la base está apagado. Sin tiempo máximo, la conexión
esperaría para siempre.
"""

import socket
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.core.config import Settings, get_settings
from backend.core.db import build_engine, get_db

TIMEOUT_SECONDS = 2
# Margen holgado: libpq puede intentar dos veces (con y sin SSL) antes de rendirse
MAX_WAIT_SECONDS = 3 * TIMEOUT_SECONDS


@pytest.fixture
def silent_port() -> Iterator[int]:
    """Un puerto que acepta la conexión TCP y nunca responde."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield server.getsockname()[1]


def settings_for(port: int, **values: Any) -> Settings:
    url = f"postgresql+psycopg://traza:traza@127.0.0.1:{port}/traza"
    base = get_settings().model_dump()
    return Settings(**{**base, "database_url": url, **values})


@pytest.fixture
def silent_engine(silent_port: int) -> Iterator[Engine]:
    engine = build_engine(settings_for(silent_port, db_connect_timeout_seconds=TIMEOUT_SECONDS))
    yield engine
    engine.dispose()


@pytest.fixture
def unreachable_client(app: FastAPI, silent_engine: Engine) -> Iterator[TestClient]:
    def broken_db() -> Iterator[Session]:
        with Session(silent_engine) as session:
            yield session

    app.dependency_overrides[get_db] = broken_db
    with TestClient(app) as client:
        yield client


def elapsed(action: Callable[[], object]) -> tuple[float, object]:
    start = time.monotonic()
    result = action()
    return time.monotonic() - start, result


def test_conexion_a_base_que_no_responde_se_corta(silent_engine: Engine) -> None:
    def connect() -> None:
        with pytest.raises(OperationalError), silent_engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    seconds, _ = elapsed(connect)

    assert seconds < MAX_WAIT_SECONDS


def test_tiempo_por_defecto_y_minimo() -> None:
    assert Settings.model_fields["db_connect_timeout_seconds"].default == 5
    with pytest.raises(ValueError, match="db_connect_timeout_seconds"):
        settings_for(5432, db_connect_timeout_seconds=1)


def test_pagina_web_avisa_que_la_base_no_responde(
    unreachable_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    reported: list[Exception] = []
    monkeypatch.setattr("backend.core.monitoring.report_error", reported.append)

    seconds, response = elapsed(
        lambda: unreachable_client.post("/login", data={"email": "a@b.pe", "password": "x"})
    )

    assert seconds < MAX_WAIT_SECONDS
    assert response.status_code == 503
    assert "La base de datos no responde" in response.text
    # Sin detalles técnicos de la conexión en la página; el error va a Sentry
    assert "127.0.0.1" not in response.text
    assert len(reported) == 1
    assert isinstance(reported[0], OperationalError)


def test_api_responde_503_en_json(unreachable_client: TestClient) -> None:
    response = unreachable_client.post("/api/auth/login", json={"email": "a@b.pe", "password": "x"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "La base de datos no responde. Inténtalo de nuevo en unos minutos."
    }


def test_health_avisa_rapido_que_la_base_cayo(unreachable_client: TestClient) -> None:
    # Uptime Kuma espera una respuesta; antes /health también se quedaba colgado
    seconds, response = elapsed(lambda: unreachable_client.get("/health"))

    assert seconds < MAX_WAIT_SECONDS
    assert response.status_code == 503
    assert response.json()["database"] == "error"
