"""Panel de monitoreo: indicadores en JSON y página /monitoreo (RF-18). Solo ADMIN."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from backend.api.deps import CurrentUser, DbSession
from backend.core.permissions import ensure_role
from backend.core.templating import (
    CATEGORY_LABELS,
    PRIORITY_LABELS,
    STATUS_LABELS,
    templates,
)
from backend.models.enums import ClassificationProvider, Role
from backend.services import dashboard_service
from backend.services.dashboard_service import UNCLASSIFIED, DashboardMetrics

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
# El color sigue al proveedor, no a su posición. Paleta validada para daltonismo
PROVIDER_COLORS = {
    ClassificationProvider.GEMINI: "#257de0",
    ClassificationProvider.RULES: "#f47230",
    ClassificationProvider.MANUAL: "#00b894",
    ClassificationProvider.MOCK: "#f2a600",
    ClassificationProvider.OPENAI: "#ee7fac",
}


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


def _page_context(data: DashboardMetrics) -> dict[str, object]:
    providers = [
        {"label": PROVIDER_LABELS[key], "value": count, "color": PROVIDER_COLORS[key]}
        for key in PROVIDER_LABELS
        if (count := data.classifications_by_provider[key])
    ]
    return {
        "metrics": data,
        "tiles": [
            ("Tickets abiertos", data.open_tickets, f"de {data.total_tickets} registrados"),
            ("Por confirmar", data.pending_confirmation, "esperan al solicitante"),
            ("Escalados", data.escalated, "en total"),
            ("Plazos vencidos", data.sla_breached, "en total"),
            ("Avisos fallidos", data.failed_notifications, "en total"),
            ("En cola", data.queued_jobs, f"{data.failed_jobs} trabajos fallidos"),
        ],
        "rates": [
            ("Tasa de reapertura", _percent(data.reopen_rate)),
            ("Cierres confirmados", _percent(data.confirmed_closure_rate)),
            ("Hasta la primera atención", _duration(data.avg_first_response_minutes)),
            ("Hasta el cierre confirmado", _duration(data.avg_confirmed_closure_minutes)),
        ],
        "bar_charts": [
            _bars("Tickets por estado", "por-estado", data.tickets_by_status, dict(STATUS_LABELS)),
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
        "providers": providers,
        "refresh_seconds": REFRESH_SECONDS,
    }


@router.get("/api/dashboard/metrics", response_model=DashboardMetrics)
def dashboard_metrics(user: CurrentUser, db: DbSession) -> DashboardMetrics:
    ensure_role(user, Role.ADMIN)
    return dashboard_service.metrics(db)


@router.get("/monitoreo", response_class=HTMLResponse, include_in_schema=False)
def monitoring_page(request: Request, user: CurrentUser, db: DbSession) -> Response:
    ensure_role(user, Role.ADMIN)
    context = _page_context(dashboard_service.metrics(db))
    context |= {"user": user, "alerts": dashboard_service.active_alerts(db)}
    return templates.TemplateResponse(request, "monitoreo.html", context)
