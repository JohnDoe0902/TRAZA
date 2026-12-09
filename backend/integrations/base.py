"""Interfaces (Protocol) de los servicios externos y sus tipos de datos.

Los servicios dependen de estas interfaces, nunca de un cliente HTTP concreto.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from backend.integrations.telegram_client import InlineButton
from backend.models.enums import (
    Category,
    Impact,
    MessageType,
    NotificationChannel,
    NotificationStatus,
    Urgency,
)
from backend.models.enums import (
    ClassificationProvider as ProviderName,
)


@dataclass(frozen=True)
class ClassificationExample:
    """Una solicitud ya corregida por el administrador, sin datos de quien la envió."""

    title: str
    description: str
    category: Category
    impact: Impact
    urgency: Urgency


@dataclass(frozen=True)
class TicketText:
    """Lo único que se envía a un clasificador: nunca nombres, teléfonos ni correos (RN-14)."""

    title: str
    description: str
    location: str | None = None
    # Solo los usa un proveedor que declare `uses_examples`
    examples: tuple[ClassificationExample, ...] = ()


class ClassificationResult(BaseModel):
    """Esquema de salida de la sección 13.1, común a todos los proveedores."""

    model_config = ConfigDict(extra="forbid")

    category: Category
    impact: Impact
    urgency: Urgency
    human_review_required: bool = False
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    rationale: str | None = Field(default=None, max_length=200)


class ClassificationProvider(Protocol):
    name: ProviderName
    model_version: str | None

    def classify(self, text: TicketText) -> ClassificationResult: ...


@dataclass(frozen=True)
class OutgoingMessage:
    """Datos mínimos para transportar un mensaje; el teléfono solo si hay opt-in."""

    notification_id: int
    message_type: MessageType
    body: str
    phone_e164: str | None
    # Solo lo usa el canal de Telegram. Es el chat que la persona vinculó con el bot
    telegram_chat_id: int | None = None
    # Datos del ticket para armar la ficha del mensaje. Son del propio destinatario
    ticket_code: str | None = None
    ticket_title: str | None = None


@dataclass(frozen=True)
class SendResult:
    status: NotificationStatus
    provider_message_id: str | None


class NotificationProvider(Protocol):
    channel: NotificationChannel

    def send(self, message: OutgoingMessage) -> SendResult: ...


class ProviderOutputError(ValueError):
    """El proveedor respondió sin una salida utilizable (vacía, rechazada o fuera de esquema)."""


@dataclass(frozen=True)
class ComposeRequest:
    """Lo único que recibe un redactor: datos verificados del ticket, nunca nombres (RN-14)."""

    message_type: MessageType
    purpose: str
    ticket_code: str
    status_label: str
    base_message: str


class MessageComposer(Protocol):
    name: str

    def compose(self, request: ComposeRequest) -> str: ...


class TelegramBot(Protocol):
    """Lo que el servicio del bot necesita de Telegram. En las pruebas va uno falso."""

    def send_message(
        self, chat_id: int, text: str, buttons: list[InlineButton] | None = None
    ) -> int: ...

    def answer_callback(self, callback_query_id: str, text: str) -> None: ...

    def remove_buttons(self, chat_id: int, message_id: int) -> None: ...


@dataclass(frozen=True)
class GoogleIdentity:
    """Lo que TRAZA usa del `id_token` de Google al entrar (A-9). Qué cuentas pasan lo decide
    `auth_service`, no el adaptador."""

    email: str
    email_verified: bool
    # Dominio de Google Workspace de la cuenta (`hd`). Una cuenta personal no lo trae
    hosted_domain: str | None
    name: str | None
    nonce: str | None


class LoginProviderError(Exception):
    """Google no entregó una identidad válida. El mensaje no lleva códigos, tokens ni secretos."""


class GoogleLogin(Protocol):
    """Login con Google por OpenID Connect. En las pruebas va uno falso."""

    def authorization_url(self, *, state: str, nonce: str, redirect_uri: str) -> str: ...

    def fetch_identity(self, *, code: str, redirect_uri: str) -> GoogleIdentity: ...
