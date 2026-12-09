"""Clasificación de tickets (RF-05 a RF-07).

La IA (o el mock) sugiere categoría, impacto y urgencia; la prioridad sale de la matriz de la
facultad del ticket (C-7) y la revisión humana de RN-04 (regla 4). Si el proveedor falla o su
salida no valida, se clasifica con reglas y se registra CLASSIFICATION_FALLBACK (regla 6).
"""

import logging
import time
import uuid
from decimal import ROUND_HALF_UP, Decimal

from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import ConcurrencyConflict, InvalidState
from backend.core.permissions import ensure_admin, ensure_can_view_ticket
from backend.integrations.base import (
    ClassificationExample,
    ClassificationProvider,
    ClassificationResult,
    ProviderOutputError,
    TicketText,
)
from backend.integrations.privacy import redact_names, redact_personal_data
from backend.models import Classification, OutboxJob, Ticket, User
from backend.models.enums import (
    ActorType,
    Category,
    EventType,
    Impact,
    JobType,
    TicketStatus,
    Urgency,
)
from backend.models.enums import ClassificationProvider as ProviderName
from backend.repositories import (
    classification_repository,
    outbox_repository,
    ticket_repository,
    user_repository,
)
from backend.services import audit_service, rules_service
from backend.services.priority_rules import needs_review
from backend.services.uow import atomic

logger = logging.getLogger("traza.classification")

# Cuántas correcciones del administrador acompañan a cada pedido (C-9)
MAX_EXAMPLES = 5
EXAMPLE_DESCRIPTION_LENGTH = 300

# De estos se mide latencia y consumo
AI_PROVIDERS = (ProviderName.GEMINI, ProviderName.OPENAI)


def _fallback_reason(exc: Exception) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ValidationError | ProviderOutputError):
        return "invalid_output"
    return "provider_error"


def _admin_examples(db: Session, ticket_id: int) -> tuple[ClassificationExample, ...]:
    """Correcciones recientes, solo con título, descripción y la clasificación correcta."""
    rows = classification_repository.recent_validated(
        db, exclude_ticket_id=ticket_id, limit=MAX_EXAMPLES
    )
    if not rows:
        return ()
    names = user_repository.list_full_names(db)

    def clean(text: str) -> str:
        # Correos y números primero: quitar antes el nombre rompe el correo que lo contiene
        return redact_names(redact_personal_data(text), names)

    return tuple(
        ClassificationExample(
            title=clean(title),
            description=clean(description)[:EXAMPLE_DESCRIPTION_LENGTH],
            category=classification.category_suggested,
            impact=classification.impact_suggested,
            urgency=classification.urgency_suggested,
        )
        for classification, title, description in rows
    )


def _call_record(
    provider: ClassificationProvider, started: float, reason: str | None
) -> dict[str, object] | None:
    """Lo que se observa de una llamada a la IA. Sin textos del ticket ni del error."""
    if provider.name not in AI_PROVIDERS:
        return None
    record: dict[str, object] = {
        "provider": provider.name.value,
        "model": provider.model_version,
        "ok": reason is None,
        "latency_ms": round((time.perf_counter() - started) * 1000),
        # Pedidos y tokens, si el proveedor los informa
        **(getattr(provider, "last_usage", None) or {}),
    }
    # El fallo ya deja su aviso; aquí solo se anota la respuesta
    if reason is None:
        logger.info(
            "La IA (%s, modelo %s) tardó %s ms y usó %s tokens",
            record["provider"],
            record["model"],
            record["latency_ms"],
            record.get("total_tokens", 0),
        )
    return record


def _suggest(
    provider: ClassificationProvider, fallback: ClassificationProvider, text: TicketText
) -> tuple[
    ClassificationProvider,
    ClassificationResult,
    dict[str, object] | None,
    dict[str, object] | None,
]:
    """(proveedor usado, resultado validado, detalle del fallback, registro de la llamada)."""
    started = time.perf_counter()
    try:
        raw = provider.classify(text)
        # Se revalida siempre: un proveedor externo no es fuente de verdad.
        result = ClassificationResult.model_validate(
            raw.model_dump() if isinstance(raw, ClassificationResult) else raw
        )
        return provider, result, None, _call_record(provider, started, None)
    except Exception as exc:
        if provider.name == fallback.name:
            raise
        reason = _fallback_reason(exc)
        # Solo el tipo del error: su texto puede repetir lo que escribió el usuario
        logger.warning(
            "La IA (%s) falló por %s (%s); se clasifica con reglas",
            provider.name.value,
            reason,
            type(exc).__name__,
        )
        details = {"reason": reason, "failed_provider": provider.name.value}
        # El 429 es la cuota agotada; el panel la cuenta aparte (C-10)
        if getattr(exc, "status_code", None) == 429:
            details["quota"] = True
        call = _call_record(provider, started, reason)
        return fallback, fallback.classify(text), details, call


def classify_ticket(
    db: Session,
    ticket_id: int,
    correlation_id: uuid.UUID,
    *,
    provider: ClassificationProvider,
    fallback: ClassificationProvider,
) -> Classification | None:
    """Trabajo CLASSIFY_TICKET. Idempotente: un ticket ya clasificado no se reclasifica."""
    ticket = ticket_repository.get_by_id(db, ticket_id)
    if ticket is None or ticket.priority is not None:
        return None

    examples = _admin_examples(db, ticket.id) if getattr(provider, "uses_examples", False) else ()
    text = TicketText(
        title=ticket.title,
        description=ticket.description,
        location=ticket.location,
        examples=examples,
    )
    used, result, fallback_details, call = _suggest(provider, fallback, text)

    confidence = (
        result.confidence.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if result.confidence is not None
        else None
    )
    # La matriz de la facultad del ticket (C-7); con ella se guarda su versión
    matrix = rules_service.matrix_for(db, ticket.unit_id)
    priority = matrix.priority(result.impact, result.urgency)
    review_required = needs_review(result.category, confidence, result.human_review_required)
    # RN-04 (D-110): las reglas casi no reconocen incidentes de seguridad, así que todo lo que
    # clasifica el respaldo espera al administrador. false solo en una emergencia
    if fallback_details is not None and get_settings().fallback_requires_review:
        review_required = True

    with atomic(db):
        if fallback_details is not None:
            audit_service.record_event(
                db,
                ticket=ticket,
                event_type=EventType.CLASSIFICATION_FALLBACK,
                actor=None,
                correlation_id=correlation_id,
                details=fallback_details,
            )
        classification = classification_repository.add(
            db,
            Classification(
                ticket_id=ticket.id,
                provider=used.name,
                category_suggested=result.category,
                impact_suggested=result.impact,
                urgency_suggested=result.urgency,
                priority_computed=priority,
                confidence=confidence,
                review_required=review_required,
                rationale=result.rationale,
                rules_version=matrix.label,
                model_version=used.model_version,
            ),
        )
        _apply_to_ticket(ticket, classification)
        audit_service.record_event(
            db,
            ticket=ticket,
            event_type=EventType.TICKET_CLASSIFIED,
            actor=None,
            actor_type=ActorType.SYSTEM,
            correlation_id=correlation_id,
            details={
                "provider": used.name.value,
                "category": result.category.value,
                "impact": result.impact.value,
                "urgency": result.urgency.value,
                "priority": priority.value,
                "review_required": review_required,
                # Qué matriz decidió la prioridad, aunque después la facultad la cambie
                "rules_version": matrix.label,
                **({"ai": call} if call else {}),
            },
        )
        if not review_required:
            outbox_repository.add(
                db,
                OutboxJob(
                    ticket_id=ticket.id,
                    job_type=JobType.AUTO_ASSIGN,
                    payload_safe_json={
                        "ticket_id": ticket.id,
                        "correlation_id": str(correlation_id),
                    },
                ),
            )
    return classification


def _apply_to_ticket(ticket: Ticket, classification: Classification) -> None:
    ticket.category = classification.category_suggested
    ticket.impact = classification.impact_suggested
    ticket.urgency = classification.urgency_suggested
    ticket.priority = classification.priority_computed
    ticket.review_required = classification.review_required


# --- Validación o corrección por el administrador (RN-04) -------------------------------------


def _snapshot(ticket: Ticket) -> dict[str, object]:
    return {
        "category": ticket.category.value if ticket.category else None,
        "impact": ticket.impact.value if ticket.impact else None,
        "urgency": ticket.urgency.value if ticket.urgency else None,
        "priority": ticket.priority.value if ticket.priority else None,
        "review_required": ticket.review_required,
    }


def validate_classification(
    db: Session,
    ticket: Ticket,
    admin: User,
    *,
    category: Category,
    impact: Impact,
    urgency: Urgency,
    expected_version: int | None = None,
) -> Classification:
    """El administrador confirma o corrige la clasificación sugerida.

    La prioridad se recalcula con la matriz (regla 4) y la revisión pendiente se levanta. Si el
    ticket sigue sin asignar, se encola la asignación automática que RN-04 había frenado.
    """
    ensure_admin(admin)
    ensure_can_view_ticket(admin, ticket)
    if ticket.status == TicketStatus.CERRADO:
        raise InvalidState("No se puede reclasificar un ticket cerrado.")
    if expected_version is not None and expected_version != ticket.version:
        raise ConcurrencyConflict()

    previous = _snapshot(ticket)
    correlation_id = uuid.uuid4()
    matrix = rules_service.matrix_for(db, ticket.unit_id)
    with atomic(db):
        classification = classification_repository.add(
            db,
            Classification(
                ticket_id=ticket.id,
                provider=ProviderName.MANUAL,
                category_suggested=category,
                impact_suggested=impact,
                urgency_suggested=urgency,
                priority_computed=matrix.priority(impact, urgency),
                confidence=None,
                review_required=False,
                rationale=None,
                rules_version=matrix.label,
                model_version=None,
                validated_by=admin.id,
            ),
        )
        _apply_to_ticket(ticket, classification)
        audit_service.record_event(
            db,
            ticket=ticket,
            event_type=EventType.CLASSIFICATION_VALIDATED,
            actor=admin,
            correlation_id=correlation_id,
            details={
                "previous": previous,
                "new": _snapshot(ticket),
                "rules_version": matrix.label,
            },
        )
        if ticket.status == TicketStatus.PENDIENTE and ticket.assigned_technician_id is None:
            outbox_repository.add(
                db,
                OutboxJob(
                    ticket_id=ticket.id,
                    job_type=JobType.AUTO_ASSIGN,
                    payload_safe_json={
                        "ticket_id": ticket.id,
                        "correlation_id": str(correlation_id),
                    },
                ),
            )
    return classification
