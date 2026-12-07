"""D-90: el outbox decide si reintenta mirando solo `retryable`, sin códigos HTTP."""

import pytest

from backend.integrations.telegram_client import TelegramError
from backend.services.outbox_service import is_permanent


class Flagged(Exception):
    """Error de cualquier origen que dice si se puede reintentar."""

    def __init__(self, retryable: object) -> None:
        super().__init__("falla")
        self.retryable = retryable


@pytest.mark.parametrize(
    "error",
    [Flagged(False), TelegramError("sendMessage: 403 Forbidden", retryable=False)],
    ids=["cualquier-origen", "telegram"],
)
def test_d90_un_false_explicito_es_definitivo(error: Exception) -> None:
    assert is_permanent(error) is True


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("falla"),
        ConnectionError("caído"),
        TelegramError("sendMessage: 500 Internal Server Error"),
        Flagged(True),
        Flagged(None),
    ],
    ids=["sin-marca", "conexion", "telegram-500", "true", "none"],
)
def test_d90_un_error_desconocido_se_reintenta(error: Exception) -> None:
    assert is_permanent(error) is False
