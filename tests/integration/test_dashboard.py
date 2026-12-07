"""RF-18 y CP-17: las cifras del panel son las mismas que una consulta directa a la base."""

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.integrations.gemini_provider import GeminiProvider
from backend.models import User
from backend.models.enums import ConfirmationAnswer, EventType, TicketStatus
from backend.services import dashboard_service, ticket_service
from backend.workers.process_outbox import drain
from tests.helpers import (
    RESOLUTION_TEXT,
    Actors,
    FakeGeminiClient,
    answer,
    assigned_ticket,
    events_of,
    fake_providers,
    new_ticket,
    openai_quota_error,
    openai_timeout,
    pending_confirmation_ticket,
)

Login = Callable[[User], TestClient]
WORKER_ALERT = "El worker no responde: la cola no se está procesando"


def _dataset(db: Session, actors: Actors) -> None:
    """Uno cerrado con Sí, uno escalado, uno por confirmar, uno asignado y uno sin clasificar."""
    closed = pending_confirmation_ticket(db, actors)
    answer(db, closed, actors.requester, ConfirmationAnswer.YES)

    reopened = pending_confirmation_ticket(db, actors)
    answer(db, reopened, actors.requester, ConfirmationAnswer.NO)
    ticket_service.start_work(db, reopened, actors.technician)
    ticket_service.propose_resolution(db, reopened, actors.technician, RESOLUTION_TEXT)
    answer(db, reopened, actors.requester, ConfirmationAnswer.NO)
    assert events_of(db, reopened, EventType.TICKET_ESCALATED)

    pending_confirmation_ticket(db, actors)
    assigned_ticket(db, actors)
    drain(db, providers=fake_providers())
    new_ticket(db, actors.requester)


def _scalar(db: Session, sql: str) -> object:
    return db.execute(text(sql)).scalar()


def _grouped(db: Session, sql: str) -> dict[str, int]:
    return {key: total for key, total in db.execute(text(sql)).all()}


def test_cp17_metricas_iguales_a_consulta_directa(db: Session, actors: Actors) -> None:
    _dataset(db, actors)
    db.flush()

    result = dashboard_service.metrics(db)

    assert result.total_tickets == _scalar(db, "SELECT count(*) FROM tickets") == 5
    by_status = _grouped(db, "SELECT status, count(*) FROM tickets GROUP BY status")
    assert {k: v for k, v in result.tickets_by_status.items() if v} == by_status
    by_priority = _grouped(
        db,
        "SELECT coalesce(priority, 'SIN_CLASIFICAR'), count(*) FROM tickets GROUP BY 1",
    )
    assert {k: v for k, v in result.tickets_by_priority.items() if v} == by_priority
    by_category = _grouped(
        db,
        "SELECT coalesce(category, 'SIN_CLASIFICAR'), count(*) FROM tickets GROUP BY 1",
    )
    assert {k: v for k, v in result.tickets_by_category.items() if v} == by_category
    by_provider = _grouped(db, "SELECT provider, count(*) FROM classifications GROUP BY provider")
    assert {k: v for k, v in result.classifications_by_provider.items() if v} == by_provider

    assert result.pending_confirmation == 1
    assert result.escalated == 1
    assert result.escalated == _scalar(
        db, "SELECT count(*) FROM tickets WHERE escalated_at IS NOT NULL"
    )
    assert result.failed_notifications == _scalar(
        db, "SELECT count(*) FROM notifications WHERE status = 'FAILED'"
    )
    assert result.queued_jobs == _scalar(
        db, "SELECT count(*) FROM outbox_jobs WHERE status IN ('PENDING', 'RUNNING')"
    )
    # Pasaron por confirmación el cerrado, el reabierto y el que espera respuesta
    assert result.reopen_rate == pytest.approx(1 / 3, abs=0.0001)
    assert result.confirmed_closure_rate == 1.0
    seconds = _scalar(
        db,
        "SELECT avg(extract(epoch FROM first_response_at - created_at)) FROM tickets "
        "WHERE first_response_at IS NOT NULL",
    )
    assert result.avg_first_response_minutes == round(float(seconds) / 60, 1)


def test_el_cierre_del_administrador_no_cuenta_como_confirmado(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    ticket_service.close_by_admin(db, ticket, actors.admin, "El solicitante no responde.")
    assert ticket.status == TicketStatus.CERRADO

    result = dashboard_service.metrics(db)

    assert result.confirmed_closure_rate == 0.0
    assert result.avg_confirmed_closure_minutes is None


def test_sin_datos_no_inventa_tasas_ni_promedios(db: Session) -> None:
    result = dashboard_service.metrics(db)

    assert result.total_tickets == 0
    assert result.reopen_rate is None
    assert result.confirmed_closure_rate is None
    assert result.avg_first_response_minutes is None


def test_las_alertas_ignoran_los_tickets_cerrados(db: Session, actors: Actors) -> None:
    _dataset(db, actors)

    titles = {alert.title: alert for alert in dashboard_service.active_alerts(db)}

    escalated = titles["Tickets escalados por reaperturas"]
    assert escalated.count == 1 and len(escalated.ticket_codes) == 1
    # El drain del dataset dejó un latido reciente; cinco minutos después ya no vale
    assert WORKER_ALERT not in titles
    later = utcnow() + timedelta(minutes=5)
    assert WORKER_ALERT in [alert.title for alert in dashboard_service.active_alerts(db, later)]

    ticket = pending_confirmation_ticket(db, actors)
    ticket.review_required = True
    db.flush()
    answer(db, ticket, actors.requester, ConfirmationAnswer.YES)
    titles = [alert.title for alert in dashboard_service.active_alerts(db)]
    assert "Clasificaciones por revisar" not in titles


@pytest.mark.parametrize("path", ["/api/dashboard/metrics", "/monitoreo"])
def test_solo_el_administrador_ve_el_panel(
    actors: Actors, login: Login, client: TestClient, path: str
) -> None:
    assert login(actors.requester).get(path).status_code == 403
    assert login(actors.technician).get(path).status_code == 403
    assert login(actors.admin).get(path).status_code == 200
    anonymous = client.get(path, follow_redirects=False)
    assert anonymous.status_code == (401 if path.startswith("/api") else 303)


def test_api_y_pagina_muestran_los_datos(db: Session, actors: Actors, login: Login) -> None:
    _dataset(db, actors)
    admin = login(actors.admin)

    body = admin.get("/api/dashboard/metrics").json()
    page = admin.get("/monitoreo").text

    assert body["total_tickets"] == 5
    assert body["tickets_by_status"]["CERRADO"] == 1
    assert "Alertas activas" in page
    assert "Tickets escalados por reaperturas" in page
    assert 'href="/monitoreo"' in page


def test_el_enlace_de_monitoreo_es_solo_del_admin(actors: Actors, login: Login) -> None:
    assert 'href="/monitoreo"' not in login(actors.requester).get("/tickets").text


def test_c10_uso_respaldo_y_cuota_de_gemini(db: Session, actors: Actors, login: Login) -> None:
    admin = login(actors.admin)
    assert "Todavía no se ha usado Gemini." in admin.get("/monitoreo").text

    for error in (openai_quota_error(), openai_quota_error(), openai_timeout()):
        new_ticket(db, actors.requester)
        gemini = GeminiProvider(FakeGeminiClient(error=error), "gemini-falso")
        drain(db, providers=fake_providers(classifier=gemini))

    result = dashboard_service.metrics(db)
    page = admin.get("/monitoreo").text

    assert result.gemini_fallbacks == {"provider_error": 2, "timeout": 1}
    assert result.gemini_quota_errors == 2
    assert "Por cuota agotada" in page
    assert "3 (100%)" in page
