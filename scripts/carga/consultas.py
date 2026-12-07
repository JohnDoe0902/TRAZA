"""Cuántas consultas hace cada pantalla y cuánto tardan, sin concurrencia.

Uso: python scripts/carga/consultas.py   (con DATABASE_URL apuntando a la base de carga)

Imprime CSV: pantalla, consultas, ms en la base, ms de la respuesta completa y KB.
"""

import os
import statistics
import sys
import time

from fastapi.testclient import TestClient
from poblar import ensure_load_database
from sqlalchemy import event

from backend.core.config import get_settings
from backend.core.db import engine
from backend.main import app

REPEAT = 5
SCREENS = (
    ("admin", "/tickets"),
    ("admin", "/admin"),
    ("admin", "/monitoreo"),
    ("admin", "/api/tickets"),
    ("admin", "/api/dashboard/metrics"),
    ("admin", "/monitoreo/panel"),
    ("admin", "/monitoreo/panel?prioridad=ALTA"),
    ("admin", "/monitoreo/exportar.csv"),
    ("tecnico1", "/tickets"),
    ("carga1", "/tickets"),
)


def main() -> None:
    ensure_load_database(get_settings().database_url)
    password = get_settings().seed_password.get_secret_value()
    statements: list[float] = []

    @event.listens_for(engine, "before_cursor_execute")
    def started(conn, *_) -> None:
        conn.info["started"] = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def finished(conn, *_) -> None:
        statements.append((time.perf_counter() - conn.info["started"]) * 1000)

    clients: dict[str, TestClient] = {}
    print("usuario,pantalla,consultas,ms_base,ms_respuesta,kb")
    for account, path in SCREENS:
        if account not in clients:
            clients[account] = TestClient(app)
            credentials = {"email": f"{account}@traza.test", "password": password}
            clients[account].post("/api/auth/login", json=credentials).raise_for_status()
        runs = []
        for _ in range(REPEAT):
            statements.clear()
            began = time.perf_counter()
            response = clients[account].get(path)
            elapsed = (time.perf_counter() - began) * 1000
            response.raise_for_status()
            runs.append((len(statements), sum(statements), elapsed, len(response.content) / 1024))
        count, in_database, total, size = (
            statistics.median(column) for column in zip(*runs, strict=True)
        )
        print(f"{account},{path},{count:.0f},{in_database:.1f},{total:.1f},{size:.0f}")


if __name__ == "__main__":
    sys.path.insert(0, os.getcwd())
    main()
