"""RNF-10 y D-90 con Telegram: qué fallas se reintentan y cuáles se dan por perdidas.

Va el cliente real de Telegram con un transporte falso que contesta como Telegram cuando
falla. Así se prueba todo el camino del worker sin salir a la red. Un 429, un 500, un timeout
o un 401 se reintentan hasta 5 veces. Un chat que no existe o un bot bloqueado fallan al
primer intento y el administrador recibe el A6.
"""

import itertools
import json
from collections.abc import Callable
from datetime import timedelta

import httpx2
import pytest
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.integrations.telegram_channel import TelegramChannel
from backend.integrations.telegram_client import TelegramClient
from backend.models import Notification, OutboxJob, Ticket
from backend.models.enums import (
    EventType,
    JobStatus,
    JobType,
    MessageType,
    NotificationStatus,
    TicketStatus,
)
from backend.workers.process_outbox import Providers, process_batch
from tests.helpers import Actors, events_of, fake_providers, jobs_of, new_ticket, notifications_of
from tests.telegram_fakes import use_telegram

TOKEN = "123:token-de-prueba"
REQUESTER_CHAT = 811_000_401
ADMIN_CHAT = 811_000_402
# Así empieza en Telegram el aviso A1 de solicitud registrada
A1_HEADER = "📥 <b>Solicitud registrada</b>"
Answer = Callable[[httpx2.Request], httpx2.Response]
_message_ids = itertools.count(1)


def sends_of(requests: list[httpx2.Request], header: str) -> int:
    """Cuántas veces se le pidió a Telegram mandar el aviso que empieza así."""
    return sum(json.loads(request.content)["text"].startswith(header) for request in requests)


def rejected(status: int, description: str) -> httpx2.Response:
    """Así contesta Telegram cuando rechaza un pedido."""
    return httpx2.Response(
        status, json={"ok": False, "error_code": status, "description": description}
    )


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
    return rejected(500, "Internal Server Error")


def no_answer(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("Telegram no respondió", request=request)


def bad_token(request: httpx2.Request) -> httpx2.Response:
    return rejected(401, "Unauthorized")


def rejects_requester(status: int, description: str) -> Answer:
    """Telegram rechaza el chat del solicitante y entrega lo que va al administrador."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        if json.loads(request.content)["chat_id"] == REQUESTER_CHAT:
            return rejected(status, description)
        return httpx2.Response(200, json={"ok": True, "result": {"message_id": next(_message_ids)}})

    return answer


def telegram_providers(answer: Answer) -> tuple[Providers, list[httpx2.Request]]:
    """Worker con el cliente real de Telegram. Cada pedido queda anotado."""
    requests: list[httpx2.Request] = []

    def telegram(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return answer(request)

    client = TelegramClient(TOKEN, http=httpx2.Client(transport=httpx2.MockTransport(telegram)))
    return fake_providers(notifier=TelegramChannel(client)), requests


def first_notice(db: Session, ticket: Ticket) -> tuple[Notification, OutboxJob]:
    """El aviso A1 del ticket y el trabajo que lo envía."""
    a1 = next(n for n in notifications_of(db, ticket) if n.message_type == MessageType.A1)
    job = next(
        job
        for job in jobs_of(db, ticket)
        if job.job_type == JobType.SEND_NOTIFICATION
        and job.payload_safe_json["notification_id"] == a1.id
    )
    return a1, job


def failed_attempts(db: Session, ticket: Ticket, notification: Notification) -> list[int]:
    """Los intentos fallidos del aviso según la bitácora."""
    return [
        event.safe_details_json["attempt"]
        for event in events_of(db, ticket, EventType.NOTIFICATION_FAILED)
        if event.safe_details_json["notification_id"] == notification.id
    ]


@pytest.mark.parametrize(
    ("answer", "trace"),
    [
        (too_many_requests, "429"),
        (server_error, "500"),
        (no_answer, "ReadTimeout"),
        (bad_token, "401"),
    ],
    ids=["429", "500", "timeout", "401"],
)
def test_rnf10_reintentos_limitados_y_registrados(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch, answer: Answer, trace: str
) -> None:
    use_telegram(monkeypatch)
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    db.flush()
    providers, requests = telegram_providers(answer)
    ticket = new_ticket(db, actors.requester)
    a1, a1_job = first_notice(db, ticket)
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
    assert failed_attempts(db, ticket, a1) == [1, 2, 3, 4, 5]
    alerts = events_of(db, ticket, EventType.ADMIN_ALERT)
    assert [e.safe_details_json["reason"] for e in alerts].count("job_failed") == 1

    # Pasado el límite no se le vuelve a pedir nada a Telegram por ese aviso
    assert sends_of(requests, A1_HEADER) == 5
    process_batch(db, providers=providers, now=when + timedelta(hours=1))
    assert sends_of(requests, A1_HEADER) == 5
    # La falla de mensajería no tocó el ticket
    db.refresh(ticket)
    assert ticket.status == TicketStatus.ASIGNADO


@pytest.mark.parametrize(
    ("status", "description"),
    [(400, "Bad Request: chat not found"), (403, "Forbidden: bot was blocked by the user")],
    ids=["400-chat-inexistente", "403-bot-bloqueado"],
)
def test_d90_chat_inexistente_o_bot_bloqueado_falla_al_primer_intento_con_a6(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch, status: int, description: str
) -> None:
    use_telegram(monkeypatch)
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    actors.admin.telegram_chat_id = ADMIN_CHAT
    db.flush()
    providers, requests = telegram_providers(rejects_requester(status, description))
    ticket = new_ticket(db, actors.requester)
    a1, a1_job = first_notice(db, ticket)
    start = utcnow()

    # Un solo intento y queda FAILED. No espera los 15 minutos de reintentos
    process_batch(db, providers=providers, now=start)
    db.refresh(a1_job)
    db.refresh(a1)
    assert (a1_job.status, a1_job.attempts) == (JobStatus.FAILED, 1)
    assert description in a1_job.last_error
    assert TOKEN not in a1_job.last_error
    assert a1.status == NotificationStatus.FAILED
    assert failed_attempts(db, ticket, a1) == [1]
    (alert,) = [
        event
        for event in events_of(db, ticket, EventType.ADMIN_ALERT)
        if event.safe_details_json["reason"] == "job_failed"
    ]
    assert alert.safe_details_json["permanent"] is True

    # El A6 sale al administrador en la siguiente vuelta del worker
    (a6,) = [n for n in notifications_of(db, ticket) if n.message_type == MessageType.A6]
    assert a6.recipient_user_id == actors.admin.id
    assert "Intento 1" in a6.body
    process_batch(db, providers=providers, now=start + timedelta(seconds=5))
    db.refresh(a6)
    assert a6.status == NotificationStatus.SENT
    assert ADMIN_CHAT in [json.loads(request.content)["chat_id"] for request in requests]

    # Ya pasaron todos los momentos de reintento y ese aviso no se volvió a pedir
    process_batch(db, providers=providers, now=start + timedelta(minutes=16))
    assert sends_of(requests, A1_HEADER) == 1
    db.refresh(ticket)
    assert ticket.status == TicketStatus.ASIGNADO


def test_d90_sin_telegram_vinculado_el_aviso_falla_al_primer_intento(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_telegram(monkeypatch)
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    db.flush()
    providers, requests = telegram_providers(server_error)
    ticket = new_ticket(db, actors.requester)
    a1, a1_job = first_notice(db, ticket)
    # Desvincula su Telegram entre el registro y el envío. Es el mismo caso que un chat
    # que no existe: no hay a quién mandarle el aviso
    actors.requester.telegram_chat_id = None
    db.flush()

    process_batch(db, providers=providers, now=utcnow())

    db.refresh(a1_job)
    db.refresh(a1)
    assert (a1_job.status, a1_job.attempts) == (JobStatus.FAILED, 1)
    assert a1.status == NotificationStatus.FAILED
    assert sends_of(requests, A1_HEADER) == 0
