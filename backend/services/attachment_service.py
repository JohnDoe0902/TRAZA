"""Fotos adjuntas a un ticket (A-11, CP-30, D-99).

- Solo JPG o PNG de hasta ATTACHMENT_MAX_BYTES (3 MB). El tipo se decide por los primeros
  bytes del archivo, no por la extensión ni por lo que diga el navegador.
- El archivo va al disco (ATTACHMENTS_DIR) con un nombre aleatorio; en la base solo quedan
  sus datos. El nombre original solo se muestra, nunca se usa como ruta.
- Agregar una foto deja ATTACHMENT_ADDED en la bitácora, en la misma transacción.
- Quien ve el ticket ve sus fotos. El permiso se revisa sobre el ticket con
  `get_ticket_for_user`, así que un acceso indebido da 403 y deja ACCESS_DENIED.
"""

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePath

from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import BusinessRuleViolation, InvalidState, NotFound
from backend.core.permissions import ensure_can_view_ticket
from backend.models import Attachment, Ticket, User
from backend.models.enums import EventType, TicketStatus
from backend.repositories import attachment_repository
from backend.services import audit_service
from backend.services.uow import atomic

logger = logging.getLogger(__name__)

# Firma de cada tipo aceptado: (primeros bytes, tipo MIME, extensión en el disco)
SIGNATURES: tuple[tuple[bytes, str, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
)
ACCEPTED_TYPES = "image/png,image/jpeg"


class InvalidAttachment(BusinessRuleViolation):
    default_message = "Solo se aceptan fotos JPG o PNG de hasta 3 MB."


@dataclass(frozen=True)
class CheckedImage:
    content: bytes
    content_type: str
    extension: str
    file_name: str


def max_megabytes() -> int:
    return get_settings().attachment_max_bytes // (1024 * 1024)


def check_image(file_name: str | None, content: bytes) -> CheckedImage:
    """Valida tamaño y tipo real. Lanza InvalidAttachment con un mensaje para el usuario."""
    if not content:
        raise InvalidAttachment("El archivo está vacío.")
    if len(content) > get_settings().attachment_max_bytes:
        raise InvalidAttachment(f"La foto pesa más de {max_megabytes()} MB.")
    for signature, content_type, extension in SIGNATURES:
        if content.startswith(signature):
            return CheckedImage(content, content_type, extension, _display_name(file_name))
    raise InvalidAttachment("Solo se aceptan fotos JPG o PNG.")


def _display_name(file_name: str | None) -> str:
    """El nombre que se muestra: sin carpetas ni caracteres de control, y no muy largo."""
    name = PurePath((file_name or "").replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    return name[:120] or "foto"


def add_attachment(db: Session, ticket: Ticket, author: User, image: CheckedImage) -> Attachment:
    """Guarda la foto en el disco y sus datos y el evento en la base, todo o nada."""
    ensure_can_view_ticket(author, ticket)
    if ticket.status == TicketStatus.CERRADO:
        raise InvalidState("No se pueden agregar fotos a un ticket cerrado.")
    settings = get_settings()
    if attachment_repository.count_for_ticket(db, ticket.id) >= settings.attachments_per_ticket:
        raise InvalidAttachment(
            f"El ticket ya tiene {settings.attachments_per_ticket} fotos, que es el máximo."
        )

    storage_name = f"{uuid.uuid4().hex}{image.extension}"
    path = _storage_dir() / storage_name
    path.write_bytes(image.content)
    try:
        with atomic(db):
            attachment = attachment_repository.add(
                db,
                Attachment(
                    ticket_id=ticket.id,
                    author_id=author.id,
                    file_name=image.file_name,
                    content_type=image.content_type,
                    size_bytes=len(image.content),
                    storage_path=storage_name,
                ),
            )
            audit_service.record_event(
                db,
                ticket=ticket,
                event_type=EventType.ATTACHMENT_ADDED,
                actor=author,
                correlation_id=uuid.uuid4(),
                details={
                    "attachment_id": attachment.id,
                    "content_type": image.content_type,
                    "size_bytes": len(image.content),
                },
            )
    except BaseException:
        # Sin fila en la base el archivo no sirve: no se deja huérfano en el disco
        path.unlink(missing_ok=True)
        raise
    logger.info("Adjunto %s agregado al ticket %s", attachment.id, ticket.id)
    return attachment


def list_for_ticket(db: Session, ticket: Ticket) -> list[Attachment]:
    return list(attachment_repository.list_for_ticket(db, ticket.id))


def file_of(db: Session, ticket: Ticket, attachment_id: int) -> tuple[Attachment, Path]:
    """El adjunto de un ticket ya autorizado y su archivo. 404 si no es de ese ticket."""
    attachment = attachment_repository.get_for_ticket(db, ticket.id, attachment_id)
    if attachment is None:
        raise NotFound("No existe esa foto en el ticket.")
    path = _storage_dir() / attachment.storage_path
    if not path.is_file():
        logger.warning("Falta en el disco el archivo del adjunto %s", attachment.id)
        raise NotFound("La foto ya no está disponible.")
    return attachment, path


def _storage_dir() -> Path:
    directory = get_settings().attachments_dir
    directory.mkdir(parents=True, exist_ok=True)
    return directory
