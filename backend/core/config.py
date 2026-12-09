"""Configuración de la aplicación, leída solo de variables de entorno (y `.env`)."""

from datetime import date, time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class ConfigurationError(RuntimeError):
    """Configuración incompleta o contradictoria: el proceso no debe arrancar así."""


# Feriados nacionales del Perú en 2026 según gob.pe/feriados. Se cambian con HOLIDAYS
PERU_HOLIDAYS_2026 = tuple(
    date.fromisoformat(day)
    for day in (
        "2026-01-01",  # Año Nuevo
        "2026-04-02",  # Jueves Santo
        "2026-04-03",  # Viernes Santo
        "2026-05-01",  # Día del Trabajo
        "2026-06-07",  # Batalla de Arica y Día de la Bandera
        "2026-06-29",  # San Pedro y San Pablo
        "2026-07-23",  # Día de la Fuerza Aérea
        "2026-07-28",  # Fiestas Patrias
        "2026-07-29",  # Fiestas Patrias
        "2026-08-06",  # Batalla de Junín
        "2026-08-30",  # Santa Rosa de Lima
        "2026-10-08",  # Combate de Angamos
        "2026-11-01",  # Todos los Santos
        "2026-12-08",  # Inmaculada Concepción
        "2026-12-09",  # Batalla de Ayacucho
        "2026-12-25",  # Navidad
    )
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    secret_key: SecretStr = Field(min_length=16)
    database_url: str
    test_database_url: str | None = None
    # Segundos máximos para conectarse con PostgreSQL. Sin límite, si la base no responde la web,
    # /health y el worker se quedan esperando para siempre (D-109). libpq no acepta menos de 2
    db_connect_timeout_seconds: int = Field(default=5, ge=2)
    timezone: str = "America/Lima"
    # Dirección con la que la gente abre TRAZA. Va dentro de los QR de las aulas (A-10)
    public_base_url: str = "http://localhost:8000"
    seed_password: SecretStr | None = None
    # Versión que corre, para /health (D-107). En el servidor la pone desplegar.sh con
    # git describe; en local no hay y /health muestra null
    app_version: str | None = None

    classifier_provider: Literal["mock", "rules", "openai", "gemini"] = "mock"
    message_composer: Literal["templates", "openai", "gemini"] = "templates"
    notification_provider: Literal["simulated", "whatsapp", "telegram"] = "simulated"

    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    openai_timeout_seconds: float = 10

    # La IA del proyecto (D-41). La clave se crea en Google AI Studio y va solo en el .env
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 10
    # RN-04 y D-89 (D-110): lo que clasifica el respaldo por reglas pide revisión del administrador
    # y no se asigna solo. false solo para volver al comportamiento anterior en una emergencia
    fallback_requires_review: bool = True

    # Errores a Sentry (C-10). Vacío significa apagado
    sentry_dsn: SecretStr | None = None

    # Login con Google (A-9, D-97). Las credenciales salen de Google Cloud y van solo en el .env.
    # Sin las dos, el botón no aparece y solo queda el login con contraseña
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_allowed_domain: str = "unmsm.edu.pe"
    google_timeout_seconds: float = 10

    whatsapp_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None

    # Bot de Telegram (D-41). El token va solo en el .env, nunca en el código
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str | None = None
    telegram_timeout_seconds: float = 10
    # Cuánto dura el enlace para vincular la cuenta de Telegram
    telegram_link_minutes: int = 30

    outbox_poll_seconds: int = 5
    outbox_max_attempts: int = 5
    reminder_after_minutes: int = 120
    # Reaperturas con las que un ticket se escala al administrador (A-3, CP-19)
    escalate_after_reopens: int = Field(default=2, ge=1)
    sla_critica_minutes: int = 15
    sla_alta_minutes: int = 30
    sla_media_minutes: int = 120
    sla_baja_minutes: int = 1440

    # Plazos en horario hábil (D-61). Apagado el plazo corre las 24 horas como en la demo
    sla_business_hours: bool = False
    # Días de atención con 1 = lunes y 7 = domingo
    business_days: Annotated[tuple[int, ...], NoDecode] = (1, 2, 3, 4, 5)
    business_open: time = time(8, 0)
    business_close: time = time(18, 0)
    holidays: Annotated[tuple[date, ...], NoDecode] = PERU_HOLIDAYS_2026

    session_max_age_seconds: int = 8 * 60 * 60

    # Fotos adjuntas (A-11). Van en el disco, en un volumen del servidor, nunca en la base
    attachments_dir: Path = Path("data/adjuntos")
    attachment_max_bytes: int = Field(default=3 * 1024 * 1024, gt=0)
    attachments_per_ticket: int = Field(default=5, ge=1)

    @field_validator("business_days", "holidays", mode="before")
    @classmethod
    def split_commas(cls, value: object) -> object:
        """En el .env van separados por comas. Vacío significa ninguno."""
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator("public_base_url")
    @classmethod
    def valid_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise ValueError("PUBLIC_BASE_URL debe empezar con http:// o https://")
        return value

    @field_validator("app_version")
    @classmethod
    def blank_version_is_none(cls, value: str | None) -> str | None:
        """El compose pasa APP_VERSION vacía si la web se recrea sin desplegar.sh."""
        return (value or "").strip() or None

    @field_validator("business_days")
    @classmethod
    def valid_days(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if not value or any(day < 1 or day > 7 for day in value):
            raise ValueError("BUSINESS_DAYS necesita al menos un día entre 1 (lunes) y 7 (domingo)")
        return value

    @field_validator("google_allowed_domain")
    @classmethod
    def valid_google_domain(cls, value: str) -> str:
        value = value.strip().lstrip("@").lower()
        if not value or "@" in value or "." not in value:
            raise ValueError("GOOGLE_ALLOWED_DOMAIN debe ser un dominio, por ejemplo unmsm.edu.pe")
        return value

    @model_validator(mode="after")
    def open_before_close(self) -> "Settings":
        if self.business_open >= self.business_close:
            raise ValueError("BUSINESS_OPEN debe ser antes que BUSINESS_CLOSE")
        return self

    @model_validator(mode="after")
    def google_credentials_together(self) -> "Settings":
        """Con una sola de las dos, el login con Google fallaría recién al usarlo."""
        secret = self.google_client_secret
        has_secret = bool(secret and secret.get_secret_value())
        if bool(self.google_client_id) != has_secret:
            raise ValueError(
                "Para entrar con Google hacen falta GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET "
                "juntos; deja las dos vacías para apagarlo."
            )
        return self

    @property
    def is_development(self) -> bool:
        return self.app_env in ("development", "test")

    @property
    def google_login_enabled(self) -> bool:
        return bool(self.google_client_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
