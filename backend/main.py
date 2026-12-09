"""Punto de entrada: crea la app, monta routers, plantillas y estáticos."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from backend.api import (
    admin,
    auth,
    dashboard,
    google_auth,
    health,
    rooms,
    rules,
    superadmin,
    telegram,
    tickets,
    web,
)
from backend.core.config import get_settings
from backend.core.errors import register_exception_handlers
from backend.core.logging import configure_logging
from backend.core.monitoring import configure_monitoring

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    # Antes de crear la app para que Sentry vea sus errores
    configure_monitoring(settings, "web")
    app = FastAPI(title="TRAZA", version="0.1.0")
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key.get_secret_value(),
        session_cookie="traza_session",
        max_age=settings.session_max_age_seconds,
        same_site="lax",
        https_only=not settings.is_development,
    )
    register_exception_handlers(app)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(google_auth.router)
    app.include_router(tickets.router)
    app.include_router(web.router)
    app.include_router(admin.router)
    app.include_router(superadmin.router)
    app.include_router(rooms.router)
    app.include_router(rules.router)
    app.include_router(dashboard.router)
    app.include_router(telegram.router)
    return app


app = create_app()
