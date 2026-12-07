"""RNF-02 y RNF-05: cada línea de log es JSON, trazable y sin datos sensibles."""

import json
import logging
import sys
import uuid
from collections.abc import Iterator

import pytest

from backend.core.logging import JsonFormatter, JsonHandler, configure_logging, log_context


def line(message: str, *args: object, exc_info: object = None) -> dict[str, object]:
    record = logging.LogRecord("traza.prueba", logging.INFO, __file__, 1, message, args, exc_info)
    return json.loads(JsonFormatter().format(record))


def test_rnf05_cada_linea_es_json_con_sus_campos() -> None:
    entry = line("Trabajo %s completado", 7)

    assert entry["message"] == "Trabajo 7 completado"
    assert entry["level"] == "INFO"
    assert entry["logger"] == "traza.prueba"
    assert entry["time"].endswith("+00:00")
    assert entry["ticket_code"] is None and entry["correlation_id"] is None


def test_rnf05_el_contexto_acompana_y_se_limpia() -> None:
    correlation_id = uuid.uuid4()

    with log_context(ticket_code="TRZ-0042", correlation_id=correlation_id):
        inside = line("Procesando")
    outside = line("Listo")

    assert inside["ticket_code"] == "TRZ-0042"
    assert inside["correlation_id"] == str(correlation_id)
    assert outside["ticket_code"] is None and outside["correlation_id"] is None


def test_sin_contexto_toma_el_codigo_del_mensaje() -> None:
    assert line("Solicitud %s registrada", "TRZ-0007")["ticket_code"] == "TRZ-0007"


@pytest.mark.parametrize(
    ("secret", "text"),
    [
        ("123456789:AAHfalsoFALSOfalsoFALSOfalsoFALSO12", "Fallo en bot{}/getUpdates"),
        ("AIzaSyFalsaFalsaFalsaFalsa123456", "Clave {} rechazada"),
        ("AQ.Falsa_falsa-FALSA1234567890", "Clave {} rechazada"),
        ("clave-secreta", "postgresql://traza:{}@db:5432/traza"),
        ("elena.quispe@unmsm.edu.pe", "Aviso para {}"),
        ("987 654 321", "Llamar al {}"),
        ("+51 900-000-001", "Llamar al {}"),
    ],
)
def test_rnf02_no_salen_claves_correos_ni_telefonos(secret: str, text: str) -> None:
    assert secret not in line(text.format(secret))["message"]


def test_rnf02_de_una_excepcion_solo_sale_el_tipo() -> None:
    try:
        raise ValueError("el usuario escribió: mi contraseña es 1234")
    except ValueError:
        entry = line("Falló", exc_info=sys.exc_info())

    assert entry["error"] == "ValueError"
    assert "contraseña" not in json.dumps(entry, ensure_ascii=False)


@pytest.fixture
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def test_configurar_dos_veces_no_duplica(restore_logging: None) -> None:
    configure_logging()
    configure_logging()

    ours = [h for h in logging.getLogger().handlers if isinstance(h, JsonHandler)]
    assert len(ours) == 1
    assert logging.getLogger("uvicorn.access").propagate is True
