"""Indicadores y alertas del panel de monitoreo (RF-18, sección 15, CP-17).

Todas las cifras salen de consultas a la base. Si no hay datos para calcular una tasa o un
promedio, el valor es None: no se muestra un cero que no se midió.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy.orm import Session

from backend.core.clock import utcnow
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
from backend.services import health_service

UNCLASSIFIED = "SIN_CLASIFICAR"
ALERT_CODES_SHOWN = 5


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
    failed_notifications: int
    queued_jobs: int
    failed_jobs: int
    # Fracciones entre 0 y 1
    reopen_rate: float | None
    confirmed_closure_rate: float | None
    avg_first_response_minutes: float | None
    avg_confirmed_closure_minutes: float | None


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


def metrics(db: Session, now: datetime | None = None) -> DashboardMetrics:
    by_status = _filled(repository.count_tickets_by(db, Ticket.status), TicketStatus)
    priorities = repository.count_tickets_by(db, Ticket.priority)
    categories = repository.count_tickets_by(db, Ticket.category)
    providers = repository.count_classifications_by_provider(db)
    jobs = outbox_repository.count_by_status(db)
    fallbacks = repository.count_fallbacks_by_reason(db, ClassificationProvider.GEMINI.value)

    total = sum(by_status.values())
    closed = by_status[TicketStatus.CERRADO.value]
    # Cierre confirmado: lo dio el solicitante con un Sí, no el administrador (D-68)
    confirmed = (
        Ticket.status == TicketStatus.CERRADO,
        repository.has_event(EventType.CONFIRMATION_ACCEPTED),
    )
    asked_to_confirm = repository.has_event(EventType.CONFIRMATION_REQUESTED)

    return DashboardMetrics(
        generated_at=now or utcnow(),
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
        gemini_fallbacks={reason: total for reason, total, _ in fallbacks},
        gemini_quota_errors=sum(quota for _, _, quota in fallbacks),
        pending_confirmation=by_status[TicketStatus.PENDIENTE_CONFIRMACION.value],
        escalated=repository.count_tickets(db, Ticket.escalated_at.is_not(None)),
        sla_breached=repository.count_tickets(db, Ticket.sla_breached_at.is_not(None)),
        failed_notifications=repository.count_failed_notifications(db),
        queued_jobs=jobs.get(JobStatus.PENDING, 0) + jobs.get(JobStatus.RUNNING, 0),
        failed_jobs=jobs.get(JobStatus.FAILED, 0),
        reopen_rate=_ratio(
            repository.count_tickets(db, Ticket.reopen_count > 0, asked_to_confirm),
            repository.count_tickets(db, asked_to_confirm),
        ),
        confirmed_closure_rate=_ratio(repository.count_tickets(db, *confirmed), closed),
        avg_first_response_minutes=_minutes(
            repository.average_seconds_since_creation(db, Ticket.first_response_at)
        ),
        avg_confirmed_closure_minutes=_minutes(
            repository.average_seconds_since_creation(db, Ticket.closed_at, *confirmed)
        ),
    )


def active_alerts(db: Session, now: datetime | None = None) -> list[Alert]:
    """Lo que pide atención ahora. Los tickets ya cerrados no cuentan."""
    alerts: list[Alert] = []

    health = health_service.check(db, now)
    if health.worker.state != health_service.WorkerState.OK:
        alerts.append(Alert("El worker no responde: la cola no se está procesando", 1))

    open_conditions = (
        ("Tickets escalados por reaperturas", Ticket.escalated_at.is_not(None)),
        ("Tickets con el plazo vencido", Ticket.sla_breached_at.is_not(None)),
        ("Clasificaciones por revisar", Ticket.review_required.is_(True)),
    )
    for title, condition in open_conditions:
        count = repository.count_tickets(db, Ticket.status != TicketStatus.CERRADO, condition)
        if count:
            codes = repository.open_ticket_codes(db, condition, ALERT_CODES_SHOWN)
            alerts.append(Alert(title, count, tuple(codes)))

    failed = repository.count_failed_notifications(db)
    if failed:
        codes = repository.failed_notification_codes(db, ALERT_CODES_SHOWN)
        alerts.append(Alert("Avisos que no se pudieron enviar", failed, tuple(codes)))
    return alerts
