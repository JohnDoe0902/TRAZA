"""Qué hace TRAZA con lo que le llega al bot de Telegram.

Atiende cuatro cosas:
- "/start <token>" para vincular la cuenta (ver telegram_link_service).
- Los botones Sí / No de la pregunta A3, que van a confirmation_service.register_answer.
- "/nueva" para registrar una solicitud paso a paso (ver telegram_draft_service).
- "/mis_tickets" para ver los tickets abiertos (ver telegram_tickets_service).

Las respuestas repetidas no hacen daño. Cada botón pulsado trae un id propio de Telegram que
guardamos como provider_event_id, y si el ticket ya no espera respuesta se ignora (regla 7).
No escribimos chat_id ni textos completos en los logs (RN-14).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from backend.integrations.base import TelegramBot
from backend.integrations.telegram_channel import parse_confirmation_callback
from backend.models import Notification, Ticket
from backend.models.enums import ConfirmationSource, MessageType, NotificationChannel, TicketStatus
from backend.repositories import notification_repository, ticket_repository, user_repository
from backend.services import (
    confirmation_service,
    telegram_draft_service,
    telegram_link_service,
    telegram_tickets_service,
)
from backend.services.confirmation_service import AnswerOutcome
from backend.services.telegram_draft_service import DraftStore, Reply
from backend.services.telegram_link_service import LinkOutcome, LinkResult

logger = logging.getLogger("traza.telegram")

HELP_TEXT = (
    "👋 Hola, soy el bot de avisos de TRAZA.\n\n"
    "Para recibir aquí tus avisos:\n"
    "1. Entra a TRAZA con tu cuenta.\n"
    "2. Abre la opción Telegram del menú.\n"
    "3. Pulsa Vincular y abre el enlace."
)

NEW_COMMAND = "/nueva"
CANCEL_COMMAND = "/cancelar"
MY_TICKETS_COMMAND = "/mis_tickets"

# Lo que Telegram muestra en el menú del chat al escribir la barra
BOT_COMMANDS = [
    (NEW_COMMAND, "Registrar una solicitud"),
    (MY_TICKETS_COMMAND, "Ver mis tickets abiertos"),
    (CANCEL_COMMAND, "Descartar la solicitud en curso"),
]

LINK_REPLIES = {
    LinkOutcome.LINKED: (
        "✅ ¡Listo! Tu cuenta de TRAZA quedó vinculada.\n\n"
        "Desde ahora te llegarán aquí los avisos de tus solicitudes."
    ),
    LinkOutcome.ALREADY_LINKED: "👌 Tu cuenta ya estaba vinculada. No hace falta hacer nada más.",
    LinkOutcome.INVALID: "⚠️ Ese enlace no es válido. Pide uno nuevo desde TRAZA.",
    LinkOutcome.EXPIRED: "⌛ Ese enlace ya venció. Pide uno nuevo desde TRAZA.",
    LinkOutcome.CHAT_IN_USE: "🚫 Este Telegram ya está vinculado a otra cuenta de TRAZA.",
}

# Cada Telegram va con una sola cuenta. Al dueño del chat le decimos cuál es y cómo cambiarla
CHAT_IN_USE_TEXT = (
    "🚫 Este Telegram ya está vinculado a la cuenta de {owner}.\n\n"
    "Para usar otra cuenta:\n"
    "1. Entra a TRAZA con la cuenta de {owner}.\n"
    "2. Ve a Telegram y pulsa Desvincular.\n"
    "3. Vuelve a escanear el código con la otra cuenta."
)
ALREADY_LINKED_TEXT = (
    "✅ Ya estás vinculado como {owner}.\n\n"
    "Aquí te llegarán los avisos de tus solicitudes.\n"
    "Para registrar una nueva escribe /nueva.\n"
    "Para ver cómo van escribe /mis_tickets."
)

# Estos salen como aviso corto arriba del chat. Telegram los corta a 200 caracteres
ANSWER_REPLIES = {
    AnswerOutcome.CLOSED: "✅ Gracias por confirmar. Cerramos tu solicitud.",
    AnswerOutcome.REOPENED: "🔄 Entendido. Reabrimos tu solicitud y avisamos al técnico.",
    AnswerOutcome.IGNORED: "👌 Ya teníamos tu respuesta. No cambiamos nada.",
}

NOT_VALID_ANYMORE = "⌛ Esta pregunta ya no está vigente."
NOT_FOR_YOU = "🚫 Este botón no es para ti."


# --- Lo que llega de Telegram, ya ordenado ----------------------------------------------------


@dataclass(frozen=True)
class IncomingMessage:
    chat_id: int
    text: str


@dataclass(frozen=True)
class IncomingCallback:
    callback_id: str
    chat_id: int
    message_id: int
    data: str


def parse_update(update: dict[str, Any]) -> IncomingMessage | IncomingCallback | None:
    """Saca lo que nos sirve de un update. Grupos, fotos y demás se ignoran."""
    if callback := update.get("callback_query"):
        message = callback.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        if chat_id is None or "message_id" not in message:
            return None
        return IncomingCallback(
            callback_id=str(callback["id"]),
            chat_id=int(chat_id),
            message_id=int(message["message_id"]),
            data=str(callback.get("data") or ""),
        )
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    # Solo chats privados. Un aviso de soporte no debe terminar en un grupo
    if chat.get("type") != "private" or not isinstance(message.get("text"), str):
        return None
    return IncomingMessage(chat_id=int(chat["id"]), text=message["text"].strip())


# --- Punto de entrada -------------------------------------------------------------------------


def handle_update(
    db: Session,
    bot: TelegramBot,
    update: dict[str, Any],
    now: datetime,
    drafts: DraftStore | None = None,
) -> None:
    store = drafts if drafts is not None else telegram_draft_service.default_store
    incoming = parse_update(update)
    if isinstance(incoming, IncomingCallback):
        if telegram_draft_service.is_draft_callback(incoming.data):
            _handle_draft_button(db, bot, store, incoming, now)
        else:
            _handle_callback(db, bot, incoming)
    elif isinstance(incoming, IncomingMessage):
        _handle_message(db, bot, store, incoming, now)


def _handle_message(
    db: Session, bot: TelegramBot, store: DraftStore, message: IncomingMessage, now: datetime
) -> None:
    command, _, argument = message.text.partition(" ")
    chat_id = message.chat_id
    if command == NEW_COMMAND:
        _send(bot, chat_id, telegram_draft_service.start(db, store, chat_id, now))
        return
    if command == CANCEL_COMMAND:
        _send(bot, chat_id, telegram_draft_service.cancel(store, chat_id, now))
        return
    if command == MY_TICKETS_COMMAND:
        _safe(bot.send_message, chat_id, telegram_tickets_service.my_tickets_text(db, chat_id))
        return
    # Mientras hay una solicitud en curso el texto libre es la respuesta al paso actual
    if not command.startswith("/") and telegram_draft_service.has_draft(store, chat_id):
        _send(bot, chat_id, telegram_draft_service.answer_text(store, chat_id, message.text, now))
        return
    if command != "/start" or not argument.strip():
        _safe(bot.send_message, message.chat_id, _status_text(db, message.chat_id))
        return
    result = telegram_link_service.link_chat(db, argument.strip(), message.chat_id, now)
    _safe(bot.send_message, message.chat_id, _link_reply(result))


def _status_text(db: Session, chat_id: int) -> str:
    """Si el chat ya está vinculado se lo recordamos. Si no, explicamos cómo hacerlo."""
    owner = telegram_link_service.linked_user(db, chat_id)
    return ALREADY_LINKED_TEXT.format(owner=owner.full_name) if owner else HELP_TEXT


def _link_reply(result: LinkResult) -> str:
    if result.outcome == LinkOutcome.CHAT_IN_USE and result.owner is not None:
        return CHAT_IN_USE_TEXT.format(owner=result.owner.full_name)
    return LINK_REPLIES[result.outcome]


def _handle_draft_button(
    db: Session, bot: TelegramBot, store: DraftStore, callback: IncomingCallback, now: datetime
) -> None:
    result = telegram_draft_service.press(db, store, callback.chat_id, callback.data, now)
    _safe(bot.answer_callback, callback.callback_id, result.notice)
    # Se quitan los botones del mensaje pulsado para que no se usen dos veces
    _safe(bot.remove_buttons, callback.chat_id, callback.message_id)
    if result.message is not None:
        _send(bot, callback.chat_id, result.message)


def _send(bot: TelegramBot, chat_id: int, reply: Reply) -> None:
    _safe(bot.send_message, chat_id, reply.text, reply.buttons)


def _handle_callback(db: Session, bot: TelegramBot, callback: IncomingCallback) -> None:
    parsed = parse_confirmation_callback(callback.data)
    notification = notification_repository.get(db, parsed.notification_id) if parsed else None
    if parsed is None or notification is None or not _is_telegram_question(notification):
        _safe(bot.answer_callback, callback.callback_id, NOT_VALID_ANYMORE)
        return

    recipient = user_repository.get_by_id(db, notification.recipient_user_id)
    if recipient is None or recipient.telegram_chat_id != callback.chat_id:
        # El botón se pulsó desde un chat que no es el del destinatario
        _safe(bot.answer_callback, callback.callback_id, NOT_FOR_YOU)
        return

    ticket = ticket_repository.get_by_id(db, notification.ticket_id)
    assert ticket is not None
    if not _is_current_question(db, ticket, notification):
        # Botón de una ronda anterior. No debe contestar la pregunta nueva
        _safe(bot.answer_callback, callback.callback_id, NOT_VALID_ANYMORE)
        _safe(bot.remove_buttons, callback.chat_id, callback.message_id)
        return

    outcome = confirmation_service.register_answer(
        db,
        ticket=ticket,
        responder=recipient,
        answer=parsed.answer,
        source=ConfirmationSource.TELEGRAM,
        provider_event_id=f"tg-{callback.callback_id}",
        notification_id=notification.id,
    )
    logger.info("Respuesta de Telegram para %s: %s", ticket.public_code, outcome.value)
    _safe(bot.answer_callback, callback.callback_id, ANSWER_REPLIES[outcome])
    _safe(bot.remove_buttons, callback.chat_id, callback.message_id)


def _is_telegram_question(notification: Notification) -> bool:
    return (
        notification.channel == NotificationChannel.TELEGRAM
        and notification.message_type == MessageType.A3
    )


def _is_current_question(db: Session, ticket: Ticket, notification: Notification) -> bool:
    """Solo la última A3 del ticket vale, y solo mientras espera confirmación."""
    if ticket.status != TicketStatus.PENDIENTE_CONFIRMACION:
        # Igual dejamos que register_answer lo registre como respuesta ignorada
        return True
    questions = [
        n.id
        for n in notification_repository.list_for_ticket(db, ticket.id)
        if n.message_type == MessageType.A3
        and n.recipient_user_id == notification.recipient_user_id
    ]
    return bool(questions) and questions[-1] == notification.id


def _safe(action: Callable[..., object], *args: Any) -> None:
    """Las respuestas al chat son cortesía. Si Telegram falla el cambio ya quedó guardado."""
    try:
        action(*args)
    except Exception as exc:
        logger.warning("No se pudo responder en Telegram: %s", type(exc).__name__)
