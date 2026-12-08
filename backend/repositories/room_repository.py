from collections.abc import Collection, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.models import Room, Unit


def get(db: Session, room_id: int) -> Room | None:
    return db.get(Room, room_id)


def get_by_code(db: Session, unit_id: int, code: str) -> Room | None:
    return db.scalar(select(Room).where(Room.unit_id == unit_id, Room.code == code))


def find_for_qr(db: Session, unit_code: str, room_code: str) -> Room | None:
    """El aula de un QR: el código del aula solo es único dentro de su facultad."""
    query = (
        select(Room)
        .join(Unit, Unit.id == Room.unit_id)
        .where(Unit.code == unit_code, Room.code == room_code)
        .options(selectinload(Room.unit))
    )
    return db.scalar(query)


def list_for_units(db: Session, unit_ids: Collection[int] | None) -> Sequence[Room]:
    """Aulas de esas facultades (`None` = todas), por facultad y código."""
    query = select(Room).join(Unit, Unit.id == Room.unit_id).options(selectinload(Room.unit))
    if unit_ids is not None:
        query = query.where(Room.unit_id.in_(unit_ids))
    return db.scalars(query.order_by(Unit.code, Room.code)).all()


def add(db: Session, room: Room) -> Room:
    db.add(room)
    db.flush()
    return room


def delete(db: Session, room: Room) -> None:
    db.delete(room)
    db.flush()
