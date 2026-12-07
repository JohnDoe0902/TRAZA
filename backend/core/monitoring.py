"""Errores de la web, el worker y el bot a Sentry, sin datos personales (C-10, RNF-02).

Sin SENTRY_DSN no se envía nada. Con él, de cada error sale el tipo y dónde ocurrió: nunca su
texto, las variables, lo que envió el usuario ni las direcciones externas (que pueden llevar el
token del bot).
"""

import logging
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from backend.core.config import Settings

logger = logging.getLogger("traza.monitoring")

NO_PERSONAL_DATA: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "gen_ai": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def scrub(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any]:
    """Última barrera antes de enviar, por si una integración agrega algo más."""
    for exception in (event.get("exception") or {}).get("values") or []:
        # El texto de una excepción puede repetir lo que escribió el usuario
        exception.pop("value", None)
        for frame in (exception.get("stacktrace") or {}).get("frames") or []:
            frame.pop("vars", None)
    request = event.get("request")
    if request:
        event["request"] = {
            "method": request.get("method"),
            "url": str(request.get("url") or "").split("?")[0],
        }
    for key in ("user", "extra", "breadcrumbs", "logentry", "message"):
        event.pop(key, None)
    return event


def configure_monitoring(settings: Settings, process: str, **options: Any) -> bool:
    """Enciende Sentry si hay DSN. Un DSN mal escrito no impide arrancar."""
    dsn = settings.sentry_dsn.get_secret_value() if settings.sentry_dsn else ""
    if not dsn:
        return False
    try:
        sentry_sdk.init(
            dsn=dsn,
            environment=settings.app_env,
            # En vez del nombre de la máquina
            server_name=process,
            auto_enabling_integrations=False,
            integrations=[StarletteIntegration(), FastApiIntegration()],
            data_collection=NO_PERSONAL_DATA,
            max_request_body_size="never",
            before_send=scrub,
            before_breadcrumb=lambda crumb, hint: None,
            **options,
        )
    except Exception as exc:
        logger.error("No se pudo iniciar Sentry (%s); sigue sin él", type(exc).__name__)
        return False
    return True


def report_error(exc: Exception) -> None:
    """Para los errores que el worker y el bot atrapan para poder seguir."""
    sentry_sdk.capture_exception(exc)
