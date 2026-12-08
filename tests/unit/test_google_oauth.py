"""A-9: cliente de Google (OpenID Connect) y su configuración, sin llamar a Google."""

import base64
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from pydantic import ValidationError

from backend.core.config import Settings, get_settings
from backend.integrations import factory
from backend.integrations.base import LoginProviderError
from backend.integrations.google_oauth import TOKEN_URL, GoogleOAuthClient

CLIENT_ID = "traza-test.apps.googleusercontent.com"
CLIENT_SECRET = "secreto-de-prueba"
REDIRECT_URI = "http://localhost:8000/auth/google/callback"
NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def id_token(**overrides: Any) -> str:
    """Un id_token con la forma del de Google. La firma no importa: llega directo de Google."""
    claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": int(NOW.timestamp()) + 3600,
        "email": "ana.torres@unmsm.edu.pe",
        "email_verified": True,
        "hd": "unmsm.edu.pe",
        "name": "Ana Torres",
        "nonce": "nonce-1",
    }
    claims.update(overrides)
    claims = {key: value for key, value in claims.items() if value is not None}

    def part(data: dict[str, Any]) -> str:
        raw = json.dumps(data).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    return f"{part({'alg': 'RS256'})}.{part(claims)}.firma"


def client_with(
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> tuple[GoogleOAuthClient, list[httpx2.Request]]:
    calls: list[httpx2.Request] = []

    def record(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return handler(request)

    http = httpx2.Client(transport=httpx2.MockTransport(record))
    client = GoogleOAuthClient(
        CLIENT_ID, CLIENT_SECRET, hosted_domain="unmsm.edu.pe", http=http, clock=lambda: NOW
    )
    return client, calls


def token_response(token: str) -> Callable[[httpx2.Request], httpx2.Response]:
    return lambda request: httpx2.Response(200, json={"id_token": token, "access_token": "x"})


def test_a9_enlace_a_google_lleva_state_nonce_y_dominio() -> None:
    client, _ = client_with(token_response(id_token()))

    url = client.authorization_url(state="estado-1", nonce="nonce-1", redirect_uri=REDIRECT_URI)

    parts = urlsplit(url)
    params = {key: values[0] for key, values in parse_qs(parts.query).items()}
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == (
        "https://accounts.google.com/o/oauth2/v2/auth"
    )
    assert params["client_id"] == CLIENT_ID
    assert params["redirect_uri"] == REDIRECT_URI
    assert params["response_type"] == "code"
    assert params["scope"] == "openid email profile"
    assert params["state"] == "estado-1"
    assert params["nonce"] == "nonce-1"
    assert params["hd"] == "unmsm.edu.pe"
    # El secreto nunca viaja por el navegador
    assert CLIENT_SECRET not in url


def test_a9_cambia_el_codigo_por_la_identidad() -> None:
    client, calls = client_with(token_response(id_token()))

    identity = client.fetch_identity(code="codigo-1", redirect_uri=REDIRECT_URI)

    assert identity.email == "ana.torres@unmsm.edu.pe"
    assert identity.email_verified is True
    assert identity.hosted_domain == "unmsm.edu.pe"
    assert identity.name == "Ana Torres"
    assert identity.nonce == "nonce-1"
    assert len(calls) == 1
    assert str(calls[0].url) == TOKEN_URL
    form = parse_qs(calls[0].content.decode())
    assert form["code"] == ["codigo-1"]
    assert form["grant_type"] == ["authorization_code"]
    assert form["redirect_uri"] == [REDIRECT_URI]
    assert form["client_secret"] == [CLIENT_SECRET]


def test_a9_cuenta_personal_sin_dominio() -> None:
    client, _ = client_with(token_response(id_token(email="ana@gmail.com", hd=None)))

    identity = client.fetch_identity(code="c", redirect_uri=REDIRECT_URI)

    assert identity.hosted_domain is None
    assert identity.email == "ana@gmail.com"


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "otra-app.apps.googleusercontent.com"},
        {"iss": "https://login.example.com"},
        {"exp": int(NOW.timestamp()) - 3600},
        {"exp": None},
        {"email": None},
    ],
    ids=["otra-audiencia", "otro-emisor", "vencido", "sin-vencimiento", "sin-correo"],
)
def test_a9_id_token_que_no_es_para_traza_se_rechaza(claims: dict[str, Any]) -> None:
    client, _ = client_with(token_response(id_token(**claims)))

    with pytest.raises(LoginProviderError):
        client.fetch_identity(code="c", redirect_uri=REDIRECT_URI)


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(400, json={"error": "invalid_grant"}),
        httpx2.Response(500, text="error"),
        httpx2.Response(200, text="no es json"),
        httpx2.Response(200, json={"access_token": "x"}),
        httpx2.Response(200, json={"id_token": "no-es-un-jwt"}),
        httpx2.Response(200, json={"id_token": "a.!!!.c"}),
    ],
    ids=["codigo-invalido", "google-caido", "no-json", "sin-id-token", "mal-formado", "base64"],
)
def test_a9_respuesta_mala_de_google_se_rechaza(response: httpx2.Response) -> None:
    client, _ = client_with(lambda request: response)

    with pytest.raises(LoginProviderError) as error:
        client.fetch_identity(code="c", redirect_uri=REDIRECT_URI)

    assert CLIENT_SECRET not in str(error.value)


def test_a9_sin_conexion_con_google() -> None:
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("sin red")

    client, _ = client_with(fail)

    with pytest.raises(LoginProviderError):
        client.fetch_identity(code="c", redirect_uri=REDIRECT_URI)


def settings(**values: Any) -> Settings:
    base = {"secret_key": "x" * 32, "database_url": "postgresql+psycopg://u:p@localhost/traza"}
    return Settings(_env_file=None, **{**base, **values})  # type: ignore[arg-type]


def test_a9_sin_credenciales_el_login_con_google_esta_apagado() -> None:
    config = settings(google_client_id="", google_client_secret="")

    assert config.google_login_enabled is False
    assert factory.google_login_provider(config) is None


def test_a9_con_credenciales_se_crea_el_cliente() -> None:
    config = settings(google_client_id=CLIENT_ID, google_client_secret=CLIENT_SECRET)

    assert config.google_login_enabled is True
    assert isinstance(factory.google_login_provider(config), GoogleOAuthClient)


@pytest.mark.parametrize(
    "values",
    [{"google_client_id": CLIENT_ID}, {"google_client_secret": CLIENT_SECRET}],
    ids=["falta-secreto", "falta-id"],
)
def test_a9_credenciales_a_medias_no_arranca(values: dict[str, str]) -> None:
    with pytest.raises(ValidationError, match="GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET"):
        settings(**values)


def test_a9_dominio_permitido_se_normaliza() -> None:
    assert settings(google_allowed_domain=" @UNMSM.edu.pe ").google_allowed_domain == (
        "unmsm.edu.pe"
    )


def test_a9_las_pruebas_no_usan_las_credenciales_del_env() -> None:
    assert get_settings().google_login_enabled is False
