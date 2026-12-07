"""Página del superadministrador: facultades y sus administradores (A-8)."""

from typing import Annotated

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, DbSession
from backend.api.page_helpers import flash, pop_flash, redirect
from backend.core.errors import BusinessRuleViolation
from backend.core.permissions import ensure_role
from backend.core.security import MIN_PASSWORD_LENGTH
from backend.core.templating import templates
from backend.models import User
from backend.models.enums import Role
from backend.schemas.errors import field_errors_es
from backend.schemas.unit import UnitWithAdminCreate
from backend.services import unit_service

router = APIRouter(include_in_schema=False)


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
    return templates.TemplateResponse(
        request,
        "superadmin/facultades.html",
        {
            "user": user,
            "units": unit_service.overview(db, user),
            "form": form or {},
            "errors": errors or {},
            "error": error,
            "min_password": MIN_PASSWORD_LENGTH,
            "flash": pop_flash(request),
        },
        status_code=status_code,
    )


@router.get("/superadmin", response_class=HTMLResponse)
def units_page(request: Request, user: CurrentUser, db: DbSession) -> Response:
    ensure_role(user, Role.SUPERADMIN)
    return _page(request, db, user)


@router.post("/superadmin/facultades", response_class=HTMLResponse)
def create_unit_submit(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    code: Annotated[str, Form()] = "",
    name: Annotated[str, Form()] = "",
    admin_full_name: Annotated[str, Form()] = "",
    admin_email: Annotated[str, Form()] = "",
    admin_password: Annotated[str, Form()] = "",
) -> Response:
    ensure_role(user, Role.SUPERADMIN)
    # La contraseña no vuelve al formulario si hay errores
    form = {
        "code": code,
        "name": name,
        "admin_full_name": admin_full_name,
        "admin_email": admin_email,
    }
    unprocessable = status.HTTP_422_UNPROCESSABLE_CONTENT
    try:
        data = UnitWithAdminCreate.model_validate({**form, "admin_password": admin_password})
    except ValidationError as exc:
        errors = field_errors_es(exc)
        return _page(request, db, user, form=form, errors=errors, status_code=unprocessable)
    try:
        unit = unit_service.create_with_admin(db, user, data)
    except BusinessRuleViolation as exc:
        return _page(request, db, user, form=form, error=str(exc), status_code=unprocessable)
    flash(request, "success", f"Se creó la facultad {unit.code} con su administrador.")
    return redirect("/superadmin")
