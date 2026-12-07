"""Observabilidad de la IA: lo que se registra de cada llamada y las cifras que salen de ahí."""

import json
from types import SimpleNamespace

from sqlalchemy.orm import Session

from backend.integrations.gemini_provider import GeminiProvider
from backend.integrations.openai_provider import OpenAIClassificationOutput
from backend.models import Ticket
from backend.models.enums import Category, EventType, Impact, Urgency
from backend.repositories import dashboard_repository as repository
from backend.services import ai_metrics_service, classification_service
from backend.workers.process_outbox import drain
from tests.helpers import (
    Actors,
    FakeGeminiClient,
    events_of,
    fake_providers,
    new_ticket,
    openai_quota_error,
    openai_timeout,
)

OUTPUT = OpenAIClassificationOutput(
    category=Category.REDES,
    impact=Impact.INDIVIDUAL,
    urgency=Urgency.MEDIA,
    human_review_required=False,
    confidence=0.9,
    rationale="Prueba.",
)


class UsageClient(FakeGeminiClient):
    """Como la API real, informa los tokens de cada respuesta."""

    def _respond(self, **message: object) -> SimpleNamespace:
        response = super()._respond(**message)
        response.usage = SimpleNamespace(prompt_tokens=100, completion_tokens=20, total_tokens=130)
        return response


def classify(db: Session, actors: Actors, client: FakeGeminiClient) -> Ticket:
    ticket = new_ticket(db, actors.requester)
    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))
    db.refresh(ticket)
    return ticket


def test_cada_llamada_registra_modelo_latencia_pedidos_y_tokens(
    db: Session, actors: Actors
) -> None:
    ticket = classify(db, actors, UsageClient(parsed=OUTPUT, model="gemini-falso-3"))

    [event] = events_of(db, ticket, EventType.TICKET_CLASSIFIED)
    call = event.safe_details_json["ai"]

    assert call["provider"] == "gemini" and call["model"] == "gemini-falso-3" and call["ok"]
    assert call["latency_ms"] >= 0
    assert (call["requests"], call["input_tokens"], call["total_tokens"]) == (1, 100, 130)
    # Del ticket no viaja nada al registro
    written = json.dumps(call, ensure_ascii=False)
    assert ticket.title not in written and ticket.description not in written


def test_las_reglas_y_el_mock_no_registran_llamada_a_la_ia(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    drain(db, providers=fake_providers())

    [event] = events_of(db, ticket, EventType.TICKET_CLASSIFIED)

    assert "ai" not in event.safe_details_json


def test_las_cifras_juntan_exitos_fallos_latencia_y_tokens(db: Session, actors: Actors) -> None:
    classify(db, actors, UsageClient(parsed=OUTPUT, model="gemini-falso-3"))
    classify(db, actors, UsageClient(parsed=OUTPUT, model="gemini-falso-3"))
    classify(db, actors, FakeGeminiClient(error=openai_quota_error()))
    failed = classify(db, actors, FakeGeminiClient(error=openai_timeout()))
    classify(db, actors, UsageClient(parsed=None))

    result = ai_metrics_service.metrics(db)

    assert (result.classifications, result.fallbacks, result.measured_calls) == (2, 3, 5)
    assert result.fallback_rate == 0.6
    assert result.success_rate == 0.4
    assert result.fallbacks_by_reason == {
        "invalid_output": 1,
        "provider_error": 1,
        "timeout": 1,
    }
    assert result.quota_errors == 1
    assert result.requests == 5
    assert result.total_tokens == 390
    assert result.models["gemini-falso-3"] == 2
    assert 0 <= result.latency_p50_ms <= result.latency_p95_ms <= result.latency_p99_ms
    # El último error se puede rastrear hasta su ticket y sus eventos
    created = events_of(db, failed, EventType.TICKET_CREATED)[0]
    traced = [error for error in result.recent_errors if error.ticket_code == failed.public_code]
    assert traced[0].reason == "timeout"
    assert traced[0].correlation_id == str(created.correlation_id)


def test_sin_llamadas_no_hay_latencias_ni_tasas_inventadas(db: Session) -> None:
    result = ai_metrics_service.metrics(db)

    assert result.fallback_rate is None and result.latency_p95_ms is None
    assert result.success_rate is None
    assert (result.requests, result.total_tokens, result.recent_errors) == (0, 0, ())
    assert ai_metrics_service.comparison(db) == []


def test_comparacion_cuenta_lo_que_el_administrador_cambio(db: Session, actors: Actors) -> None:
    for category in (Category.REDES, Category.HARDWARE):
        ticket = classify(db, actors, FakeGeminiClient(parsed=OUTPUT))
        classification_service.validate_classification(
            db,
            ticket,
            actors.admin,
            category=category,
            impact=Impact.INDIVIDUAL,
            urgency=Urgency.MEDIA,
        )
    classify(db, actors, FakeGeminiClient(parsed=OUTPUT))

    [gemini] = ai_metrics_service.comparison(db)

    assert (gemini.provider, gemini.classifications) == ("gemini", 3)
    assert (gemini.reviewed, gemini.corrected) == (2, 1)


def test_con_filtro_las_cifras_de_la_ia_solo_cuentan_esos_tickets(
    db: Session, actors: Actors
) -> None:
    kept = classify(db, actors, UsageClient(parsed=OUTPUT, model="gemini-falso-3"))
    classify(db, actors, UsageClient(parsed=OUTPUT, model="gemini-falso-3"))
    dropped = classify(db, actors, FakeGeminiClient(error=openai_timeout()))
    only_kept = [Ticket.id == kept.id]

    every = ai_metrics_service.metrics(db)
    filtered = ai_metrics_service.metrics(db, only_kept)
    by_provider = repository.count_classifications_by_provider(db, only_kept)

    assert (every.classifications, every.fallbacks, every.measured_calls) == (2, 1, 3)
    assert (filtered.classifications, filtered.fallbacks, filtered.measured_calls) == (1, 0, 1)
    assert filtered.total_tokens == 130 and filtered.recent_errors == ()
    assert sum(by_provider.values()) == 1
    assert repository.count_failed_notifications(db, [Ticket.id == dropped.id]) == 0
    # Pasar el conteo ya hecho da lo mismo que dejar que lo calcule
    assert ai_metrics_service.metrics(db, only_kept, by_provider) == filtered
