"""Indicadores y alertas del panel de monitoreo (RF-18, sección 15, CP-17).

Todas las cifras salen de consultas a la base. Si no hay datos para calcular una tasa o un
promedio, el valor es None: no se muestra un cero que no se midió.

Los filtros eligen un conjunto de tickets (por fecha de registro en hora local, prioridad y
categoría) y los indicadores hablan de ese conjunto. La cola de trabajos y las alertas son del
momento y no se filtran.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import BusinessRuleViolation
from backend.models import Ticket
from backend.models.enums import (
    Category,
    ClassificationProvider,
    EventType,
    JobStatus,
    Priority,
    TicketStatus,
)
from backend.repositories import dashboard_repository as repository
from backend.repositories import outbox_repository
from backend.services import ai_metrics_service, health_service

UNCLASSIFIED = "SIN_CLASIFICAR"
ALERT_CODES_SHOWN = 5
SERIES_DAYS = 30
MAX_SERIES_DAYS = 366


@dataclass(frozen=True)
class DashboardFilters:
    date_from: date | None = None
    date_to: date | None = None  # incluida
    priority: Priority | None = None
    category: Category | None = None
    # Facultades que puede ver quien consulta. `None` = todas (superadmin). No sale de la URL:
    # la pone la API con `visible_unit_ids` (A-8)
    unit_ids: frozenset[int] | None = None

    def __post_init__(self) -> None:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise BusinessRuleViolation("La fecha inicial no puede ser posterior a la final.")


NO_FILTERS = DashboardFilters()


@dataclass(frozen=True)
class DayCount:
    day: date
    created: int
    closed: int


@dataclass(frozen=True)
class DashboardMetrics:
    generated_at: datetime
    total_tickets: int
    open_tickets: int
    tickets_by_status: dict[str, int]
    tickets_by_priority: dict[str, int]
    tickets_by_category: dict[str, int]
    classifications_by_provider: dict[str, int]
    # Veces que Gemini falló y clasificaron las reglas, por motivo
    gemini_fallbacks: dict[str, int]
    gemini_quota_errors: int
    pending_confirmation: int
    escalated: int
    sla_breached: int
    # Atendidos antes de vencer su plazo
    sla_met: int
    failed_notifications: int
    queued_jobs: int
    failed_jobs: int
    # Fracciones entre 0 y 1
    reopen_rate: float | None
    confirmed_closure_rate: float | None
    sla_compliance: float | None
    avg_first_response_minutes: float | None
    avg_confirmed_closure_minutes: float | None
    daily: tuple[DayCount, ...]
    ai: ai_metrics_service.AIMetrics
    classifiers: Sequence[ai_metrics_service.ClassifierComparison]


@dataclass(frozen=True)
class Alert:
    title: str
    count: int
    ticket_codes: tuple[str, ...] = ()


def _filled(counts: dict, keys: Iterable[StrEnum]) -> dict[str, int]:
    """Todas las claves del enum, en su orden y con cero si no hay filas."""
    return {key.value: counts.get(key, 0) for key in keys}


def _ratio(part: int, total: int) -> float | None:
    return round(part / total, 4) if total else None


def _minutes(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds / 60, 1)


def _start_of(day: date) -> datetime:
    """Las fechas del filtro son de Lima; la base guarda UTC."""
    return datetime.combine(day, time.min, ZoneInfo(get_settings().timezone))


def _where(filters: DashboardFilters) -> list:
    return repository.ticket_conditions(
        created_from=_start_of(filters.date_from) if filters.date_from else None,
        created_before=_start_of(filters.date_to + timedelta(days=1)) if filters.date_to else None,
        priority=filters.priority,
        category=filters.category,
        unit_ids=filters.unit_ids,
    )


def _daily(db: Session, filters: DashboardFilters, now: datetime) -> tuple[DayCount, ...]:
    """Registrados y cerrados por día. Sin fechas, los últimos 30 días."""
    zone = get_settings().timezone
    # Solo la facultad elegida o visible: sin esto el gráfico sumaba las demás (C-10)
    where = repository.ticket_conditions(
        priority=filters.priority, category=filters.category, unit_ids=filters.unit_ids
    )
    first = repository.first_created_at(db, where)
    if first is None:
        return ()
    end = filters.date_to or now.astimezone(ZoneInfo(zone)).date()
    start = filters.date_from or max(
        end - timedelta(days=SERIES_DAYS - 1), first.astimezone(ZoneInfo(zone)).date()
    )
    start = max(start, end - timedelta(days=MAX_SERIES_DAYS - 1))
    if start > end:
        return ()
    window = (_start_of(start), _start_of(end + timedelta(days=1)))
    created = repository.count_by_day(db, Ticket.created_at, zone, *window, where)
    closed = repository.count_by_day(db, Ticket.closed_at, zone, *window, where)
    if not created and not closed:
        return ()
    days = (start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return tuple(DayCount(day, created.get(day, 0), closed.get(day, 0)) for day in days)


def metrics(
    db: Session, now: datetime | None = None, filters: DashboardFilters = NO_FILTERS
) -> DashboardMetrics:
    now = now or utcnow()
    where = _where(filters)
    by_status = _filled(repository.count_tickets_by(db, Ticket.status, where), TicketStatus)
    priorities = repository.count_tickets_by(db, Ticket.priority, where)
    categories = repository.count_tickets_by(db, Ticket.category, where)
    providers = repository.count_classifications_by_provider(db, where)
    jobs = outbox_repository.count_by_status(db)
    ai = ai_metrics_service.metrics(db, where, providers)

    def count(*conditions) -> int:
        return repository.count_tickets(db, *where, *conditions)

    total = sum(by_status.values())
    closed = by_status[TicketStatus.CERRADO.value]
    # Cierre confirmado: lo dio el solicitante con un Sí, no el administrador (D-68)
    confirmed = (
        Ticket.status == TicketStatus.CERRADO,
        repository.has_event(EventType.CONFIRMATION_ACCEPTED),
    )
    asked_to_confirm = repository.has_event(EventType.CONFIRMATION_REQUESTED)
    breached = count(Ticket.sla_breached_at.is_not(None))
    # Los que siguen dentro del plazo sin atender todavía no cuentan ni a favor ni en contra
    met = count(Ticket.first_response_at.is_not(None), Ticket.sla_breached_at.is_(None))

    return DashboardMetrics(
        generated_at=now,
        total_tickets=total,
        open_tickets=total - closed,
        tickets_by_status=by_status,
        tickets_by_priority={
            **_filled(priorities, Priority),
            UNCLASSIFIED: priorities.get(None, 0),
        },
        tickets_by_category={
            **_filled(categories, Category),
            UNCLASSIFIED: categories.get(None, 0),
        },
        classifications_by_provider=_filled(providers, ClassificationProvider),
        gemini_fallbacks=ai.fallbacks_by_reason,
        gemini_quota_errors=ai.quota_errors,
        pending_confirmation=by_status[TicketStatus.PENDIENTE_CONFIRMACION.value],
        escalated=count(Ticket.escalated_at.is_not(None)),
        sla_breached=breached,
        sla_met=met,
        failed_notifications=repository.count_failed_notifications(db, where),
        queued_jobs=jobs.get(JobStatus.PENDING, 0) + jobs.get(JobStatus.RUNNING, 0),
        failed_jobs=jobs.get(JobStatus.FAILED, 0),
        reopen_rate=_ratio(
            count(Ticket.reopen_count > 0, asked_to_confirm), count(asked_to_confirm)
        ),
        confirmed_closure_rate=_ratio(count(*confirmed), closed),
        sla_compliance=_ratio(met, met + breached),
        avg_first_response_minutes=_minutes(
            repository.average_seconds_since_creation(db, Ticket.first_response_at, *where)
        ),
        avg_confirmed_closure_minutes=_minutes(
            repository.average_seconds_since_creation(db, Ticket.closed_at, *where, *confirmed)
        ),
        daily=_daily(db, filters, now),
        ai=ai,
        classifiers=ai_metrics_service.comparison(db, where, providers),
    )


def active_alerts(
    db: Session, now: datetime | None = None, unit_ids: frozenset[int] | None = None
) -> list[Alert]:
    """Lo que pide atención ahora. Los tickets ya cerrados no cuentan.

    Las alertas de tickets solo cuentan los de `unit_ids` (`None` = todas las facultades).
    La del worker es del sistema y la ven todos los administradores.
    """
    alerts: list[Alert] = []
    where = repository.ticket_conditions(unit_ids=unit_ids)

    health = health_service.check(db, now)
    if health.worker.state != health_service.WorkerState.OK:
        alerts.append(Alert("El worker no responde: la cola no se está procesando", 1))

    open_conditions = (
        ("Tickets escalados por reaperturas", Ticket.escalated_at.is_not(None)),
        ("Tickets con el plazo vencido", Ticket.sla_breached_at.is_not(None)),
        ("Clasificaciones por revisar", Ticket.review_required.is_(True)),
    )
    for title, condition in open_conditions:
        count = repository.count_tickets(
            db, Ticket.status != TicketStatus.CERRADO, condition, *where
        )
        if count:
            codes = repository.open_ticket_codes(db, condition, ALERT_CODES_SHOWN, where)
            alerts.append(Alert(title, count, tuple(codes)))

    failed = repository.count_failed_notifications(db, where)
    if failed:
        codes = repository.failed_notification_codes(db, ALERT_CODES_SHOWN, where)
        alerts.append(Alert("Avisos que no se pudieron enviar", failed, tuple(codes)))
    return alerts
