"""RNF-10 con Telegram: reintentos limitados y registrados ante un 429, un 500 y un timeout.

Va el cliente real de Telegram con un transporte falso que contesta como Telegram cuando
falla. Así se prueba todo el camino del worker sin salir a la red.
"""

import json
from collections.abc import Callable
from datetime import timedelta

import httpx2
import pytest
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.integrations.telegram_channel import TelegramChannel
from backend.integrations.telegram_client import TelegramClient
from backend.models.enums import (
    EventType,
    JobStatus,
    JobType,
    MessageType,
    NotificationStatus,
    TicketStatus,
)
from backend.workers.process_outbox import process_batch
from tests.helpers import Actors, events_of, fake_providers, jobs_of, new_ticket, notifications_of
from tests.telegram_fakes import use_telegram

TOKEN = "123:token-de-prueba"
REQUESTER_CHAT = 811_000_401
# Así empieza en Telegram el aviso A1 de solicitud registrada
A1_HEADER = "📥 <b>Solicitud registrada</b>"
Answer = Callable[[httpx2.Request], httpx2.Response]


def sends_of(requests: list[httpx2.Request], header: str) -> int:
    """Cuántas veces se le pidió a Telegram mandar el aviso que empieza así."""
    return sum(json.loads(request.content)["text"].startswith(header) for request in requests)


def too_many_requests(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(
        429,
        json={
            "ok": False,
            "error_code": 429,
            "description": "Too Many Requests: retry after 5",
            "parameters": {"retry_after": 5},
        },
    )


def server_error(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(
        500, json={"ok": False, "error_code": 500, "description": "Internal Server Error"}
    )


def no_answer(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("Telegram no respondió", request=request)


@pytest.mark.parametrize(
    ("answer", "trace"),
    [(too_many_requests, "429"), (server_error, "500"), (no_answer, "ReadTimeout")],
    ids=["429", "500", "timeout"],
)
def test_rnf10_reintentos_limitados_y_registrados(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch, answer: Answer, trace: str
) -> None:
    use_telegram(monkeypatch)
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    db.flush()
    requests: list[httpx2.Request] = []

    def telegram(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return answer(request)

    client = TelegramClient(TOKEN, http=httpx2.Client(transport=httpx2.MockTransport(telegram)))
    providers = fake_providers(notifier=TelegramChannel(client))
    ticket = new_ticket(db, actors.requester)
    a1 = next(n for n in notifications_of(db, ticket) if n.message_type == MessageType.A1)
    a1_job = next(
        job
        for job in jobs_of(db, ticket)
        if job.job_type == JobType.SEND_NOTIFICATION
        and job.payload_safe_json["notification_id"] == a1.id
    )
    start = utcnow()

    # Intento 1. Queda registrado y se programa otro en 1 minuto
    process_batch(db, providers=providers, now=start)
    db.refresh(a1_job)
    db.refresh(a1)
    assert (a1_job.status, a1_job.attempts) == (JobStatus.PENDING, 1)
    assert a1_job.next_run_at == start + timedelta(minutes=1)
    assert trace in a1_job.last_error
    assert TOKEN not in a1_job.last_error
    assert a1.status == NotificationStatus.RETRYING

    # Intentos 2 a 5 con esperas de 1 2 4 y 8 minutos. En el quinto se rinde
    when = start
    for wait in (1, 2, 4, 8):
        when += timedelta(minutes=wait)
        process_batch(db, providers=providers, now=when)
    db.refresh(a1_job)
    db.refresh(a1)
    assert (a1_job.status, a1_job.attempts) == (JobStatus.FAILED, 5)
    assert a1.status == NotificationStatus.FAILED
    failures = [
        event.safe_details_json["attempt"]
        for event in events_of(db, ticket, EventType.NOTIFICATION_FAILED)
        if event.safe_details_json["notification_id"] == a1.id
    ]
    assert failures == [1, 2, 3, 4, 5]
    alerts = events_of(db, ticket, EventType.ADMIN_ALERT)
    assert [e.safe_details_json["reason"] for e in alerts].count("job_failed") == 1

    # Pasado el límite no se le vuelve a pedir nada a Telegram por ese aviso
    assert sends_of(requests, A1_HEADER) == 5
    process_batch(db, providers=providers, now=when + timedelta(hours=1))
    assert sends_of(requests, A1_HEADER) == 5
    # La falla de mensajería no tocó el ticket
    db.refresh(ticket)
    assert ticket.status == TicketStatus.ASIGNADO
