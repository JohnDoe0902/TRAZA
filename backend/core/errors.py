"""Errores de dominio y su traducción a HTTP en un único manejador."""

import logging
from urllib.parse import urlencode

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.exc import OperationalError

from backend.core import monitoring
from backend.core.templating import templates

logger = logging.getLogger(__name__)


class DomainError(Exception):
    status_code: int = status.HTTP_400_BAD_REQUEST
    default_message: str = "La operación no es válida."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class NotAuthenticated(DomainError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_message = "Debes iniciar sesión."


class NotAuthorized(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_message = "No tienes permiso para realizar esta acción."


class NotFound(DomainError):
    status_code = status.HTTP_404_NOT_FOUND
    default_message = "No se encontró el recurso solicitado."


class BusinessRuleViolation(DomainError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    default_message = "La operación no cumple las reglas del sistema."


class InvalidTransition(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_message = "El cambio de estado solicitado no está permitido."


class InvalidState(DomainError):
    """La operación no aplica al estado actual del ticket (no es un cambio de estado)."""

    status_code = status.HTTP_409_CONFLICT
    default_message = "La operación no está permitida en el estado actual del ticket."


class ConcurrencyConflict(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_message = "El ticket fue modificado por otra persona. Recarga e inténtalo de nuevo."


def _login_url(request: Request) -> str:
    """Tras entrar se vuelve a la página pedida, como la del QR de un aula (A-10).

    Solo para GET: un formulario enviado sin sesión no se puede repetir.
    """
    if request.method != "GET" or request.url.path in ("/", "/login"):
        return "/login"
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return f"/login?{urlencode({'siguiente': target})}"


def _is_api_request(request: Request) -> bool:
    return request.url.path.startswith("/api") or request.url.path.startswith("/webhooks")


async def domain_error_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, DomainError)
    if _is_api_request(request):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    if isinstance(exc, NotAuthenticated):
        return RedirectResponse(_login_url(request), status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request,
        "error.html",
        {"status_code": exc.status_code, "message": exc.message},
        status_code=exc.status_code,
    )


DATABASE_UNAVAILABLE = "La base de datos no responde. Inténtalo de nuevo en unos minutos."


async def database_unavailable_handler(request: Request, exc: Exception) -> Response:
    """La base no respondió a tiempo o cortó la conexión: 503 y un aviso claro (D-109).

    El detalle técnico (dirección y puerto) va solo al log, nunca a la página.
    """
    logger.error("La base de datos no respondió en %s", request.url.path, exc_info=exc)
    monitoring.report_error(exc)
    if _is_api_request(request):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": DATABASE_UNAVAILABLE},
        )
    return templates.TemplateResponse(
        request,
        "error.html",
        {"status_code": status.HTTP_503_SERVICE_UNAVAILABLE, "message": DATABASE_UNAVAILABLE},
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(OperationalError, database_unavailable_handler)
