"""Token anti-CSRF por sesión para los formularios que cambian datos (D-07, D-106).

El token se guarda en la sesión firmada y cada formulario lo devuelve en un campo oculto. Otro
sitio no puede leerlo, así que no puede armar un envío válido aunque el navegador mande la
cookie. Hoy lo usa `/admin/reglas`; la propuesta para el resto de formularios está en
`docs/propuestas/seguridad_csrf_csp.md`.
"""

import hmac
import secrets

from fastapi import Request

from backend.core.errors import NotAuthorized

SESSION_KEY = "csrf_token"
FIELD = "csrf_token"
INVALID_MESSAGE = (
    "El formulario venció o no salió de TRAZA. Recarga la página e inténtalo de nuevo."
)


def csrf_token(request: Request) -> str:
    """El token de la sesión; lo crea la primera vez."""
    token = request.session.get(SESSION_KEY)
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        request.session[SESSION_KEY] = token
    return token


def verify_csrf(request: Request, submitted: object) -> None:
    """403 si el formulario no trae el token de esta sesión."""
    expected = request.session.get(SESSION_KEY)
    if not (
        isinstance(expected, str)
        and expected
        and isinstance(submitted, str)
        and hmac.compare_digest(expected.encode(), submitted.encode())
    ):
        raise NotAuthorized(INVALID_MESSAGE)
