"""Utilidades compartidas por los routers de páginas web (redirecciones, avisos y filtros)."""

from enum import StrEnum

from fastapi import Request, status
from fastapi.responses import RedirectResponse

from backend.core.errors import (
    BusinessRuleViolation,
    ConcurrencyConflict,
    InvalidState,
    InvalidTransition,
)

# Errores de una acción que se muestran como aviso en la misma página (no como página de error).
RECOVERABLE_ERRORS = (BusinessRuleViolation, ConcurrencyConflict, InvalidState, InvalidTransition)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


def flash(request: Request, kind: str, text: str) -> None:
    request.session["flash"] = {"kind": kind, "text": text}


def pop_flash(request: Request) -> dict[str, str] | None:
    return request.session.pop("flash", None)


def parse_enum[E: StrEnum](enum_cls: type[E], value: str | None) -> E | None:
    """Valor del filtro si es válido; si no, None (un filtro inventado se ignora)."""
    return enum_cls(value) if value in enum_cls.__members__ else None


def safe_return_path(path: str | None, allowed_prefixes: tuple[str, ...], default: str) -> str:
    """Ruta interna a la que volver tras un formulario; nunca otro sitio (open redirect).

    `//sitio` o una barra invertida los navegadores los leen como otro dominio: se rechazan.
    """
    if (
        path
        and path.startswith(allowed_prefixes)
        and not path.startswith("//")
        and "\\" not in path
        and not any(ord(char) < 32 for char in path)
    ):
        return path
    return default
