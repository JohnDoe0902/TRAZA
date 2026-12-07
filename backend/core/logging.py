"""Logs en JSON con `ticket_code` y `correlation_id` (RNF-02 y RNF-05, D-75).

Cada línea es un objeto JSON. Quien procesa un ticket abre `log_context(...)` y todo lo que
se registre dentro lleva sus datos. Antes de escribir se enmascaran claves, tokens,
contraseñas, correos y celulares, y de una excepción solo sale su tipo.
"""

import json
import logging
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

_ticket_code: ContextVar[str | None] = ContextVar("ticket_code", default=None)
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)

TICKET_CODE = re.compile(r"\bTRZ-\d{4,}\b")
SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Token de bot de Telegram, claves de Google y claves de OpenAI
    (re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}"), "[token]"),
    (re.compile(r"\b(?:AIza|AQ\.|sk-)[A-Za-z0-9_-]{16,}"), "[clave]"),
    # Contraseña dentro de una URL, como la de la base de datos
    (re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)"), r"\1[clave]\2"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[correo]"),
    # Celular del Perú, con o sin +51, espacios o guiones
    (re.compile(r"(?<!\d)(?:\+?51[\s-]?)?9\d{2}[\s-]?\d{3}[\s-]?\d{3}(?!\d)"), "[teléfono]"),
)
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def mask(text: str) -> str:
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


@contextmanager
def log_context(
    *, ticket_code: str | None = None, correlation_id: uuid.UUID | str | None = None
) -> Iterator[None]:
    """Datos que acompañan a todas las líneas escritas dentro del bloque."""
    code_token = _ticket_code.set(ticket_code)
    id_token = _correlation_id.set(str(correlation_id) if correlation_id else None)
    try:
        yield
    finally:
        _ticket_code.reset(code_token)
        _correlation_id.reset(id_token)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = mask(record.getMessage())
        # Sin contexto, el código se toma del propio mensaje si lo menciona
        found = TICKET_CODE.search(message)
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
            "ticket_code": _ticket_code.get() or (found.group() if found else None),
            "correlation_id": _correlation_id.get(),
        }
        if record.exc_info and record.exc_info[0]:
            # El texto y la traza de una excepción pueden traer datos del usuario
            entry["error"] = record.exc_info[0].__name__
        return json.dumps(entry, ensure_ascii=False)


class JsonHandler(logging.StreamHandler):
    """Clase propia para reconocer nuestro manejador y no duplicarlo."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())


def configure_logging(level: int = logging.INFO) -> None:
    """La usan la web, el worker y el bot. Llamarla dos veces no duplica las líneas."""
    root = logging.getLogger()
    if not any(isinstance(handler, JsonHandler) for handler in root.handlers):
        root.addHandler(JsonHandler())
    root.setLevel(level)
    # Uvicorn trae sus propios manejadores; sin ellos sus líneas también salen en JSON
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
