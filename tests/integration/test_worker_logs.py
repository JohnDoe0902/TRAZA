"""RNF-05: lo que registra el worker lleva el ticket y el correlation_id del trabajo."""

import json
import logging
from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from backend.core import monitoring
from backend.core.logging import JsonFormatter
from backend.integrations.gemini_provider import GeminiProvider
from backend.models.enums import EventType, JobType
from backend.workers.process_outbox import HANDLERS, drain
from tests.helpers import (
    Actors,
    FakeGeminiClient,
    events_of,
    fake_providers,
    new_ticket,
    openai_quota_error,
)


class Capture(logging.Handler):
    """Formatea al momento de emitir, que es cuando el contexto está puesto."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.lines: list[dict[str, object]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(json.loads(self.format(record)))


@pytest.fixture
def lines() -> Iterator[list[dict[str, object]]]:
    logger = logging.getLogger("traza")
    handler, level = Capture(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield handler.lines
    logger.removeHandler(handler)
    logger.setLevel(level)


def test_rnf05_la_caida_de_la_ia_se_puede_rastrear(
    db: Session, actors: Actors, lines: list[dict[str, object]]
) -> None:
    ticket = new_ticket(db, actors.requester)
    client = FakeGeminiClient(error=openai_quota_error())

    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))

    [warning] = [line for line in lines if line["logger"] == "traza.classification"]
    created = events_of(db, ticket, EventType.TICKET_CREATED)[0]
    assert warning["ticket_code"] == ticket.public_code
    assert warning["correlation_id"] == str(created.correlation_id)
    assert "RateLimitError" in warning["message"]
    # Ni el título ni la descripción del ticket aparecen en los logs
    written = json.dumps(lines, ensure_ascii=False)
    assert ticket.title not in written and ticket.description not in written


def test_c10_un_trabajo_que_falla_se_avisa_a_sentry(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    reported: list[Exception] = []
    monkeypatch.setattr(monitoring, "report_error", reported.append)

    def broken(*_: object) -> None:
        raise RuntimeError("fallo de prueba")

    monkeypatch.setitem(HANDLERS, JobType.CLASSIFY_TICKET, broken)
    new_ticket(db, actors.requester)

    drain(db, providers=fake_providers())

    assert [type(error) for error in reported] == [RuntimeError]
