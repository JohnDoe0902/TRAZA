"""A-5 · Cierre excepcional del administrador (sección 8.2) y exportar CSV (RF-22)."""

import csv
import io
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import BusinessRuleViolation, NotAuthorized
from backend.models import Confirmation, User
from backend.models.enums import (
    ConfirmationAnswer,
    EventType,
    Priority,
    TicketStatus,
)
from backend.services import ticket_service
from backend.services.confirmation_service import AnswerOutcome
from tests.helpers import (
    Actors,
    answer,
    assigned_ticket,
    event_types,
    events_of,
    in_progress_ticket,
    new_ticket,
    pending_confirmation_ticket,
)

Login = Callable[[User], TestClient]
REASON = "El solicitante dejó la facultad y no puede responder."


# --- Cierre excepcional -----------------------------------------------------------------------


def test_cierre_excepcional_con_motivo(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)

    ticket_service.close_by_admin(db, ticket, actors.admin, REASON)

    assert ticket.status == TicketStatus.CERRADO
    assert ticket.closed_at is not None
    (event,) = events_of(db, ticket, EventType.TICKET_CLOSED_BY_ADMIN)
    assert event.actor_id == actors.admin.id
    assert event.old_state == TicketStatus.PENDIENTE_CONFIRMACION
    assert event.new_state == TicketStatus.CERRADO
    assert event.safe_details_json["reason"] == REASON
    # Nunca se hace pasar por una confirmación del solicitante (regla 1)
    assert EventType.CONFIRMATION_ACCEPTED not in event_types(db, ticket)
    confirmations = db.scalars(select(Confirmation).where(Confirmation.ticket_id == ticket.id))
    assert confirmations.all() == []


@pytest.mark.parametrize("reason", ["", "   ", None])
def test_cierre_excepcional_sin_motivo_se_rechaza(
    db: Session, actors: Actors, reason: str | None
) -> None:
    ticket = pending_confirmation_ticket(db, actors)

    with pytest.raises(BusinessRuleViolation, match="motivo"):
        ticket_service.close_by_admin(db, ticket, actors.admin, reason)

    db.refresh(ticket)
    assert ticket.status == TicketStatus.PENDIENTE_CONFIRMACION
    assert events_of(db, ticket, EventType.TICKET_CLOSED_BY_ADMIN) == []


@pytest.mark.parametrize("state", ["pendiente", "asignado", "en_proceso"])
def test_cierre_excepcional_solo_en_pendiente_de_confirmacion(
    db: Session, actors: Actors, login: Login, state: str
) -> None:
    ticket = {
        "pendiente": lambda: new_ticket(db, actors.requester),
        "asignado": lambda: assigned_ticket(db, actors),
        "en_proceso": lambda: in_progress_ticket(db, actors),
    }[state]()

    response = login(actors.admin).post(
        f"/api/tickets/{ticket.public_code}/close", json={"reason": REASON}
    )

    assert response.status_code == 409
    db.refresh(ticket)
    assert ticket.status != TicketStatus.CERRADO


def test_solo_el_admin_cierra_excepcionalmente(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    # Ni siquiera el solicitante dueño: su cierre es respondiendo Sí, no con este camino
    for user in (actors.requester, actors.technician):
        with pytest.raises(NotAuthorized):
            ticket_service.close_by_admin(db, ticket, user, REASON)
    db.refresh(ticket)
    assert ticket.status == TicketStatus.PENDIENTE_CONFIRMACION


def test_api_cierre_excepcional(db: Session, actors: Actors, login: Login) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    url = f"/api/tickets/{ticket.public_code}/close"
    admin = login(actors.admin)

    assert login(actors.requester).post(url, json={"reason": REASON}).status_code == 403
    assert admin.post(url, json={"reason": ""}).status_code == 422
    stale = admin.post(url, json={"reason": REASON, "version": ticket.version - 1})
    assert stale.status_code == 409
    response = admin.post(url, json={"reason": REASON, "version": ticket.version})
    assert response.status_code == 200
    assert response.json()["status"] == "CERRADO"


def test_respuesta_tardia_tras_cierre_excepcional_se_ignora(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    ticket_service.close_by_admin(db, ticket, actors.admin, REASON)

    outcome = answer(db, ticket, actors.requester, ConfirmationAnswer.NO)

    assert outcome == AnswerOutcome.IGNORED
    assert ticket.status == TicketStatus.CERRADO
    assert ticket.reopen_count == 0


def test_web_cierre_excepcional(db: Session, actors: Actors, login: Login) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    url = f"/tickets/{ticket.public_code}"
    admin = login(actors.admin)

    admin_page = admin.get(url).text
    assert "Cierre excepcional" in admin_page
    # El admin no ve los botones de respuesta del solicitante
    assert "¿El problema quedó solucionado?" not in admin_page
    requester_page = login(actors.requester).get(url).text
    assert "Cierre excepcional" not in requester_page
    assert "¿El problema quedó solucionado?" in requester_page

    response = admin.post(f"{url}/cerrar", data={"reason": REASON, "version": ticket.version})

    assert "Ticket cerrado por el administrador." in response.text
    assert "Cierre excepcional del administrador" in response.text  # en la bitácora
    assert f"Motivo: {REASON}" in response.text
    db.refresh(ticket)
    assert ticket.status == TicketStatus.CERRADO


def test_web_cierre_sin_motivo_avisa(db: Session, actors: Actors, login: Login) -> None:
    ticket = pending_confirmation_ticket(db, actors)

    response = login(actors.admin).post(
        f"/tickets/{ticket.public_code}/cerrar", data={"reason": " ", "version": ticket.version}
    )

    assert "Este cambio requiere un motivo." in response.text
    db.refresh(ticket)
    assert ticket.status == TicketStatus.PENDIENTE_CONFIRMACION


# --- Exportar CSV -----------------------------------------------------------------------------


def _csv(response) -> list[dict[str, str]]:  # noqa: ANN001
    text = response.content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def test_rf22_exporta_los_tickets_filtrados(db: Session, actors: Actors, login: Login) -> None:
    critical = new_ticket(db, actors.requester)
    critical.priority = Priority.CRITICA
    low = new_ticket(db, actors.requester)
    low.priority = Priority.BAJA
    db.flush()

    response = login(actors.admin).get("/admin/exportar.csv", params={"prioridad": "CRITICA"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith("attachment; filename=")
    assert response.content.startswith(b"\xef\xbb\xbf")  # BOM para Excel
    codes = [row["codigo"] for row in _csv(response)]
    assert critical.public_code in codes
    assert low.public_code not in codes


def test_rf22_columnas_y_fechas(db: Session, actors: Actors, login: Login) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    ticket.escalated_at = utcnow()
    db.flush()

    rows = _csv(login(actors.admin).get("/admin/exportar.csv"))
    row = next(r for r in rows if r["codigo"] == ticket.public_code)

    assert row["estado"] == "PENDIENTE_CONFIRMACION"
    assert row["tecnico"] == actors.technician.full_name
    assert row["primera_atencion"] and row["escalado"]
    assert row["cerrado"] == ""


def test_rf22_sin_datos_personales_del_solicitante(
    db: Session, actors: Actors, login: Login
) -> None:
    ticket = new_ticket(
        db, actors.requester, description="Llámenme al 987654321, escribo desde mi oficina."
    )

    content = login(actors.admin).get("/admin/exportar.csv").content.decode("utf-8-sig")

    assert ticket.public_code in content
    assert actors.requester.full_name not in content
    assert actors.requester.email not in content
    assert "987654321" not in content  # la descripción no se exporta


def test_rf22_neutraliza_formulas_de_excel(db: Session, actors: Actors, login: Login) -> None:
    ticket = new_ticket(db, actors.requester, title='=HYPERLINK("http://x","clic")')

    rows = _csv(login(actors.admin).get("/admin/exportar.csv"))
    row = next(r for r in rows if r["codigo"] == ticket.public_code)

    assert row["titulo"].startswith("'=")


def test_rf22_solo_el_admin_exporta(actors: Actors, login: Login) -> None:
    for user in (actors.requester, actors.technician):
        assert login(user).get("/admin/exportar.csv").status_code == 403


def test_boton_exportar_conserva_los_filtros(actors: Actors, login: Login) -> None:
    page = login(actors.admin).get("/admin", params={"estado": "CERRADO"}).text
    assert 'href="/admin/exportar.csv?estado=CERRADO"' in page
