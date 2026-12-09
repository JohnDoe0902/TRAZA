"""CP-06, CP-24 y RN-05: si Gemini falla, el ticket se clasifica igual con reglas."""

import pytest
from sqlalchemy.orm import Session

from backend.integrations.gemini_provider import GeminiProvider
from backend.integrations.openai_provider import OpenAIClassificationOutput
from backend.models import Ticket
from backend.models.enums import (
    Category,
    ClassificationProvider,
    EventType,
    Impact,
    Priority,
    TicketStatus,
    Urgency,
)
from backend.repositories import classification_repository
from backend.workers.process_outbox import drain
from tests.helpers import (
    Actors,
    FakeGeminiClient,
    events_of,
    fake_providers,
    new_ticket,
    openai_quota_error,
    openai_server_error,
    openai_timeout,
)


def classify_with(db: Session, actors: Actors, client: FakeGeminiClient) -> Ticket:
    ticket = new_ticket(db, actors.requester)
    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))
    db.refresh(ticket)
    return ticket


def assert_fallback(db: Session, ticket: Ticket, reason: str, **extra: object) -> None:
    classification = classification_repository.latest_for_ticket(db, ticket.id)
    assert classification.provider == ClassificationProvider.RULES
    assert ticket.priority is not None
    # RN-04 (D-110): lo que clasifican las reglas espera al administrador, no se asigna solo
    assert ticket.review_required is True
    assert ticket.status == TicketStatus.PENDIENTE
    fallback = events_of(db, ticket, EventType.CLASSIFICATION_FALLBACK)
    assert len(fallback) == 1
    expected = {"reason": reason, "failed_provider": "gemini", **extra}
    assert fallback[0].safe_details_json == expected


def test_cp06_gemini_no_responde_a_tiempo(db: Session, actors: Actors) -> None:
    ticket = classify_with(db, actors, FakeGeminiClient(error=openai_timeout()))
    assert_fallback(db, ticket, "timeout")


def test_cp24_cuota_de_gemini_agotada(db: Session, actors: Actors) -> None:
    ticket = classify_with(db, actors, FakeGeminiClient(error=openai_quota_error()))
    assert_fallback(db, ticket, "provider_error", quota=True)


@pytest.mark.parametrize(
    ("client", "reason"),
    [
        (FakeGeminiClient(parsed=None), "invalid_output"),
        (FakeGeminiClient(error=openai_server_error()), "provider_error"),
    ],
)
def test_rn05_otras_fallas_de_gemini(
    db: Session, actors: Actors, client: FakeGeminiClient, reason: str
) -> None:
    assert_fallback(db, classify_with(db, actors, client), reason)


def test_rf21_clasificacion_con_gemini_guarda_proveedor_y_modelo(
    db: Session, actors: Actors
) -> None:
    parsed = OpenAIClassificationOutput(
        category=Category.REDES,
        impact=Impact.AREA,
        urgency=Urgency.ALTA,
        human_review_required=False,
        confidence=0.88,
        rationale="Laboratorio sin conexión antes de clase.",
    )

    ticket = classify_with(db, actors, FakeGeminiClient(parsed=parsed, model="gemini-falso-9"))

    classification = classification_repository.latest_for_ticket(db, ticket.id)
    assert classification.provider == ClassificationProvider.GEMINI
    assert classification.model_version == "gemini-falso-9"
    assert ticket.priority == Priority.CRITICA  # la matriz, no el modelo
    assert not events_of(db, ticket, EventType.CLASSIFICATION_FALLBACK)
