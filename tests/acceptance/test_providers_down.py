"""Prueba de aceptación de RNF-03: la gestión de tickets no depende de la IA ni de Telegram.

Todo lo de afuera falla a la vez. Primero no hay worker. Cuando el worker vuelve la IA sigue sin
responder y Telegram tampoco. La solicitud se registra igual y espera en la cola. El worker la
clasifica con reglas y, por RN-04 (D-110), la deja esperando al administrador. Los avisos se
reintentan sin figurar como enviados y salen solos cuando Telegram vuelve. Al validar el
administrador la clasificación, el ticket se asigna. Nunca sale nada a la red.
"""

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.integrations.telegram_channel import TelegramChannel
from backend.models import User
from backend.models.enums import (
    ClassificationProvider,
    EventType,
    JobStatus,
    NotificationStatus,
    TicketStatus,
)
from backend.repositories import classification_repository, ticket_repository
from backend.workers.process_outbox import drain
from tests.helpers import (
    VALID_TICKET,
    Actors,
    FailingClassifier,
    event_types,
    events_of,
    fake_providers,
    jobs_of,
    notifications_of,
)
from tests.telegram_fakes import FakeTelegram, use_telegram

Login = Callable[[User], TestClient]

REQUESTER_CHAT = 811_000_301


def test_rnf03_con_la_ia_telegram_y_el_worker_caidos_el_ticket_no_se_pierde(
    db: Session,
    client: TestClient,
    actors: Actors,
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_telegram(monkeypatch)
    # El solicitante ya vinculó su Telegram. Ese paso lo prueba test_telegram_cycle
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    db.flush()
    telegram = FakeTelegram(fail_sends=True)
    ia = FailingClassifier(error=TimeoutError("la IA no respondió"))
    providers = fake_providers(classifier=ia, notifier=TelegramChannel(telegram))  # type: ignore[arg-type]

    # 1. Sin worker la solicitud se registra igual y queda esperando en la cola
    created = login(actors.requester).post("/api/tickets", json=VALID_TICKET)
    assert created.status_code == 201
    ticket = ticket_repository.get_by_code(db, created.json()["public_code"])
    assert ticket is not None
    assert (ticket.status, ticket.priority) == (TicketStatus.PENDIENTE, None)
    assert event_types(db, ticket)[0] == EventType.TICKET_CREATED
    waiting = jobs_of(db, ticket)
    assert waiting and {job.status for job in waiting} == {JobStatus.PENDING}
    # /health lo nota y Uptime Kuma avisaría al administrador
    health = client.get("/health").json()
    assert (health["status"], health["worker"]["status"]) == ("degraded", "never_seen")
    assert health["queue"]["pending"] == len(waiting)

    # 2. Vuelve el worker pero la IA y Telegram siguen caídos
    start = utcnow()
    drain(db, providers=providers, now=start)
    db.refresh(ticket)
    classification = classification_repository.latest_for_ticket(db, ticket.id)
    assert classification.provider == ClassificationProvider.RULES
    assert ticket.priority is not None
    # Lo clasificado por el respaldo espera la revisión del administrador (RN-04, D-110)
    assert ticket.review_required is True
    assert ticket.status == TicketStatus.PENDIENTE
    fallback = events_of(db, ticket, EventType.CLASSIFICATION_FALLBACK)
    assert [event.safe_details_json["reason"] for event in fallback] == ["timeout"]
    notifications = notifications_of(db, ticket)
    assert notifications
    assert {n.status for n in notifications} == {NotificationStatus.RETRYING}
    assert len(events_of(db, ticket, EventType.NOTIFICATION_FAILED)) == len(notifications)
    # Regla 9: sin respuesta de Telegram nada figura como enviado
    assert telegram.sent == []
    assert client.get("/health").json()["status"] == "ok"

    # 3. Telegram vuelve y en el primer reintento los avisos salen solos y una sola vez
    telegram.fail_sends = False
    drain(db, providers=providers, now=start + timedelta(minutes=1))
    assert {n.status for n in notifications_of(db, ticket)} == {NotificationStatus.SENT}
    assert [m.text.splitlines()[0] for m in telegram.sent] == ["📥 <b>Solicitud registrada</b>"]
    assert len(events_of(db, ticket, EventType.NOTIFICATION_SENT)) == len(notifications)

    # 4. El administrador valida la clasificación desde la bandeja y el ticket se asigna
    validated = login(actors.admin).post(
        f"/api/tickets/{ticket.public_code}/classification",
        json={
            "category": ticket.category,
            "impact": ticket.impact,
            "urgency": ticket.urgency,
        },
    )
    assert validated.status_code == 200, validated.text
    drain(db, providers=providers, now=start + timedelta(minutes=2))
    db.refresh(ticket)
    assert ticket.status == TicketStatus.ASIGNADO
    assert ticket.review_required is False
    assert {n.status for n in notifications_of(db, ticket)} == {NotificationStatus.SENT}
    assert [m.text.splitlines()[0] for m in telegram.sent] == [
        "📥 <b>Solicitud registrada</b>",
        "👨‍🔧 <b>Técnico asignado</b>",
    ]
    assert {m.chat_id for m in telegram.sent} == {REQUESTER_CHAT}
    # La IA se intentó una sola vez y no frenó nada. La cola quedó vacía
    assert ia.calls == 1
    assert client.get("/health").json()["queue"] == {"pending": 0, "failed": 0}
