"""Páginas del administrador: bandeja de tickets con filtros y reasignación (A-4)."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from backend.api.deps import CurrentUser, DbSession
from backend.api.page_helpers import parse_enum, pop_flash
from backend.core.templating import templates
from backend.models.enums import Category, Priority, TicketStatus
from backend.repositories import user_repository
from backend.repositories.ticket_repository import InboxFilters
from backend.services import ticket_service

router = APIRouter(include_in_schema=False)

UNASSIGNED = "sin"


def _technician_filter(value: str | None) -> tuple[int | None, bool]:
    """`tecnico` puede ser el id de un técnico, "sin" (sin asignar) o vacío."""
    if value == UNASSIGNED:
        return None, True
    if value and value.isdigit():
        return int(value), False
    return None, False


@router.get("/admin", response_class=HTMLResponse)
def admin_inbox_page(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    estado: str | None = None,
    prioridad: str | None = None,
    categoria: str | None = None,
    tecnico: str | None = None,
    escalados: str | None = None,
    vencidos: str | None = None,
    revision: str | None = None,
) -> Response:
    technician_id, unassigned = _technician_filter(tecnico)
    filters = InboxFilters(
        status=parse_enum(TicketStatus, estado),
        priority=parse_enum(Priority, prioridad),
        category=parse_enum(Category, categoria),
        technician_id=technician_id,
        unassigned=unassigned,
        escalated=escalados == "1",
        sla_breached=vencidos == "1",
        review_required=revision == "1",
    )
    tickets = ticket_service.admin_inbox(db, user, filters)
    query = request.url.query
    return templates.TemplateResponse(
        request,
        "admin/bandeja.html",
        {
            "user": user,
            "tickets": tickets,
            "filters": filters,
            "technician_value": tecnico or "",
            "technicians": user_repository.list_active_technicians(db),
            # Tickets en los que el admin puede asignar o reasignar (no cerrados ni en espera)
            "assignable": {
                t.id for t in tickets if ticket_service.available_actions(t, user).can_assign
            },
            "return_path": f"/admin?{query}" if query else "/admin",
            "flash": pop_flash(request),
        },
    )
