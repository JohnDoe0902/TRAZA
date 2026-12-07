"""Provoca un error en la web, el worker y el bot y comprueba qué llega a Sentry (C-10).

Uso, desde la raíz del repositorio:
    python scripts/sentry/validar.py            # simulado: no sale nada de este equipo
    python scripts/sentry/validar.py --enviar   # envía a un proyecto de pruebas (SENTRY_DSN)

Los errores pasan por el mismo código que en el sistema: el manejador de FastAPI, el `except`
del worker y el del bot. Cada mensaje lleva datos personales y claves inventados en el momento
(«señuelos») que no deben aparecer. No toca la base ni llama a Gemini o Telegram. Con
APP_ENV=production no hace nada; los eventos salen con el entorno «pruebas».
"""

import argparse
import json
import os
import secrets
import sys
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sentry_sdk.transport import Transport

sys.path.insert(0, os.getcwd())
from backend.core import monitoring  # noqa: E402
from backend.core.config import Settings, get_settings  # noqa: E402
from backend.core.logging import configure_logging  # noqa: E402
from backend.workers import process_outbox, telegram_bot  # noqa: E402

SOURCE_KEYS = ("pre_context", "context_line", "post_context")


class ValidacionSentry(RuntimeError):
    """Nombre fácil de buscar en Sentry."""


def decoys() -> dict[str, str]:
    """Se arman al correr: así no están escritos en el código fuente que Sentry adjunta."""
    mark = secrets.token_hex(6)
    return {
        "correo": f"persona.{mark}@unmsm.edu.pe",
        "teléfono": f"9{secrets.randbelow(10**8):08d}",
        "clave": f"AIza{mark}{secrets.token_hex(8)}",
        "token del bot": f"{secrets.randbelow(10**9)}:{mark}",
        "texto del ticket": f"mi jefa {mark} me pidió la clave",
    }


def _message(values: dict[str, str]) -> str:
    return " | ".join(values.values())


def web_error(values: dict[str, str]) -> None:
    app = FastAPI()

    @app.post("/validacion-sentry")
    async def fail(request: Request) -> None:
        raise ValidacionSentry((await request.body()).decode())

    client = TestClient(app, raise_server_exceptions=False, cookies={"sesion": values["clave"]})
    client.post(f"/validacion-sentry?q={values['correo']}", content=_message(values).encode())


def _raise(values: dict[str, str]) -> Callable[..., Any]:
    def fail(*args: object, **kwargs: object) -> None:
        raise ValidacionSentry(_message(values))

    return fail


def _replaced(module: object, name: str, value: object, action: Callable[[], object]) -> None:
    original = getattr(module, name)
    setattr(module, name, value)
    try:
        action()
    finally:
        setattr(module, name, original)


def worker_error(values: dict[str, str]) -> None:
    db = SimpleNamespace(rollback=lambda: None)
    _replaced(
        process_outbox.sla_service,
        "run_checks",
        _raise(values),
        lambda: process_outbox.run_time_checks(db, process_outbox.utcnow()),
    )


def bot_error(values: dict[str, str]) -> None:
    _replaced(
        telegram_bot.telegram_bot_service,
        "handle_update",
        _raise(values),
        lambda: telegram_bot.process_updates(None, [{"update_id": 1}]),
    )


PROCESSES = {"web": web_error, "worker": worker_error, "bot": bot_error}


class Captured(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict] = []

    def capture_envelope(self, envelope: Any) -> None:
        event = envelope.get_event()
        if event is not None:
            self.events.append(event)


def review(event: dict, values: dict[str, str]) -> dict[str, Any]:
    """Lo que sirve para diagnosticar y lo que se filtró (sin contar el código fuente)."""
    exception = event["exception"]["values"][-1]
    frame = exception["stacktrace"]["frames"][-1]
    clean = json.loads(json.dumps(event, default=str))
    for item in clean["exception"]["values"]:
        for each in item["stacktrace"]["frames"]:
            for key in SOURCE_KEYS:
                each.pop(key, None)
    sent = json.dumps(clean, ensure_ascii=False)
    return {
        "proceso": event.get("server_name"),
        "entorno": event.get("environment"),
        "tipo": exception.get("type"),
        "donde": f"{frame.get('filename')}:{frame.get('lineno')}",
        "filtrado": [name for name, value in values.items() if value in sent],
    }


def validate(settings: Settings, send: bool) -> list[dict[str, Any]]:
    results = []
    for process, trigger in PROCESSES.items():
        values = decoys()
        transport = Captured()
        options = {} if send else {"transport": transport}
        if not monitoring.configure_monitoring(settings, process, **options):
            raise SystemExit("Sentry no arrancó: revisa el formato de SENTRY_DSN.")
        try:
            trigger(values)
            sentry_sdk.flush(timeout=10)
            if send:
                results.append(
                    {"proceso": process, "evento": sentry_sdk.last_event_id(), "señuelos": values}
                )
            else:
                results += [review(event, values) for event in transport.events]
        finally:
            sentry_sdk.get_global_scope().set_client(None)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Valida lo que TRAZA envía a Sentry.")
    parser.add_argument("--enviar", action="store_true", help="envía al proyecto de SENTRY_DSN")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    configure_logging()

    settings = get_settings()
    if settings.app_env == "production":
        print("APP_ENV=production: aquí no se provocan errores.")
        return 2
    if args.enviar and not (settings.sentry_dsn and settings.sentry_dsn.get_secret_value()):
        print("Falta SENTRY_DSN (de un proyecto de pruebas) en .env.")
        return 2
    dsn = settings.sentry_dsn if args.enviar else SecretStr("https://clave@sentry.invalid/1")
    # «pruebas» separa estos eventos de los reales dentro de Sentry
    settings = settings.model_copy(update={"app_env": "pruebas", "sentry_dsn": dsn})

    results = validate(settings, args.enviar)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    if args.enviar:
        print(
            "\nEn Sentry (entorno «pruebas») busca los 3 eventos ValidacionSentry y comprueba "
            "que ninguno de los señuelos aparece. Estar enviado no prueba que llegó."
        )
        return 0
    ok = len(results) == len(PROCESSES) and not any(r["filtrado"] for r in results)
    print("\nSIMULADO: " + ("3 errores listos para enviar, sin señuelos." if ok else "FALLÓ."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
