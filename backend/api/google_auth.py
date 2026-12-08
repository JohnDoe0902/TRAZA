"""Login con Google @unmsm.edu.pe (A-9, D-97): /auth/google y la vuelta desde Google.

`state` protege la vuelta de que otro sitio la arme (CSRF) y `nonce`, de que se reuse un
`id_token` de otro inicio de sesión. Los dos se guardan en la cookie de sesión firmada y sirven
una sola vez. Sin GOOGLE_CLIENT_ID las dos rutas responden 404 y el botón no aparece.
"""

import secrets
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from backend.api.deps import DbSession
from backend.api.page_helpers import after_login_path, redirect, render_login
from backend.core.config import get_settings
from backend.core.errors import NotAuthenticated, NotFound
from backend.core.security import SESSION_USER_KEY
from backend.integrations import factory
from backend.integrations.base import GoogleLogin
from backend.services import auth_service

router = APIRouter(include_in_schema=False)

CALLBACK_PATH = "/auth/google/callback"
# Lo que se guarda en la sesión entre la ida a Google y la vuelta
PENDING_KEY = "google_login"
EXPIRED = "El inicio de sesión con Google venció o no es válido. Inténtalo de nuevo."
CANCELLED = "No se completó el inicio de sesión con Google."


@lru_cache
def _configured_provider() -> GoogleLogin | None:
    return factory.google_login_provider(get_settings())


def get_google_login() -> GoogleLogin | None:
    """Google configurado en el .env, o None. Las pruebas lo cambian por uno falso."""
    return _configured_provider()


OptionalGoogleLogin = Annotated[GoogleLogin | None, Depends(get_google_login)]


def _callback_url() -> str:
    # La dirección pública y no la del pedido: detrás de Caddy el Host no es confiable (D-96)
    return f"{get_settings().public_base_url}{CALLBACK_PATH}"


def _required(provider: GoogleLogin | None) -> GoogleLogin:
    if provider is None:
        raise NotFound()
    return provider


@router.get("/auth/google")
def google_start(request: Request, google: OptionalGoogleLogin, siguiente: str = "") -> Response:
    provider = _required(google)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    request.session[PENDING_KEY] = {
        "state": state,
        "nonce": nonce,
        "next": after_login_path(siguiente),
    }
    url = provider.authorization_url(state=state, nonce=nonce, redirect_uri=_callback_url())
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


@router.get(CALLBACK_PATH, response_class=HTMLResponse)
def google_callback(
    request: Request,
    db: DbSession,
    google: OptionalGoogleLogin,
    code: str = "",
    state: str = "",
    error: str = "",
) -> Response:
    provider = _required(google)
    pending = request.session.pop(PENDING_KEY, None)
    if not _same_login(pending, state):
        return _failed(request, EXPIRED, after_login_path(None), status.HTTP_400_BAD_REQUEST)
    next_path = after_login_path(pending["next"])
    if error or not code:
        return _failed(request, CANCELLED, next_path, status.HTTP_401_UNAUTHORIZED)
    try:
        user = auth_service.login_with_google(
            db,
            provider,
            code=code,
            redirect_uri=_callback_url(),
            expected_nonce=pending["nonce"],
            allowed_domain=get_settings().google_allowed_domain,
        )
    except NotAuthenticated as exc:
        return _failed(request, exc.message, next_path, status.HTTP_401_UNAUTHORIZED)
    request.session.clear()
    request.session[SESSION_USER_KEY] = user.id
    return redirect(next_path)


def _same_login(pending: object, state: str) -> bool:
    """La vuelta corresponde al inicio de sesión que empezó este navegador."""
    if not isinstance(pending, dict) or not state:
        return False
    expected = pending.get("state")
    return (
        isinstance(expected, str)
        and isinstance(pending.get("nonce"), str)
        and isinstance(pending.get("next"), str)
        and secrets.compare_digest(state.encode(), expected.encode())
    )


def _failed(request: Request, message: str, next_path: str, status_code: int) -> Response:
    return render_login(
        request, next_path=next_path, google_login=True, error=message, status_code=status_code
    )
