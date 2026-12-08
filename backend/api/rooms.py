"""Páginas de aulas y sus QR (A-10). Admin: su facultad; superadmin: todas."""

from typing import Annotated

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, Response
from markupsafe import Markup
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, DbSession
from backend.api.page_helpers import RECOVERABLE_ERRORS, flash, pop_flash, redirect
from backend.core.permissions import ensure_admin
from backend.core.templating import templates
from backend.models import User
from backend.models.enums import Role
from backend.repositories import unit_repository
from backend.schemas.errors import field_errors_es
from backend.schemas.room import RoomCreate, RoomName
from backend.services import room_service

router = APIRouter(include_in_schema=False)

ROOMS_PATH = "/admin/aulas"


def _page(
    request: Request,
    db: Session,
    user: User,
    *,
    form: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
    error: str | None = None,
    status_code: int = status.HTTP_200_OK,
) -> Response:
    is_superadmin = user.role == Role.SUPERADMIN
    return templates.TemplateResponse(
        request,
        "admin/aulas.html",
        {
            "user": user,
            "rooms": room_service.list_rooms(db, user),
            "units": unit_repository.list_all(db) if is_superadmin else [],
            "form": form or {},
            "errors": errors or {},
            "error": error,
            "flash": pop_flash(request),
        },
        status_code=status_code,
    )


@router.get(ROOMS_PATH, response_class=HTMLResponse)
def rooms_page(request: Request, user: CurrentUser, db: DbSession) -> Response:
    ensure_admin(user)
    return _page(request, db, user)


@router.post(ROOMS_PATH, response_class=HTMLResponse)
def create_room_submit(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    code: Annotated[str, Form()] = "",
    name: Annotated[str, Form()] = "",
    unit_id: Annotated[str, Form()] = "",
) -> Response:
    ensure_admin(user)
    form = {"code": code, "name": name, "unit_id": unit_id}
    unprocessable = status.HTTP_422_UNPROCESSABLE_CONTENT
    try:
        data = RoomCreate.model_validate({"code": code, "name": name})
    except ValidationError as exc:
        errors = field_errors_es(exc)
        return _page(request, db, user, form=form, errors=errors, status_code=unprocessable)
    try:
        chosen_unit = int(unit_id) if unit_id.isdigit() else None
        room = room_service.create_room(db, user, data, chosen_unit)
    except RECOVERABLE_ERRORS as exc:
        return _page(request, db, user, form=form, error=exc.message, status_code=unprocessable)
    flash(request, "success", f"Se agregó el aula {room.code}.")
    return redirect(ROOMS_PATH)


@router.post(f"{ROOMS_PATH}/{{room_id}}/renombrar")
def rename_room_submit(
    request: Request,
    room_id: int,
    user: CurrentUser,
    db: DbSession,
    name: Annotated[str, Form()] = "",
) -> Response:
    try:
        data = RoomName.model_validate({"name": name})
    except ValidationError:
        flash(request, "danger", "El nombre debe tener entre 3 y 120 caracteres.")
        return redirect(ROOMS_PATH)
    room = room_service.rename_room(db, user, room_id, data)
    flash(request, "success", f"Se renombró el aula {room.code}.")
    return redirect(ROOMS_PATH)


@router.post(f"{ROOMS_PATH}/{{room_id}}/eliminar")
def delete_room_submit(
    request: Request, room_id: int, user: CurrentUser, db: DbSession
) -> Response:
    code = room_service.delete_room(db, user, room_id)
    flash(request, "success", f"Se eliminó el aula {code}. Su QR ya no sirve.")
    return redirect(ROOMS_PATH)


@router.get(f"{ROOMS_PATH}/imprimir", response_class=HTMLResponse)
def print_qr_page(request: Request, user: CurrentUser, db: DbSession) -> Response:
    """Una tarjeta por aula con su QR, lista para imprimir y pegar en la puerta."""
    ensure_admin(user)
    cards = []
    for room in room_service.list_rooms(db, user):
        url = room_service.qr_url(room)
        # El SVG lo arma segno con solo el enlace adentro: es seguro mostrarlo tal cual
        cards.append({"room": room, "url": url, "qr": Markup(room_service.qr_svg(url))})  # noqa: S704
    return templates.TemplateResponse(
        request, "admin/aulas_imprimir.html", {"user": user, "cards": cards}
    )
