"""C-10 y RNF-02: a Sentry llega el tipo del error, nunca datos de las personas."""

import json
from collections.abc import Iterator

import pytest
import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sentry_sdk.transport import Transport

from backend.core import monitoring
from backend.core.config import Settings

PERSONAL = (
    "elena.quispe@unmsm.edu.pe",
    "987654321",
    "cookie-secreta",
    "consulta-secreta",
    "cuerpo-secreto",
)


class Captured(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict] = []

    def capture_envelope(self, envelope) -> None:
        event = envelope.get_event()
        if event is not None:
            self.events.append(event)


def settings(dsn: str) -> Settings:
    return Settings(
        secret_key="clave-de-prueba-larga",
        database_url="postgresql+psycopg://x",
        sentry_dsn=SecretStr(dsn),
    )


@pytest.fixture
def sentry() -> Iterator[Captured]:
    transport = Captured()
    assert monitoring.configure_monitoring(
        settings("https://clave@sentry.invalid/1"), "web", transport=transport
    )
    yield transport
    sentry_sdk.get_global_scope().set_client(None)


def test_sin_dsn_no_se_inicia() -> None:
    assert monitoring.configure_monitoring(settings(""), "web") is False
    assert not sentry_sdk.get_client().is_active()


def test_un_dsn_mal_escrito_no_impide_arrancar() -> None:
    assert monitoring.configure_monitoring(settings("esto no es un dsn"), "web") is False


def test_el_error_del_worker_sale_sin_su_texto_ni_variables(sentry: Captured) -> None:
    sentry_sdk.add_breadcrumb(message="Aviso para elena.quispe@unmsm.edu.pe")
    try:
        phone = "987654321"
        raise ValueError(f"elena.quispe@unmsm.edu.pe escribió {phone}")
    except ValueError as exc:
        monitoring.report_error(exc)

    assert len(sentry.events) == 1
    event = sentry.events[0]
    assert event["exception"]["values"][0]["type"] == "ValueError"
    assert event["server_name"] == "web"
    frames = event["exception"]["values"][0]["stacktrace"]["frames"]
    assert all("vars" not in frame for frame in frames)
    # El código fuente alrededor del error sí viaja: de ahí se quitan los literales de esta prueba
    for frame in frames:
        for key in ("pre_context", "context_line", "post_context"):
            frame.pop(key, None)
    sent = json.dumps(event, default=str)
    for personal in PERSONAL:
        assert personal not in sent


def test_el_error_de_la_web_sale_sin_lo_que_envio_el_usuario(sentry: Captured) -> None:
    app = FastAPI()

    @app.post("/falla")
    async def fail(request: Request) -> None:
        raise RuntimeError((await request.body()).decode())

    client = TestClient(app, raise_server_exceptions=False, cookies={"sesion": "cookie-secreta"})
    response = client.post("/falla?q=consulta-secreta", content="cuerpo-secreto")

    assert response.status_code == 500
    assert len(sentry.events) == 1
    event = sentry.events[0]
    assert event["request"] == {"method": "POST", "url": "http://testserver/falla"}
    for frame in event["exception"]["values"][0]["stacktrace"]["frames"]:
        for key in ("pre_context", "context_line", "post_context"):
            frame.pop(key, None)
    sent = json.dumps(event, default=str)
    for personal in PERSONAL:
        assert personal not in sent


SECRETS = {
    "GEMINI_API_KEY": "AIzaClaveGeminiDePrueba123",
    "SECRET_KEY": "clave-de-sesion-de-prueba-larga",
    "TELEGRAM_BOT_TOKEN": "123456:TokenDeTelegramDePrueba",
    "DATABASE_URL": "postgresql+psycopg://traza:ContraseñaDeBase@localhost/traza",
}
TICKET_TEXT = "Mi jefa Rosa Mamani me pidió la clave del sistema contable"


def sent_without_source(event: dict) -> str:
    """El evento tal como sale, sin el código fuente (trae los literales de la prueba)."""
    for exception in (event.get("exception") or {}).get("values") or []:
        for frame in (exception.get("stacktrace") or {}).get("frames") or []:
            for key in ("pre_context", "context_line", "post_context"):
                frame.pop(key, None)
    return json.dumps(event, default=str)


def test_c10_no_viajan_claves_del_entorno_ni_en_variables_ni_en_mensajes(
    sentry: Captured, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)
    try:
        key = SECRETS["GEMINI_API_KEY"]
        url = f"https://api.telegram.org/bot{SECRETS['TELEGRAM_BOT_TOKEN']}/getUpdates"
        raise ConnectionError(f"{url} rechazó {key} con {SECRETS['DATABASE_URL']}")
    except ConnectionError as exc:
        monitoring.report_error(exc)

    sent = sent_without_source(sentry.events[0])
    for value in SECRETS.values():
        assert value not in sent


def test_c10_una_excepcion_encadenada_tampoco_lleva_el_texto_del_ticket(sentry: Captured) -> None:
    try:
        try:
            raise ValueError(TICKET_TEXT)
        except ValueError as inner:
            raise RuntimeError(f"Falló la clasificación de: {TICKET_TEXT}") from inner
    except RuntimeError as exc:
        monitoring.report_error(exc)

    event = sentry.events[0]
    values = event["exception"]["values"]
    assert {value["type"] for value in values} == {"ValueError", "RuntimeError"}
    assert all("value" not in value for value in values)
    sent = sent_without_source(event)
    assert "Rosa Mamani" not in sent and "sistema contable" not in sent


def test_c10_un_log_de_error_no_envia_su_mensaje_ni_sus_argumentos(sentry: Captured) -> None:
    import logging

    logging.getLogger("traza.prueba").error("No se pudo avisar: %s", TICKET_TEXT)
    sentry_sdk.flush()

    for event in sentry.events:
        sent = json.dumps(event, default=str)
        assert "Rosa Mamani" not in sent and "No se pudo avisar" not in sent


def test_c10_sentry_no_lleva_usuario_extra_ni_rastro(sentry: Captured) -> None:
    sentry_sdk.set_user({"email": "elena.quispe@unmsm.edu.pe", "id": "7"})
    sentry_sdk.set_extra("ticket", TICKET_TEXT)
    sentry_sdk.add_breadcrumb(message=TICKET_TEXT)
    try:
        raise KeyError("x")
    except KeyError as exc:
        monitoring.report_error(exc)

    event = sentry.events[0]
    assert not {"user", "extra", "breadcrumbs"} & event.keys()
    sent = sent_without_source(event)
    assert "elena.quispe" not in sent and "Rosa Mamani" not in sent
