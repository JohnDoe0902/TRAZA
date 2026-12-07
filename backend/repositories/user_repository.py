from collections.abc import Collection, Iterable, Sequence

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from backend.models import User
from backend.models.enums import Role


def get_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


def get_many(db: Session, user_ids: Iterable[int]) -> dict[int, User]:
    ids = set(user_ids)
    if not ids:
        return {}
    return {user.id: user for user in db.scalars(select(User).where(User.id.in_(ids)))}


def _in_units(query: Select, unit_ids: Collection[int] | None) -> Select:
    """`None` = todas las facultades (lo que ve el superadmin)."""
    return query if unit_ids is None else query.where(User.unit_id.in_(unit_ids))


def list_active_technicians(db: Session, unit_ids: Collection[int] | None) -> Sequence[User]:
    query = select(User).where(User.role == Role.TECHNICIAN, User.is_active.is_(True))
    return db.scalars(_in_units(query, unit_ids).order_by(User.full_name, User.id)).all()


def list_requesters_with_opt_in(db: Session, unit_ids: Collection[int] | None) -> Sequence[User]:
    query = select(User).where(User.role == Role.REQUESTER, User.whatsapp_opt_in.is_(True))
    return db.scalars(_in_units(query, unit_ids).order_by(User.full_name, User.id)).all()


def count(db: Session) -> int:
    return db.scalar(select(func.count(User.id))) or 0


def add(db: Session, user: User) -> User:
    db.add(user)
    db.flush()
    return user


def get_by_telegram_link_token(db: Session, token: str) -> User | None:
    return db.scalar(select(User).where(User.telegram_link_token == token))


def get_by_telegram_chat_id(db: Session, chat_id: int) -> User | None:
    return db.scalar(select(User).where(User.telegram_chat_id == chat_id))


def list_active_admins(db: Session, unit_id: int) -> Sequence[User]:
    query = select(User).where(
        User.role == Role.ADMIN, User.is_active.is_(True), User.unit_id == unit_id
    )
    return db.scalars(query.order_by(User.id)).all()


def list_active_superadmins(db: Session) -> Sequence[User]:
    query = select(User).where(User.role == Role.SUPERADMIN, User.is_active.is_(True))
    return db.scalars(query.order_by(User.id)).all()


def list_admins_of_units(db: Session) -> Sequence[User]:
    """Administradores de todas las facultades, para la página del superadmin."""
    query = select(User).where(User.role == Role.ADMIN)
    return db.scalars(query.order_by(User.unit_id, User.full_name, User.id)).all()


def list_full_names(db: Session) -> Sequence[str]:
    return db.scalars(select(User.full_name)).all()
