"""Páginas del administrador: bandeja con filtros y reasignación (A-4) y exportar CSV (A-5)."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response

from backend.api.deps import CurrentUser, DbSession
from backend.api.page_helpers import parse_enum, pop_flash
from backend.core.clock import utcnow
from backend.core.permissions import visible_unit_ids
from backend.core.templating import templates
from backend.models.enums import Category, Priority, TicketStatus
from backend.repositories import user_repository
from backend.repositories.ticket_repository import InboxFilters
from backend.services import export_service, ticket_service

logger = logging.getLogger("traza.admin")
router = APIRouter(include_in_schema=False)

UNASSIGNED = "sin"


def inbox_filters(
    estado: str | None = None,
    prioridad: str | None = None,
    categoria: str | None = None,
    tecnico: str | None = None,
    escalados: str | None = None,
    vencidos: str | None = None,
    revision: str | None = None,
) -> InboxFilters:
    """Filtros de la bandeja desde la URL; un valor inválido se ignora.

    `tecnico` puede ser el id de un técnico, "sin" (sin asignar) o vacío.
    """
    unassigned = tecnico == UNASSIGNED
    technician_id = int(tecnico) if tecnico and tecnico.isdigit() else None
    return InboxFilters(
        status=parse_enum(TicketStatus, estado),
        priority=parse_enum(Priority, prioridad),
        category=parse_enum(Category, categoria),
        technician_id=technician_id,
        unassigned=unassigned,
        escalated=escalados == "1",
        sla_breached=vencidos == "1",
        review_required=revision == "1",
    )


Filters = Annotated[InboxFilters, Depends(inbox_filters)]


@router.get("/admin", response_class=HTMLResponse)
def admin_inbox_page(
    request: Request, user: CurrentUser, db: DbSession, filters: Filters
) -> Response:
    tickets = ticket_service.admin_inbox(db, user, filters)
    query = request.url.query
    return templates.TemplateResponse(
        request,
        "admin/bandeja.html",
        {
            "user": user,
            "tickets": tickets,
            "filters": filters,
            "technician_value": request.query_params.get("tecnico", ""),
            "technicians": user_repository.list_active_technicians(db, visible_unit_ids(user)),
            # Tickets en los que el admin puede asignar o reasignar (no cerrados ni en espera)
            "assignable": {
                t.id for t in tickets if ticket_service.available_actions(t, user).can_assign
            },
            "return_path": f"/admin?{query}" if query else "/admin",
            "export_url": f"/admin/exportar.csv?{query}" if query else "/admin/exportar.csv",
            "flash": pop_flash(request),
        },
    )


@router.get("/admin/exportar.csv")
def export_inbox_csv(user: CurrentUser, db: DbSession, filters: Filters) -> Response:
    """Los tickets de la bandeja con los mismos filtros, en CSV (RF-22)."""
    tickets = ticket_service.admin_inbox(db, user, filters)
    filename = f"traza_tickets_{utcnow():%Y%m%d}.csv"
    logger.info("Exportación CSV de %s tickets por el usuario %s", len(tickets), user.id)
    return Response(
        content=export_service.tickets_csv(tickets),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
