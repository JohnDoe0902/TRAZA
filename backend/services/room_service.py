"""Aulas de cada facultad y sus QR para registrar solicitudes (A-10).

El admin gestiona las aulas de su facultad; el superadmin, las de todas.
"""

from collections.abc import Sequence
from urllib.parse import urlencode

import segno
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import BusinessRuleViolation, NotAuthorized, NotFound
from backend.core.permissions import can_view_unit, ensure_admin, visible_unit_ids
from backend.models import Room, User
from backend.models.enums import Role
from backend.repositories import room_repository, unit_repository
from backend.schemas.room import RoomCreate, RoomName
from backend.services.uow import atomic

NEW_TICKET_PATH = "/tickets/nuevo"


def list_rooms(db: Session, actor: User) -> Sequence[Room]:
    ensure_admin(actor)
    return room_repository.list_for_units(db, visible_unit_ids(actor))


def _unit_for_new_room(db: Session, actor: User, unit_id: int | None) -> int:
    """El admin crea en su facultad; el superadmin debe elegir una."""
    if actor.role != Role.SUPERADMIN:
        assert actor.unit_id is not None
        return actor.unit_id
    if unit_id is None or not any(unit.id == unit_id for unit in unit_repository.list_all(db)):
        raise BusinessRuleViolation("Elige la facultad del aula.")
    return unit_id


def create_room(db: Session, actor: User, data: RoomCreate, unit_id: int | None = None) -> Room:
    ensure_admin(actor)
    unit_id = _unit_for_new_room(db, actor, unit_id)
    if room_repository.get_by_code(db, unit_id, data.code) is not None:
        raise BusinessRuleViolation(f"Ya existe un aula con el código {data.code}.")
    with atomic(db):
        return room_repository.add(db, Room(unit_id=unit_id, code=data.code, name=data.name))


def _room_of_actor(db: Session, actor: User, room_id: int) -> Room:
    ensure_admin(actor)
    room = room_repository.get(db, room_id)
    if room is None:
        raise NotFound("No existe esa aula.")
    if not can_view_unit(actor, room.unit_id):
        raise NotAuthorized("Esa aula es de otra facultad.")
    return room


def rename_room(db: Session, actor: User, room_id: int, data: RoomName) -> Room:
    room = _room_of_actor(db, actor, room_id)
    with atomic(db):
        room.name = data.name
    return room


def delete_room(db: Session, actor: User, room_id: int) -> str:
    """Borra el aula y devuelve su código. Los tickets no la referencian: guardan el texto."""
    room = _room_of_actor(db, actor, room_id)
    code = room.code
    with atomic(db):
        room_repository.delete(db, room)
    return code


def find_for_qr(db: Session, unit_code: str, room_code: str) -> Room | None:
    """El aula que abre un QR. Nulo si el enlace está mal o el aula ya no existe."""
    if not unit_code or not room_code:
        return None
    return room_repository.find_for_qr(db, unit_code.strip().upper(), room_code.strip().upper())


def qr_url(room: Room) -> str:
    """Enlace del QR: el formulario de solicitud con el aula ya elegida.

    Lleva la facultad porque el código del aula solo es único dentro de ella.
    """
    query = urlencode({"facultad": room.unit.code, "aula": room.code})
    return f"{get_settings().public_base_url}{NEW_TICKET_PATH}?{query}"


def qr_svg(url: str) -> str:
    """El QR en SVG, generado aquí mismo con segno, sin servicios externos."""
    return segno.make(url, error="m").svg_inline(dark="#212529", border=2, omitsize=True)
