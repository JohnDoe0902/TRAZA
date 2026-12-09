"""Elige los adaptadores según las variables de entorno (CLASSIFIER_PROVIDER, etc.).

Si se elige Gemini u OpenAI sin credenciales, el proceso no arranca: un error de configuración debe
verse, no esconderse detrás del respaldo por reglas.
"""

from functools import lru_cache

import openai

from backend.core.config import ConfigurationError, Settings, get_settings
from backend.integrations.base import (
    ClassificationProvider,
    GoogleLogin,
    MessageComposer,
    NotificationProvider,
)
from backend.integrations.gemini_provider import (
    GEMINI_BASE_URL,
    GeminiComposer,
    GeminiProvider,
)
from backend.integrations.google_oauth import GoogleOAuthClient
from backend.integrations.mock_provider import MockProvider
from backend.integrations.openai_provider import OpenAIComposer, OpenAIProvider
from backend.integrations.rule_provider import RuleProvider
from backend.integrations.simulated_whatsapp import SimulatedWhatsApp
from backend.integrations.telegram_channel import TelegramChannel
from backend.integrations.telegram_client import TelegramClient, TelegramError
from backend.services.message_service import TemplateComposer


def openai_client(settings: Settings) -> openai.OpenAI:
    """Cliente con timeout propio y sin reintentos: si falla, se usa el respaldo local."""
    api_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    if not api_key or not settings.openai_model:
        raise ConfigurationError(
            "Elegiste OpenAI, pero faltan OPENAI_API_KEY u OPENAI_MODEL en el .env. "
            "Complétalas o usa CLASSIFIER_PROVIDER=mock|rules y MESSAGE_COMPOSER=templates."
        )
    return openai.OpenAI(api_key=api_key, timeout=settings.openai_timeout_seconds, max_retries=0)


def gemini_client(settings: Settings) -> openai.OpenAI:
    """La misma librería de OpenAI apuntando a Gemini, también sin reintentos."""
    api_key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    if not api_key or not settings.gemini_model:
        raise ConfigurationError(
            "Elegiste Gemini, pero faltan GEMINI_API_KEY o GEMINI_MODEL en el .env. "
            "Complétalas o usa CLASSIFIER_PROVIDER=mock|rules y MESSAGE_COMPOSER=templates."
        )
    return openai.OpenAI(
        api_key=api_key,
        base_url=GEMINI_BASE_URL,
        timeout=settings.gemini_timeout_seconds,
        max_retries=0,
    )


def get_classifier(settings: Settings | None = None) -> ClassificationProvider:
    settings = settings or get_settings()
    if settings.classifier_provider == "gemini":
        return GeminiProvider(gemini_client(settings), settings.gemini_model or "")
    if settings.classifier_provider == "openai":
        return OpenAIProvider(openai_client(settings), settings.openai_model or "")
    if settings.classifier_provider == "rules":
        return RuleProvider()
    return MockProvider()


def get_fallback_classifier() -> ClassificationProvider:
    return RuleProvider()


def get_composer(settings: Settings | None = None) -> MessageComposer:
    settings = settings or get_settings()
    if settings.message_composer == "gemini":
        return GeminiComposer(gemini_client(settings), settings.gemini_model or "")
    if settings.message_composer == "openai":
        return OpenAIComposer(openai_client(settings), settings.openai_model or "")
    return TemplateComposer()


def telegram_client(settings: Settings | None = None) -> TelegramClient:
    """Igual que con OpenAI: si falta el token el proceso no arranca y se ve el porqué."""
    settings = settings or get_settings()
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else ""
    if not token:
        raise ConfigurationError(
            "Elegiste Telegram, pero falta TELEGRAM_BOT_TOKEN en el .env. "
            "Créalo con @BotFather o usa NOTIFICATION_PROVIDER=simulated."
        )
    return TelegramClient(token, timeout=settings.telegram_timeout_seconds)


@lru_cache(maxsize=4)
def _username_from_telegram(token: str, timeout: float) -> str:
    # Una sola consulta por proceso y por token. El nombre del bot no cambia
    return TelegramClient(token, timeout=timeout).get_bot_username()


def telegram_bot_username(settings: Settings | None = None) -> str | None:
    """Nombre del bot para armar el enlace de vinculación.

    Si hay token se lo preguntamos a Telegram. Así el enlace siempre abre el bot del
    token aunque TELEGRAM_BOT_USERNAME esté mal escrito o falte. Si Telegram no responde
    usamos lo que diga el .env.
    """
    settings = settings or get_settings()
    configured = settings.telegram_bot_username
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else ""
    if not token:
        return configured
    try:
        return _username_from_telegram(token, settings.telegram_timeout_seconds)
    except TelegramError:
        return configured


def get_notification_provider(settings: Settings | None = None) -> NotificationProvider:
    settings = settings or get_settings()
    if settings.notification_provider == "telegram":
        return TelegramChannel(telegram_client(settings))
    if settings.notification_provider == "whatsapp":
        raise NotImplementedError("WhatsApp quedó para la V2 (D-41); usa telegram o simulated.")
    return SimulatedWhatsApp()


def google_login_provider(settings: Settings | None = None) -> GoogleLogin | None:
    """Login con Google (A-9). Sin GOOGLE_CLIENT_ID queda apagado y solo hay contraseña.

    Que estén las dos credenciales o ninguna ya lo exige `Settings`.
    """
    settings = settings or get_settings()
    if not settings.google_login_enabled or settings.google_client_secret is None:
        return None
    return GoogleOAuthClient(
        settings.google_client_id or "",
        settings.google_client_secret.get_secret_value(),
        hosted_domain=settings.google_allowed_domain,
        timeout=settings.google_timeout_seconds,
    )
