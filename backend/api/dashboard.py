"""Panel de monitoreo: indicadores en JSON, página /monitoreo y CSV (RF-18). Solo ADMIN."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, DbSession
from backend.core.errors import NotAuthorized, NotFound
from backend.core.permissions import can_view_unit, ensure_admin, visible_unit_ids
from backend.core.templating import (
    CATEGORY_LABELS,
    FALLBACK_REASONS,
    PRIORITY_LABELS,
    STATUS_LABELS,
    templates,
)
from backend.models import Unit, User
from backend.models.enums import Category, ClassificationProvider, Priority, Role, TicketStatus
from backend.repositories import unit_repository
from backend.services import dashboard_export, dashboard_service, evaluation_service
from backend.services.dashboard_service import UNCLASSIFIED, DashboardFilters, DashboardMetrics

router = APIRouter(tags=["dashboard"])

REFRESH_SECONDS = 30
UNCLASSIFIED_LABEL = {UNCLASSIFIED: "Sin clasificar"}
PROVIDER_LABELS = {
    ClassificationProvider.GEMINI: "Gemini",
    ClassificationProvider.RULES: "Reglas",
    ClassificationProvider.MANUAL: "Manual",
    ClassificationProvider.MOCK: "Simulada",
    ClassificationProvider.OPENAI: "OpenAI",
}
# El color sigue al proveedor, no a su posición. Azules y grises de la interfaz
# (static/css/base.css) con claridad distinta: se distinguen también con daltonismo
PROVIDER_COLORS = {
    ClassificationProvider.GEMINI: "#0b6bd8",
    ClassificationProvider.RULES: "#0c3b78",
    ClassificationProvider.MANUAL: "#7db8f5",
    ClassificationProvider.MOCK: "#a3aebf",
    ClassificationProvider.OPENAI: "#4e5d75",
}


def _optional[T](parse: Callable[[str], T], value: str) -> T | None:
    """El formulario manda vacío lo que no se filtra y un valor inválido se ignora (D-66)."""
    try:
        return parse(value) if value else None
    except ValueError:
        return None


def page_filters(
    desde: str = "", hasta: str = "", prioridad: str = "", categoria: str = ""
) -> tuple[DashboardFilters, str | None]:
    start = _optional(date.fromisoformat, desde)
    end = _optional(date.fromisoformat, hasta)
    warning = None
    if start and end and start > end:
        warning = "La fecha inicial es posterior a la final: no se filtró por fecha."
        start = end = None
    filters = DashboardFilters(
        start, end, _optional(Priority, prioridad), _optional(Category, categoria)
    )
    return filters, warning


PageFilters = Annotated[tuple[DashboardFilters, str | None], Depends(page_filters)]
FOREIGN_UNIT_MESSAGE = "Solo puedes ver los indicadores de tu facultad."


def chosen_unit(facultad: str = "") -> int | None:
    """Facultad elegida en el panel. Solo reduce lo que el usuario ya puede ver."""
    return int(facultad) if facultad.isdigit() else None


ChosenUnit = Annotated[int | None, Depends(chosen_unit)]


@dataclass(frozen=True)
class Scope:
    unit_ids: frozenset[int] | None  # None = todas
    unit_id: int | None  # la elegida en la URL
    label: str  # código de la facultad o "todas"
    units: list[Unit]  # para el selector del superadmin; vacío para el admin


def _query(filters: DashboardFilters, unit_id: int | None = None) -> str:
    values = {
        "facultad": unit_id,
        "desde": filters.date_from,
        "hasta": filters.date_to,
        "prioridad": filters.priority and filters.priority.value,
        "categoria": filters.category and filters.category.value,
    }
    return urlencode({key: value for key, value in values.items() if value})


def _bars(title: str, chart_id: str, counts: dict[str, int], labels: dict) -> dict[str, object]:
    return {
        "id": chart_id,
        "title": title,
        "labels": [labels.get(key, key) for key in counts],
        "values": list(counts.values()),
    }


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def _duration(minutes: float | None) -> str:
    if minutes is None:
        return "—"
    if minutes < 1:
        return "< 1 min"
    if minutes < 60:
        return f"{minutes:.0f} min"
    if minutes < 24 * 60:
        return f"{minutes / 60:.1f} h".replace(".", ",")
    return f"{minutes / (24 * 60):.1f} días".replace(".", ",")


def _gemini_summary(data: DashboardMetrics) -> list[tuple[str, object]]:
    """Filas de la tarjeta de Gemini. Vacía mientras no se haya usado."""
    answered = data.classifications_by_provider[ClassificationProvider.GEMINI]
    failed = sum(data.gemini_fallbacks.values())
    if not answered + failed:
        return []
    return [
        ("Clasificadas por Gemini", answered),
        ("Tasa de éxito", _percent(answered / (answered + failed))),
        ("Respaldo por reglas", f"{failed} ({_percent(failed / (answered + failed))})"),
        *(
            (f"· {FALLBACK_REASONS.get(reason, reason)}", total)
            for reason, total in sorted(data.gemini_fallbacks.items())
        ),
        ("Por cuota agotada", data.gemini_quota_errors),
    ]


def _latency_summary(data: DashboardMetrics) -> list[tuple[str, object]]:
    ai = data.ai
    if not ai.measured_calls:
        return []
    return [
        ("Llamadas medidas", ai.measured_calls),
        ("Pedidos a la API", ai.requests),
        ("Latencia media", f"{ai.latency_avg_ms:.0f} ms"),
        (
            "P50 · P95 · P99",
            f"{ai.latency_p50_ms:.0f} · {ai.latency_p95_ms:.0f} · {ai.latency_p99_ms:.0f} ms",
        ),
        (
            "Tokens (entrada · salida · total)",
            f"{ai.input_tokens} · {ai.output_tokens} · {ai.total_tokens}",
        ),
        *((f"Modelo {model}", f"{total} llamadas") for model, total in ai.models.items()),
    ]


def _page_context(data: DashboardMetrics) -> dict[str, object]:
    providers = [
        {"label": PROVIDER_LABELS[key], "value": count, "color": PROVIDER_COLORS[key]}
        for key in PROVIDER_LABELS
        if (count := data.classifications_by_provider[key])
    ]
    return {
        "metrics": data,
        # Cada cifra lleva el nombre de su ícono de Bootstrap Icons (sin el prefijo bi-)
        "tiles": [
            (
                "ticket-perforated",
                "Tickets abiertos",
                data.open_tickets,
                f"de {data.total_tickets} registrados",
            ),
            (
                "person-check",
                "Por confirmar",
                data.pending_confirmation,
                "esperan al solicitante",
            ),
            ("chevron-double-up", "Escalados", data.escalated, "en total"),
            ("calendar-x", "Plazos vencidos", data.sla_breached, "en total"),
            ("send-x", "Avisos fallidos", data.failed_notifications, "en total"),
            ("list-task", "En cola", data.queued_jobs, f"{data.failed_jobs} trabajos fallidos"),
        ],
        "rates": [
            ("calendar-check", "Cumplimiento del plazo", _percent(data.sla_compliance)),
            ("arrow-repeat", "Tasa de reapertura", _percent(data.reopen_rate)),
            ("patch-check", "Cierres confirmados", _percent(data.confirmed_closure_rate)),
            ("headset", "Hasta la primera atención", _duration(data.avg_first_response_minutes)),
            (
                "check2-all",
                "Hasta el cierre confirmado",
                _duration(data.avg_confirmed_closure_minutes),
            ),
        ],
        "bar_charts": [
            _bars(
                "Tickets por estado",
                "por-estado",
                data.tickets_by_status,
                # La etiqueta completa se corta en pantallas angostas
                {**STATUS_LABELS, TicketStatus.PENDIENTE_CONFIRMACION: "Por confirmar"},
            ),
            _bars(
                "Tickets por prioridad",
                "por-prioridad",
                data.tickets_by_priority,
                {**PRIORITY_LABELS, **UNCLASSIFIED_LABEL},
            ),
            _bars(
                "Tickets por categoría",
                "por-categoria",
                data.tickets_by_category,
                {**CATEGORY_LABELS, **UNCLASSIFIED_LABEL},
            ),
        ],
        "daily": {
            "labels": [item.day.strftime("%d/%m") for item in data.daily],
            "created": [item.created for item in data.daily],
            "closed": [item.closed for item in data.daily],
        },
        "providers": providers,
        "provider_labels": PROVIDER_LABELS,
        "reasons": FALLBACK_REASONS,
        "gemini": _gemini_summary(data),
        "latency": _latency_summary(data),
    }


def _scope(db: Session, user: User, unit_id: int | None) -> Scope:
    """Solo las facultades que el usuario puede ver (A-8, CP-25).

    El superadmin puede elegir una; el admin solo la suya. Pedir otra da 403.
    """
    ensure_admin(user)
    if unit_id is not None and not can_view_unit(user, unit_id):
        raise NotAuthorized(FOREIGN_UNIT_MESSAGE)
    units = list(unit_repository.list_all(db))
    codes = {unit.id: unit.code for unit in units}
    if unit_id is not None and unit_id not in codes:
        raise NotFound("No existe esa facultad.")
    visible = visible_unit_ids(user) if unit_id is None else {unit_id}
    if visible is None:
        label = "todas"
    else:
        label = ", ".join(sorted(codes[unit] for unit in visible if unit in codes)) or "ninguna"
    return Scope(
        unit_ids=None if visible is None else frozenset(visible),
        unit_id=unit_id,
        label=label,
        units=units if user.role == Role.SUPERADMIN else [],
    )


def _panel_context(
    db: Session, user: User, chosen: tuple[DashboardFilters, str | None], unit_id: int | None
) -> dict[str, object]:
    filters, warning = chosen
    scope = _scope(db, user, unit_id)
    filters = replace(filters, unit_ids=scope.unit_ids)
    context = _page_context(dashboard_service.metrics(db, filters=filters))
    return context | {
        "filters": filters,
        "filtered": replace(filters, unit_ids=None) != dashboard_service.NO_FILTERS,
        "warning": warning,
        "scope": scope,
        "alerts": dashboard_service.active_alerts(db, unit_ids=filters.unit_ids),
        "evaluation": evaluation_service.latest(),
        "export_url": f"/monitoreo/exportar.csv?{_query(filters, unit_id)}",
    }


@router.get("/api/dashboard/metrics", response_model=DashboardMetrics)
def dashboard_metrics(
    user: CurrentUser,
    db: DbSession,
    desde: date | None = None,
    hasta: date | None = None,
    prioridad: Priority | None = None,
    categoria: Category | None = None,
    facultad: int | None = None,
) -> DashboardMetrics:
    scope = _scope(db, user, facultad)
    filters = DashboardFilters(desde, hasta, prioridad, categoria, unit_ids=scope.unit_ids)
    return dashboard_service.metrics(db, filters=filters)


@router.get("/monitoreo", response_class=HTMLResponse, include_in_schema=False)
def monitoring_page(
    request: Request, user: CurrentUser, db: DbSession, chosen: PageFilters, unit_id: ChosenUnit
) -> Response:
    context = _panel_context(db, user, chosen, unit_id) | {
        "user": user,
        "refresh_seconds": REFRESH_SECONDS,
        "priorities": PRIORITY_LABELS,
        "categories": CATEGORY_LABELS,
    }
    return templates.TemplateResponse(request, "monitoreo.html", context)


@router.get("/monitoreo/panel", response_class=HTMLResponse, include_in_schema=False)
def monitoring_panel(
    request: Request, user: CurrentUser, db: DbSession, chosen: PageFilters, unit_id: ChosenUnit
) -> Response:
    """Solo las cifras, para actualizar la página sin recargarla."""
    return templates.TemplateResponse(
        request, "monitoreo_panel.html", _panel_context(db, user, chosen, unit_id)
    )


@router.get("/monitoreo/exportar.csv", include_in_schema=False)
def export_indicators(
    user: CurrentUser, db: DbSession, chosen: PageFilters, unit_id: ChosenUnit
) -> Response:
    scope = _scope(db, user, unit_id)
    filters = replace(chosen[0], unit_ids=scope.unit_ids)
    data = dashboard_service.metrics(db, filters=filters)
    return Response(
        content=dashboard_export.indicators_csv(data, filters, scope.label),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="traza-indicadores.csv"'},
    )
