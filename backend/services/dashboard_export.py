"""Los indicadores del panel en CSV, con los mismos filtros que se ven en pantalla.

Solo cifras: sin nombres, correos ni textos de tickets.
"""

import csv
import io
from collections.abc import Iterator

from backend.services.dashboard_service import DashboardFilters, DashboardMetrics
from backend.services.export_service import UTF8_BOM, safe_cell

SCALARS = (
    "total_tickets",
    "open_tickets",
    "pending_confirmation",
    "escalated",
    "sla_breached",
    "sla_met",
    "failed_notifications",
    "queued_jobs",
    "failed_jobs",
    "reopen_rate",
    "confirmed_closure_rate",
    "sla_compliance",
    "avg_first_response_minutes",
    "avg_confirmed_closure_minutes",
)
GROUPS = (
    "tickets_by_status",
    "tickets_by_priority",
    "tickets_by_category",
    "classifications_by_provider",
)
AI = (
    "classifications",
    "fallbacks",
    "fallback_rate",
    "success_rate",
    "quota_errors",
    "measured_calls",
    "requests",
    "latency_avg_ms",
    "latency_p50_ms",
    "latency_p95_ms",
    "latency_p99_ms",
    "input_tokens",
    "output_tokens",
    "total_tokens",
)


def _rows(
    data: DashboardMetrics, filters: DashboardFilters, units: str
) -> Iterator[tuple[str, str, object]]:
    yield "filtro", "facultad", units
    yield "filtro", "desde", filters.date_from
    yield "filtro", "hasta", filters.date_to
    yield "filtro", "prioridad", filters.priority and filters.priority.value
    yield "filtro", "categoria", filters.category and filters.category.value
    yield "filtro", "generado_utc", data.generated_at.isoformat(timespec="seconds")
    for name in SCALARS:
        yield "tickets", name, getattr(data, name)
    for group in GROUPS:
        for key, value in getattr(data, group).items():
            yield group, key, value
    for name in AI:
        yield "gemini", name, getattr(data.ai, name)
    for reason, total in data.ai.fallbacks_by_reason.items():
        yield "gemini_respaldo", reason, total
    for item in data.classifiers:
        yield "clasificador", f"{item.provider}_clasificaciones", item.classifications
        yield "clasificador", f"{item.provider}_revisadas", item.reviewed
        yield "clasificador", f"{item.provider}_corregidas", item.corrected
    for day in data.daily:
        yield "registrados_por_dia", day.day.isoformat(), day.created
        yield "cerrados_por_dia", day.day.isoformat(), day.closed


def indicators_csv(data: DashboardMetrics, filters: DashboardFilters, units: str = "todas") -> str:
    """`units`: códigos de las facultades incluidas, o "todas"."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(("seccion", "indicador", "valor"))
    for row in _rows(data, filters, units):
        writer.writerow([safe_cell(value) for value in row])
    return UTF8_BOM + output.getvalue()
