"""Registro de solicitudes desde Telegram con /nueva (RF-23).

El bot pide los datos de a uno. Primero el título y luego la descripción y el lugar.
Al final muestra un resumen con los botones Registrar y Cancelar. Recién ahí se crea
el ticket con ticket_service.create_ticket igual que desde la web. Valen las mismas
validaciones y el mismo registro en la bitácora y la cola (reglas 3 y 5).

Solo un solicitante con el Telegram vinculado puede usarlo. El borrador vive en un
DraftStore. Hoy es memoria del proceso del bot y si el bot se reinicia el usuario
vuelve a escribir /nueva. Ningún ticket ya registrado se pierde por eso.
"""

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from annotated_types import MaxLen, MinLen
from sqlalchemy.orm import Session

from backend.integrations.telegram_client import InlineButton
from backend.models import User
from backend.models.enums import Role
from backend.schemas.ticket import TicketCreate
from backend.services import telegram_link_service, ticket_service

logger = logging.getLogger("traza.telegram")

DRAFT_TTL = timedelta(minutes=15)
CALLBACK_PREFIX = "n"


class Step(StrEnum):
    TITLE = "TITLE"
    DESCRIPTION = "DESCRIPTION"
    LOCATION = "LOCATION"
    CONFIRM = "CONFIRM"


class Action(StrEnum):
    SKIP_LOCATION = "skip"
    REGISTER = "ok"
    CANCEL = "cancel"


@dataclass(frozen=True)
class Draft:
    step: Step
    expires_at: datetime
    title: str | None = None
    description: str | None = None
    location: str | None = None


@dataclass(frozen=True)
class Reply:
    """Lo que el bot contesta. El texto va al chat y los botones debajo."""

    text: str
    buttons: list[InlineButton] | None = None


@dataclass(frozen=True)
class ButtonReply:
    """Respuesta a un botón. Aviso corto arriba del chat y a veces un mensaje nuevo."""

    notice: str
    message: Reply | None = None


class DraftStore(Protocol):
    def get(self, chat_id: int) -> Draft | None: ...

    def save(self, chat_id: int, draft: Draft) -> None: ...

    def delete(self, chat_id: int) -> None: ...

    def purge_expired(self, now: datetime) -> None: ...


@dataclass
class InMemoryDraftStore:
    """Borradores en memoria del proceso. Alcanza porque corre un solo bot."""

    _drafts: dict[int, Draft] = field(default_factory=dict)

    def get(self, chat_id: int) -> Draft | None:
        return self._drafts.get(chat_id)

    def save(self, chat_id: int, draft: Draft) -> None:
        self._drafts[chat_id] = draft

    def delete(self, chat_id: int) -> None:
        self._drafts.pop(chat_id, None)

    def purge_expired(self, now: datetime) -> None:
        for chat_id in [c for c, d in self._drafts.items() if d.expires_at <= now]:
            del self._drafts[chat_id]


default_store = InMemoryDraftStore()


# --- Textos del bot ---------------------------------------------------------------------------

NOT_LINKED_TEXT = (
    "🔗 Primero vincula tu Telegram con tu cuenta de TRAZA.\n\n"
    "Entra a TRAZA, abre la opción Telegram del menú y pulsa Vincular."
)
NOT_REQUESTER_TEXT = (
    "🚫 Solo los solicitantes registran solicitudes. Tu cuenta es de {role}.\n\n"
    "Los avisos de tus tickets te siguen llegando aquí."
)
ROLE_NAMES = {
    Role.TECHNICIAN: "técnico",
    Role.ADMIN: "administrador",
    Role.SUPERADMIN: "superadministrador",
    Role.REQUESTER: "solicitante",
}

ASK_TITLE = (
    "📝 Vamos a registrar tu solicitud.\n\n"
    "Paso 1 de 3. Escribe un título corto.\n"
    "Por ejemplo: Laboratorio 3 sin internet\n\n"
    "Para salir escribe /cancelar."
)
ASK_DESCRIPTION = (
    "Paso 2 de 3. Cuéntanos qué pasa con el mayor detalle posible.\n"
    "Por ejemplo: desde las 8 a.m. ninguna PC del laboratorio carga páginas web."
)
ASK_LOCATION = (
    "Paso 3 de 3. Escribe dónde ocurre.\n"
    "Por ejemplo: Pabellón nuevo, aula 205\n\n"
    "Si no aplica pulsa Omitir."
)
TOO_SHORT = "⚠️ {what} debe tener al menos {low} caracteres. Escríbelo de nuevo."
TOO_LONG = "⚠️ {what} puede tener como máximo {high} caracteres. Escríbelo de nuevo."
SUMMARY_TEXT = (
    "📋 Revisa tu solicitud:\n\n"
    "Título: {title}\n"
    "Descripción: {description}\n"
    "Lugar: {location}\n\n"
    "Si todo está bien pulsa Registrar."
)
NO_LOCATION = "sin indicar"
REGISTERED_TEXT = (
    "✅ Registramos tu solicitud {code}.\n\n"
    "Te avisaremos aquí cuando la asignen a un técnico y cuando haya una solución."
)
CANCELLED_TEXT = "🗑️ Listo. Descartamos la solicitud. Cuando quieras escribe /nueva."
NOTHING_TO_CANCEL = "No tienes ninguna solicitud en curso. Para empezar una escribe /nueva."
EXPIRED_TEXT = (
    "⌛ La solicitud en curso venció tras {minutes} minutos sin respuesta.\n\n"
    "Escribe /nueva para empezar otra vez."
)
USE_BUTTONS_TEXT = "👇 Usa los botones del resumen para registrar o cancelar."

NOTICE_REGISTERED = "✅ Solicitud registrada."
NOTICE_CANCELLED = "🗑️ Solicitud descartada."
NOTICE_SKIPPED = "👌 Sin lugar."
NOTICE_NOT_VALID = "⌛ Este resumen ya no está vigente."


# --- Comandos ---------------------------------------------------------------------------------


def start(db: Session, store: DraftStore, chat_id: int, now: datetime) -> Reply:
    """/nueva. Si había un borrador a medias se descarta y empieza uno limpio."""
    store.purge_expired(now)
    refusal = _refusal(telegram_link_service.linked_user(db, chat_id))
    if refusal is not None:
        store.delete(chat_id)
        return refusal
    store.save(chat_id, Draft(step=Step.TITLE, expires_at=now + DRAFT_TTL))
    return Reply(ASK_TITLE)


def cancel(store: DraftStore, chat_id: int, now: datetime) -> Reply:
    draft = _active(store, chat_id, now)
    store.delete(chat_id)
    return Reply(CANCELLED_TEXT if draft else NOTHING_TO_CANCEL)


def has_draft(store: DraftStore, chat_id: int) -> bool:
    """Incluye los vencidos para poder avisar que vencieron."""
    return store.get(chat_id) is not None


def answer_text(store: DraftStore, chat_id: int, text: str, now: datetime) -> Reply:
    """Texto libre mientras hay un borrador. Cada respuesta avanza un paso."""
    draft = _active(store, chat_id, now)
    if draft is None:
        return Reply(EXPIRED_TEXT.format(minutes=_ttl_minutes()))

    if draft.step == Step.CONFIRM:
        return _summary(draft, USE_BUTTONS_TEXT)

    target = _FIELD_OF_STEP[draft.step]
    problem = _length_problem(target, text)
    if problem is not None:
        return Reply(problem, _skip_button() if draft.step == Step.LOCATION else None)

    updated = replace(draft, **{target: text}, step=_NEXT_STEP[draft.step])
    store.save(chat_id, _touch(updated, now))
    return _prompt(updated)


# --- Botones ----------------------------------------------------------------------------------


def is_draft_callback(data: str) -> bool:
    return data.startswith(f"{CALLBACK_PREFIX}:")


def press(db: Session, store: DraftStore, chat_id: int, data: str, now: datetime) -> ButtonReply:
    """Botones Omitir y Registrar y Cancelar. Un botón viejo o repetido no hace nada."""
    action = _parse_action(data)
    draft = _active(store, chat_id, now)
    if action is None or draft is None:
        return ButtonReply(NOTICE_NOT_VALID)

    if action == Action.CANCEL:
        store.delete(chat_id)
        return ButtonReply(NOTICE_CANCELLED, Reply(CANCELLED_TEXT))

    if action == Action.SKIP_LOCATION:
        if draft.step != Step.LOCATION:
            return ButtonReply(NOTICE_NOT_VALID)
        updated = replace(draft, location=None, step=Step.CONFIRM)
        store.save(chat_id, _touch(updated, now))
        return ButtonReply(NOTICE_SKIPPED, _prompt(updated))

    if draft.step != Step.CONFIRM:
        return ButtonReply(NOTICE_NOT_VALID)
    return _register(db, store, chat_id, draft)


def _register(db: Session, store: DraftStore, chat_id: int, draft: Draft) -> ButtonReply:
    # Se vuelve a revisar la cuenta porque pudo desvincularse a mitad de la conversación
    user = telegram_link_service.linked_user(db, chat_id)
    refusal = _refusal(user)
    if refusal is not None or user is None:
        store.delete(chat_id)
        return ButtonReply(NOTICE_NOT_VALID, refusal)

    data = TicketCreate(title=draft.title, description=draft.description, location=draft.location)
    ticket = ticket_service.create_ticket(db, user, data)
    # El borrador se borra recién con el ticket guardado. Un segundo toque ya no lo encuentra
    store.delete(chat_id)
    logger.info("Solicitud %s registrada desde Telegram", ticket.public_code)
    return ButtonReply(NOTICE_REGISTERED, Reply(REGISTERED_TEXT.format(code=ticket.public_code)))


# --- Apoyo ------------------------------------------------------------------------------------

_FIELD_OF_STEP = {
    Step.TITLE: "title",
    Step.DESCRIPTION: "description",
    Step.LOCATION: "location",
}
_NEXT_STEP = {
    Step.TITLE: Step.DESCRIPTION,
    Step.DESCRIPTION: Step.LOCATION,
    Step.LOCATION: Step.CONFIRM,
}
_FIELD_NAMES = {"title": "El título", "description": "La descripción", "location": "El lugar"}


def _refusal(user: User | None) -> Reply | None:
    if user is None or not user.is_active:
        return Reply(NOT_LINKED_TEXT)
    if user.role != Role.REQUESTER:
        return Reply(NOT_REQUESTER_TEXT.format(role=ROLE_NAMES[user.role]))
    return None


def _active(store: DraftStore, chat_id: int, now: datetime) -> Draft | None:
    draft = store.get(chat_id)
    if draft is not None and draft.expires_at <= now:
        store.delete(chat_id)
        return None
    return draft


def _touch(draft: Draft, now: datetime) -> Draft:
    """Cada respuesta le da al usuario otros 15 minutos."""
    return replace(draft, expires_at=now + DRAFT_TTL)


def _ttl_minutes() -> int:
    return int(DRAFT_TTL.total_seconds() // 60)


def _limits(field_name: str) -> tuple[int, int]:
    """Los mismos límites del formulario web. Se leen del esquema para no repetirlos."""
    metadata = TicketCreate.model_fields[field_name].metadata
    low = next((m.min_length for m in metadata if isinstance(m, MinLen)), 0)
    high = next(m.max_length for m in metadata if isinstance(m, MaxLen))
    return low, high


def _length_problem(field_name: str, text: str) -> str | None:
    low, high = _limits(field_name)
    what = _FIELD_NAMES[field_name]
    if len(text) < max(low, 1):
        return TOO_SHORT.format(what=what, low=max(low, 1))
    if len(text) > high:
        return TOO_LONG.format(what=what, high=high)
    return None


def _prompt(draft: Draft) -> Reply:
    if draft.step == Step.DESCRIPTION:
        return Reply(ASK_DESCRIPTION)
    if draft.step == Step.LOCATION:
        return Reply(ASK_LOCATION, _skip_button())
    return _summary(draft)


def _summary(draft: Draft, header: str | None = None) -> Reply:
    text = SUMMARY_TEXT.format(
        title=draft.title,
        description=draft.description,
        location=draft.location or NO_LOCATION,
    )
    return Reply(f"{header}\n\n{text}" if header else text, _confirm_buttons())


def _callback(action: Action) -> str:
    return f"{CALLBACK_PREFIX}:{action.value}"


def _skip_button() -> list[InlineButton]:
    return [InlineButton("Omitir", _callback(Action.SKIP_LOCATION))]


def _confirm_buttons() -> list[InlineButton]:
    return [
        InlineButton("Registrar", _callback(Action.REGISTER)),
        InlineButton("Cancelar", _callback(Action.CANCEL)),
    ]


def _parse_action(data: str) -> Action | None:
    prefix, _, value = data.partition(":")
    if prefix != CALLBACK_PREFIX:
        return None
    try:
        return Action(value)
    except ValueError:
        return None
