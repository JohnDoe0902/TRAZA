"""Conexión a PostgreSQL y sesión de SQLAlchemy por petición."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.core.config import Settings, get_settings


def build_engine(settings: Settings) -> Engine:
    """Si la base no responde, la conexión se corta a los DB_CONNECT_TIMEOUT_SECONDS (D-109)."""
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.db_connect_timeout_seconds},
    )


engine = build_engine(get_settings())
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependencia de FastAPI: una sesión por petición, cerrada (y revertida) al final."""
    with SessionLocal() as session:
        yield session
