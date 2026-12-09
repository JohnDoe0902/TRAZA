"""Versión desplegada en /health (D-107): cómo se lee APP_VERSION y dónde va en la respuesta."""

import pytest

from backend.core.config import Settings
from backend.services.health_service import HealthReport


def settings(**values: object) -> Settings:
    base = {"secret_key": "x" * 16, "database_url": "postgresql+psycopg://u:p@localhost/db"}
    return Settings(_env_file=None, **{**base, **values})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        (" v2.0 ", "v2.0"),
        ("v2.0-3-g6d1116a-dirty", "v2.0-3-g6d1116a-dirty"),
    ],
)
def test_d107_una_version_vacia_cuenta_como_ninguna(
    valor: str | None, esperado: str | None
) -> None:
    # El compose del servidor la pasa vacía si alguien recrea la web sin desplegar.sh
    assert settings(app_version=valor).app_version == esperado


def test_d107_la_version_va_al_final_de_la_respuesta() -> None:
    report = HealthReport(database_ok=True, version="v2.0").as_dict()

    assert list(report) == ["status", "database", "worker", "queue", "version"]
    assert report["version"] == "v2.0"
