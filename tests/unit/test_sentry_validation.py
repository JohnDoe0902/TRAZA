"""C-10: la validación de Sentry recorre la web, el worker y el bot sin filtrar nada."""

from pydantic import SecretStr

from backend.core.config import Settings
from scripts.sentry import validar


def test_c10_los_tres_procesos_avisan_su_error_sin_los_senuelos() -> None:
    settings = Settings(
        secret_key="clave-de-prueba-larga",
        database_url="postgresql+psycopg://x",
        sentry_dsn=SecretStr("https://clave@sentry.invalid/1"),
    )

    results = validar.validate(settings, send=False)

    assert [r["proceso"] for r in results] == ["web", "worker", "bot"]
    assert all(r["tipo"] == "ValidacionSentry" for r in results)
    assert all("validar.py:" in r["donde"] for r in results)
    assert [r["filtrado"] for r in results] == [[], [], []]
