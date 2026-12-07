"""Recorre en este equipo el flujo completo de observabilidad de la IA y guarda la evidencia.

Uso, desde la raíz del repositorio y con PostgreSQL local encendido:
    python scripts/observabilidad/verificar_flujo.py --salida docs/evidencias/flujo_observabilidad

Crea la base desechable `traza_observabilidad`, levanta la web en el puerto 8002 y corre el
worker real. Registra dos tickets sintéticos por la API: el primero se clasifica con Gemini
(**un pedido real**, gasta cuota) y el segundo con un tiempo de espera de 1 ms para provocar el
respaldo por reglas. Comprueba tiempo y tokens, correlation_id, el panel, la API y el CSV.
Nunca apunta a otro equipo; en el servidor se sigue docs/evidencias/prueba_observabilidad.md.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
import psycopg
from sqlalchemy.engine import URL, make_url

sys.path.insert(0, os.getcwd())
from backend.core.config import get_settings  # noqa: E402

DATABASE = "traza_observabilidad"
PORT = "8002"
BASE = f"http://127.0.0.1:{PORT}"
TICKET = {
    "title": "Proyector del aula sin imagen",
    "description": "El proyector del aula de prueba no muestra imagen y hay clase en una hora.",
    "location": "Aula de prueba",
}


def environment(url: URL, **extra: str) -> dict[str, str]:
    return (
        os.environ
        | {
            "DATABASE_URL": url.set(database=DATABASE).render_as_string(hide_password=False),
            "APP_ENV": "development",
            "MESSAGE_COMPOSER": "templates",
            "NOTIFICATION_PROVIDER": "simulated",
            "SENTRY_DSN": "",
            "PYTHONIOENCODING": "utf-8",
        }
        | extra
    )


def run(env: dict[str, str], *args: str) -> str:
    done = subprocess.run(
        [sys.executable, "-m", *args], env=env, capture_output=True, text=True, encoding="utf-8"
    )
    if done.returncode:
        sys.exit(f"Falló {' '.join(args)}:\n{done.stderr[-2000:]}")
    return done.stdout + done.stderr


def worker(env: dict[str, str]) -> list[dict]:
    """Dos ciclos: clasificar encola la asignación y esta, el aviso."""
    output = "".join(run(env, "backend.workers.process_outbox", "--once") for _ in range(3))
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


def login(email: str, password: str) -> httpx2.Client:
    client = httpx2.Client(base_url=BASE, timeout=20)
    client.post("/api/auth/login", json={"email": email, "password": password}).raise_for_status()
    return client


def events(url: URL, code: str) -> list[dict]:
    query = """SELECT e.event_type, e.correlation_id::text, e.safe_details_json
               FROM ticket_events e JOIN tickets t ON t.id = e.ticket_id
               WHERE t.public_code = %s ORDER BY e.id"""
    with psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        dbname=DATABASE,
    ) as db:
        return [
            {"evento": kind, "correlation_id": correlation, "detalle": details}
            for kind, correlation, details in db.execute(query, (code,))
        ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salida", type=Path, required=True)
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")

    settings = get_settings()
    url = make_url(settings.database_url)
    if url.host not in ("localhost", "127.0.0.1"):
        return print("Solo corre contra PostgreSQL de este equipo.") or 2
    if not (settings.gemini_api_key and settings.gemini_api_key.get_secret_value()):
        return print("Falta GEMINI_API_KEY en .env.") or 2
    password = settings.seed_password.get_secret_value()
    server = psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        dbname=url.database,
        autocommit=True,
    )
    server.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    server.execute(f"CREATE DATABASE {DATABASE}")
    rules = environment(url, CLASSIFIER_PROVIDER="rules")
    gemini = environment(url, CLASSIFIER_PROVIDER="gemini")
    slow = environment(url, CLASSIFIER_PROVIDER="gemini", GEMINI_TIMEOUT_SECONDS="0.001")
    web = None
    try:
        run(rules, "alembic", "upgrade", "head")
        run(rules, "backend.scripts.seed")
        worker(rules)  # deja resueltos los tickets del seed sin gastar cuota
        web = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--port", PORT],
            env=gemini,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(60):
            try:
                httpx2.get(f"{BASE}/health", timeout=2)
                break
            except httpx2.HTTPError:
                time.sleep(1)

        requester = login("solicitante1@traza.test", password)
        admin = login("admin@traza.test", password)
        tickets = {}
        for name, env in (("gemini", gemini), ("respaldo", slow)):
            response = requester.post("/api/tickets", json=TICKET)
            response.raise_for_status()
            code = response.json()["public_code"]
            log = [x for x in worker(env) if x.get("ticket_code") == code]
            tickets[name] = {"codigo": code, "eventos": events(url, code), "log": log}

        metrics = admin.get("/api/dashboard/metrics").raise_for_status().json()
        panel = admin.get("/monitoreo/panel").raise_for_status().text
        csv_text = admin.get("/monitoreo/exportar.csv").raise_for_status().text
    finally:
        if web is not None:
            web.terminate()
            web.wait(timeout=30)
        server.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        server.close()

    ai = metrics["ai"]
    classified = {
        name: next(e for e in t["eventos"] if e["evento"] == "TICKET_CLASSIFIED")
        for name, t in tickets.items()
    }
    call = classified["gemini"]["detalle"].get("ai") or {}
    fallback = [
        e for e in tickets["respaldo"]["eventos"] if e["evento"] == "CLASSIFICATION_FALLBACK"
    ]
    checks = {
        "Gemini clasificó el primer ticket": call.get("ok") is True,
        "Quedaron latencia y tokens": bool(call.get("latency_ms") and call.get("total_tokens")),
        "El segundo cayó a reglas por tiempo": bool(fallback)
        and fallback[0]["detalle"]["reason"] == "timeout",
        "Un mismo correlation_id en eventos y log": all(
            classified[n]["correlation_id"] in {x.get("correlation_id") for x in t["log"]}
            for n, t in tickets.items()
        ),
        "El panel muestra la sección de Gemini": "Gemini" in panel,
        "La API cuenta 1 respuesta y 1 respaldo": (ai["classifications"], ai["fallbacks"])
        == (1, 1),
        "El CSV trae los tokens": str(ai["total_tokens"]) in csv_text,
    }

    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "tickets.json").write_text(
        json.dumps(tickets, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.salida / "metricas_ia.json").write_text(
        json.dumps(ai, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.salida / "panel.csv").write_text(csv_text, encoding="utf-8", newline="")
    now = datetime.now(ZoneInfo("America/Lima")).strftime("%d/%m/%Y %H:%M")
    lines = [
        "# Flujo de observabilidad de la IA (ejecución local)",
        "",
        f"Generado por `scripts/observabilidad/verificar_flujo.py` el {now} (hora de Lima), en "
        "una base desechable de este equipo. **No son métricas del servidor** ni de la "
        "evaluación de 200 casos: son 2 tickets sintéticos.",
        "",
        "| Comprobación | Resultado |",
        "|---|---|",
        *[f"| {name} | {'Sí' if ok else '**No**'} |" for name, ok in checks.items()],
        "",
        "| Ticket | Caso | Proveedor usado | correlation_id |",
        "|---|---|---|---|",
        *[
            f"| {t['codigo']} | {name} | {classified[name]['detalle']['provider']} | "
            f"`{classified[name]['correlation_id']}` |"
            for name, t in tickets.items()
        ],
        "",
        f"Llamada a Gemini: {call.get('latency_ms')} ms, {call.get('input_tokens')} tokens de "
        f"entrada, {call.get('output_tokens')} de salida, modelo `{call.get('model')}`.",
        "",
        "Detalle en `tickets.json` (eventos y líneas del worker), `metricas_ia.json` y "
        "`panel.csv`.",
    ]
    (args.salida / "resumen.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
