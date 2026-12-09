"""Pantalla de reglas de prioridad y plazos de cada facultad (C-7, CP-31).

El admin edita las de su facultad; el superadmin elige cuál. El resto recibe 403.
"""

from fastapi import APIRouter, Request, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, DbSession
from backend.api.page_helpers import RECOVERABLE_ERRORS, flash, pop_flash, redirect
from backend.core.csrf import FIELD, csrf_token, verify_csrf
from backend.core.errors import ConcurrencyConflict
from backend.core.permissions import ensure_admin
from backend.core.templating import templates
from backend.models import User
from backend.models.enums import Impact, Priority, Role, Urgency
from backend.repositories import unit_repository
from backend.services import rules_service
from backend.services.rules_service import CELLS, MAX_DEADLINE_MINUTES

router = APIRouter(include_in_schema=False)

RULES_PATH = "/admin/reglas"
DEADLINE_ERROR = f"Escribe minutos enteros, de 1 a {MAX_DEADLINE_MINUTES}."


def cell_field(impact: Impact, urgency: Urgency) -> str:
    return f"celda-{impact.value}-{urgency.value}"


def deadline_field(priority: Priority) -> str:
    return f"plazo-{priority.value}"


def readable(minutes: int) -> str:
    """240 → «4 h»; 90 → «1 h 30 min»; 2880 → «2 días»."""
    days, rest = divmod(minutes, 24 * 60)
    hours, mins = divmod(rest, 60)
    parts = []
    if days:
        parts.append(f"{days} día" if days == 1 else f"{days} días")
    if hours:
        parts.append(f"{hours} h")
    if mins:
        parts.append(f"{mins} min")
    return " ".join(parts)


def _unit_id(db: Session, user: User, facultad: str | None) -> int:
    """La facultad pedida; sin pedir, la del admin o la FISI para el superadmin."""
    if facultad and facultad.isdigit():
        return int(facultad)
    if user.unit_id is not None:
        return user.unit_id
    return unit_repository.get_default(db).id


def _page(
    request: Request,
    db: Session,
    user: User,
    unit_id: int,
    *,
    form: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
    error: str | None = None,
    status_code: int = status.HTTP_200_OK,
) -> Response:
    rules = rules_service.rules_of(db, user, unit_id)
    # Lo que muestra cada campo: lo enviado si hubo un error, si no lo vigente
    values = {cell_field(*cell): rules.matrix.priority(*cell).value for cell in CELLS}
    values |= {deadline_field(p): str(minutes) for p, minutes in rules.deadlines.items()}
    values |= form or {}
    is_superadmin = user.role == Role.SUPERADMIN
    return templates.TemplateResponse(
        request,
        "admin/reglas.html",
        {
            "user": user,
            "rules": rules,
            "is_default": rules.unit.code == unit_repository.get_default(db).code,
            "units": unit_repository.list_all(db) if is_superadmin else [],
            "impacts": list(Impact),
            "urgencies": list(Urgency),
            "priorities": list(Priority),
            "values": values,
            "readable": {
                p: readable(int(values[deadline_field(p)]))
                for p in Priority
                if values[deadline_field(p)].isdigit()
            },
            "cell_field": cell_field,
            "deadline_field": deadline_field,
            "max_minutes": MAX_DEADLINE_MINUTES,
            "csrf_field": FIELD,
            "csrf_token": csrf_token(request),
            "errors": errors or {},
            "error": error,
            "flash": pop_flash(request),
        },
        status_code=status_code,
    )


@router.get(RULES_PATH, response_class=HTMLResponse)
def rules_page(
    request: Request, user: CurrentUser, db: DbSession, facultad: str | None = None
) -> Response:
    ensure_admin(user)
    return _page(request, db, user, _unit_id(db, user, facultad))


@router.post(RULES_PATH, response_class=HTMLResponse)
async def save_rules(request: Request, user: CurrentUser, db: DbSession) -> Response:
    ensure_admin(user)
    form = {key: str(value) for key, value in (await request.form()).items()}
    # Antes de leer nada más: un envío armado en otro sitio no llega a tocar las reglas
    verify_csrf(request, form.pop(FIELD, None))
    unit_id = _unit_id(db, user, form.get("facultad"))
    back = f"{RULES_PATH}?facultad={unit_id}"
    errors: dict[str, str] = {}

    matrix = {}
    for impact, urgency in CELLS:
        name = cell_field(impact, urgency)
        value = form.get(name, "")
        if value in Priority.__members__:
            matrix[(impact, urgency)] = Priority(value)
        else:
            errors[name] = "Elige una prioridad."
    deadlines = {}
    for priority in Priority:
        name = deadline_field(priority)
        value = form.get(name, "").strip()
        if value.isdigit() and 0 < int(value) <= MAX_DEADLINE_MINUTES:
            deadlines[priority] = int(value)
        else:
            errors[name] = DEADLINE_ERROR
    version = form.get("version", "")

    unprocessable = status.HTTP_422_UNPROCESSABLE_CONTENT
    if errors or not version.isdigit():
        return _page(
            request,
            db,
            user,
            unit_id,
            form=form,
            errors=errors,
            error=None if version.isdigit() else rules_service.STALE_MESSAGE,
            status_code=unprocessable,
        )
    try:
        saved = rules_service.save(
            db, user, unit_id, matrix, deadlines, expected_version=int(version)
        )
    except ConcurrencyConflict as exc:
        flash(request, "warning", exc.message)
        return redirect(back)
    except RECOVERABLE_ERRORS as exc:
        return _page(
            request, db, user, unit_id, form=form, error=exc.message, status_code=unprocessable
        )
    if saved == int(version):
        flash(request, "info", "No cambiaste nada: las reglas siguen igual.")
    else:
        flash(
            request,
            "success",
            f"Se guardó la versión {saved}. Vale para los tickets que se clasifiquen desde ahora.",
        )
    return redirect(back)
