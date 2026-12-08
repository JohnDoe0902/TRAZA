"""Login con Google (A-9) por OpenID Connect, con el flujo de código de autorización.

TRAZA manda a la persona a Google con `state` y `nonce`. Al volver recibe un código y lo cambia
por el `id_token` directamente con Google, por HTTPS y con el secreto del cliente. Como el token
llega por ese canal y no por el navegador, no hace falta verificar su firma (OpenID Connect Core,
3.1.3.7, punto 6): basta con revisar emisor, audiencia y vencimiento. Así no se agrega otra
librería (D-102). Qué cuentas entran a TRAZA lo decide `auth_service`, no este adaptador.
"""

import base64
import json
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

import httpx2

from backend.core.clock import utcnow
from backend.integrations.base import GoogleIdentity, LoginProviderError

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})
SCOPES = "openid email profile"
# Diferencia de reloj que se tolera con Google al revisar el vencimiento
CLOCK_SKEW_SECONDS = 60


class GoogleOAuthClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        hosted_domain: str,
        timeout: float = 10,
        http: httpx2.Client | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._hosted_domain = hosted_domain
        self._http = http or httpx2.Client(timeout=timeout)
        self._clock = clock

    def authorization_url(self, *, state: str, nonce: str, redirect_uri: str) -> str:
        params = {
            "response_type": "code",
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "state": state,
            "nonce": nonce,
            # Solo le sugiere a Google qué cuentas mostrar; el dominio se comprueba al volver
            "hd": self._hosted_domain,
            "prompt": "select_account",
        }
        return f"{AUTHORIZATION_URL}?{urlencode(params)}"

    def fetch_identity(self, *, code: str, redirect_uri: str) -> GoogleIdentity:
        try:
            response = self._http.post(
                TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )
        except httpx2.HTTPError as exc:
            raise LoginProviderError("No se pudo conectar con Google.") from exc
        if response.status_code != 200:
            raise LoginProviderError(f"Google rechazó el código (HTTP {response.status_code}).")
        try:
            claims = _decode_payload(response.json()["id_token"])
        except (ValueError, KeyError, TypeError) as exc:
            raise LoginProviderError("Google respondió sin un id_token válido.") from exc
        self._check_claims(claims)
        return GoogleIdentity(
            email=claims["email"],
            email_verified=claims.get("email_verified") in (True, "true"),
            hosted_domain=_text(claims.get("hd")),
            name=_text(claims.get("name")),
            nonce=_text(claims.get("nonce")),
        )

    def _check_claims(self, claims: dict[str, Any]) -> None:
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        expires = claims.get("exp")
        now = self._clock().timestamp()
        if (
            claims.get("iss") not in ISSUERS
            or self._client_id not in audiences
            or not isinstance(expires, int | float)
            or expires < now - CLOCK_SKEW_SECONDS
            or not _text(claims.get("email"))
        ):
            raise LoginProviderError("El id_token de Google no es para TRAZA o ya venció.")


def _decode_payload(token: object) -> dict[str, Any]:
    """Contenido del JWT. Errores de formato salen como ValueError o TypeError."""
    if not isinstance(token, str):
        raise TypeError("id_token no es texto")
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("id_token sin tres partes")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    claims = json.loads(base64.urlsafe_b64decode(payload))
    if not isinstance(claims, dict):
        raise ValueError("id_token sin datos")
    return claims


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None
