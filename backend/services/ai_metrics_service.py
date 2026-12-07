"""Observabilidad de la IA y comparación de clasificadores con datos de uso real.

Son cifras operativas: salen de la bitácora y de las clasificaciones guardadas. Las de
evaluaciones controladas van aparte (`evaluation_service`).

Latencia, tokens y modelo se registran desde que existe el campo `ai` del evento
TICKET_CLASSIFIED; los tickets clasificados antes cuentan como respuestas o respaldos pero no
tienen medición. Solo se miden las clasificaciones, no la redacción de mensajes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from backend.models.enums import ClassificationProvider
from backend.repositories import dashboard_repository as repository

RECENT_ERRORS = 5


@dataclass(frozen=True)
class AIError:
    ticket_code: str
    at: datetime
    reason: str
    quota: bool
    correlation_id: str


@dataclass(frozen=True)
class AIMetrics:
    classifications: int
    fallbacks: int
    fallback_rate: float | None
    # Respondió algo válido / todas las llamadas (respuestas + respaldos)
    success_rate: float | None
    fallbacks_by_reason: dict[str, int]
    quota_errors: int
    # De las llamadas con medición
    measured_calls: int
    requests: int
    latency_avg_ms: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    latency_p99_ms: float | None
    input_tokens: int
    output_tokens: int
    total_tokens: int
    models: dict[str, int]
    recent_errors: tuple[AIError, ...]


@dataclass(frozen=True)
class ClassifierComparison:
    provider: str
    classifications: int
    # Cuántas pasaron por el administrador y en cuántas cambió algo
    reviewed: int
    corrected: int


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(float(value))


def metrics(
    db: Session, where: repository.Where = (), by_provider: dict | None = None
) -> AIMetrics:
    """`by_provider` evita repetir el conteo si quien llama ya lo tiene (panel)."""
    gemini = ClassificationProvider.GEMINI
    if by_provider is None:
        by_provider = repository.count_classifications_by_provider(db, where)
    answered = by_provider.get(gemini, 0)
    fallbacks = repository.count_fallbacks_by_reason(db, gemini.value, where)
    failed = sum(total for _, total, _ in fallbacks)
    calls = repository.ai_calls_by_model(db, gemini.value, where)
    average, p50, p95, p99 = repository.ai_latency(db, gemini.value, where)
    return AIMetrics(
        classifications=answered,
        fallbacks=failed,
        fallback_rate=round(failed / (answered + failed), 4) if answered + failed else None,
        success_rate=round(answered / (answered + failed), 4) if answered + failed else None,
        fallbacks_by_reason={reason: total for reason, total, _ in fallbacks},
        quota_errors=sum(quota for _, _, quota in fallbacks),
        measured_calls=sum(row[1] for row in calls),
        requests=int(sum(row[2] for row in calls)),
        latency_avg_ms=_rounded(average),
        latency_p50_ms=_rounded(p50),
        latency_p95_ms=_rounded(p95),
        latency_p99_ms=_rounded(p99),
        input_tokens=int(sum(row[3] for row in calls)),
        output_tokens=int(sum(row[4] for row in calls)),
        total_tokens=int(sum(row[5] for row in calls)),
        models={row[0] or "sin dato": row[1] for row in calls},
        recent_errors=tuple(
            AIError(code, at, reason, quota is not None, str(correlation_id))
            for code, at, reason, quota, correlation_id in repository.recent_fallbacks(
                db, gemini.value, RECENT_ERRORS, where
            )
        ),
    )


def comparison(
    db: Session, where: repository.Where = (), totals: dict | None = None
) -> Sequence[ClassifierComparison]:
    """Cada clasificador automático y cuánto lo corrigió el administrador."""
    if totals is None:
        totals = repository.count_classifications_by_provider(db, where)
    automatic: dict[int, tuple] = {}
    manual: dict[int, tuple] = {}
    for ticket_id, provider, *values in repository.classifications_of_reviewed_tickets(db, where):
        if provider == ClassificationProvider.MANUAL:
            manual[ticket_id] = tuple(values)  # vale la última
        else:
            automatic.setdefault(ticket_id, (provider, tuple(values)))
    reviewed = dict.fromkeys(ClassificationProvider, 0)
    corrected = dict.fromkeys(ClassificationProvider, 0)
    for ticket_id, (provider, values) in automatic.items():
        reviewed[provider] += 1
        corrected[provider] += manual[ticket_id] != values
    return [
        ClassifierComparison(provider.value, total, reviewed[provider], corrected[provider])
        for provider in ClassificationProvider
        if provider != ClassificationProvider.MANUAL and (total := totals.get(provider, 0))
    ]
