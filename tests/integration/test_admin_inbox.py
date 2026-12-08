"""A-4 · Bandeja del administrador: filtros, orden por urgencia y reasignación."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import NotAuthorized
from backend.models import Ticket, User
from backend.models.enums import (
    Category,
    ConfirmationAnswer,
    EventType,
    Priority,
    Role,
    TicketStatus,
)
from backend.repositories.ticket_repository import InboxFilters
from backend.services import ticket_service
from tests.helpers import (
    Actors,
    answer,
    assigned_ticket,
    events_of,
    new_ticket,
    pending_confirmation_ticket,
)

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]


def _set(db: Session, ticket: Ticket, **values: object) -> Ticket:
    for name, value in values.items():
        setattr(ticket, name, value)
    db.flush()
    return ticket


def _row(ticket: Ticket) -> str:
    """El código como aparece en la tabla (evita confundir TRZ-0001 con TRZ-00012)."""
    return f">{ticket.public_code}<"


def test_bandeja_solo_para_el_admin(
    db: Session, actors: Actors, client: TestClient, login: Login
) -> None:
    assert login(actors.requester).get("/admin").status_code == 403
    assert login(actors.technician).get("/admin").status_code == 403
    anonymous = client.get("/admin", follow_redirects=False)
    assert anonymous.status_code == 303
    assert anonymous.headers["location"] == "/login?siguiente=%2Fadmin"
    with pytest.raises(NotAuthorized):
        ticket_service.admin_inbox(db, actors.technician, InboxFilters())


def test_bandeja_muestra_los_tickets_de_todos(
    db: Session, actors: Actors, make_user: MakeUser, login: Login
) -> None:
    other = make_user(Role.REQUESTER, full_name="Otra Solicitante")
    mine = new_ticket(db, actors.requester)
    theirs = new_ticket(db, other)

    page = login(actors.admin).get("/admin").text

    assert _row(mine) in page and _row(theirs) in page
    assert actors.requester.full_name in page and "Otra Solicitante" in page


def test_enlace_bandeja_solo_en_el_menu_del_admin(actors: Actors, login: Login) -> None:
    assert 'href="/admin"' in login(actors.admin).get("/tickets").text
    assert 'href="/admin"' not in login(actors.technician).get("/tickets").text


@pytest.fixture
def variety(db: Session, actors: Actors) -> dict[str, Ticket]:
    """Tickets con propiedades distintas para probar cada filtro."""
    now = utcnow()
    return {
        "unassigned_redes": _set(
            db,
            new_ticket(db, actors.requester),
            category=Category.REDES,
            priority=Priority.CRITICA,
        ),
        "assigned_hardware": _set(
            db,
            assigned_ticket(db, actors, title="Impresora sin tinta"),
            category=Category.HARDWARE,
            priority=Priority.BAJA,
        ),
        "escalated": _set(
            db,
            new_ticket(db, actors.requester, title="Problema que vuelve"),
            category=Category.SOFTWARE,
            priority=Priority.MEDIA,
            escalated_at=now,
        ),
        "overdue": _set(
            db,
            new_ticket(db, actors.requester, title="Plazo vencido"),
            category=Category.ACCESOS,
            priority=Priority.ALTA,
            sla_breached_at=now,
        ),
        "review": _set(
            db,
            new_ticket(db, actors.requester, title="Correo sospechoso"),
            category=Category.SEGURIDAD,
            priority=Priority.ALTA,
            review_required=True,
        ),
    }


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"estado": "ASIGNADO"}, {"assigned_hardware"}),
        ({"prioridad": "CRITICA"}, {"unassigned_redes"}),
        ({"categoria": "HARDWARE"}, {"assigned_hardware"}),
        ({"escalados": "1"}, {"escalated"}),
        ({"vencidos": "1"}, {"overdue"}),
        ({"revision": "1"}, {"review"}),
        ({"prioridad": "ALTA", "revision": "1"}, {"review"}),  # los filtros se combinan
    ],
)
def test_filtros_de_la_bandeja(
    actors: Actors,
    login: Login,
    variety: dict[str, Ticket],
    params: dict[str, str],
    expected: set[str],
) -> None:
    page = login(actors.admin).get("/admin", params=params).text

    shown = {name for name, ticket in variety.items() if _row(ticket) in page}
    assert shown == expected


def test_filtro_por_tecnico_y_sin_asignar(
    actors: Actors, login: Login, variety: dict[str, Ticket]
) -> None:
    admin = login(actors.admin)

    by_technician = admin.get("/admin", params={"tecnico": actors.technician.id}).text
    unassigned = admin.get("/admin", params={"tecnico": "sin"}).text

    assert _row(variety["assigned_hardware"]) in by_technician
    assert _row(variety["unassigned_redes"]) not in by_technician
    assert _row(variety["unassigned_redes"]) in unassigned
    assert _row(variety["assigned_hardware"]) not in unassigned


def test_filtros_invalidos_se_ignoran(
    actors: Actors, login: Login, variety: dict[str, Ticket]
) -> None:
    params = {"estado": "INVENTADO", "prioridad": "x", "categoria": "y", "tecnico": "abc"}
    response = login(actors.admin).get("/admin", params=params)

    assert response.status_code == 200
    assert all(_row(ticket) in response.text for ticket in variety.values())


def test_marcas_de_escalado_vencido_y_revision(
    actors: Actors, login: Login, variety: dict[str, Ticket]
) -> None:
    page = login(actors.admin).get("/admin").text

    assert ">Escalado<" in page
    assert ">Plazo vencido<" in page
    assert ">Revisión<" in page


def test_orden_lo_urgente_primero(db: Session, actors: Actors, login: Login) -> None:
    now = utcnow()
    low = _set(db, new_ticket(db, actors.requester), priority=Priority.BAJA)
    critical = _set(db, new_ticket(db, actors.requester), priority=Priority.CRITICA)
    overdue = _set(
        db, new_ticket(db, actors.requester), priority=Priority.BAJA, sla_breached_at=now
    )
    escalated = _set(db, new_ticket(db, actors.requester), priority=Priority.BAJA, escalated_at=now)
    closed = pending_confirmation_ticket(db, actors)
    answer(db, closed, actors.requester, ConfirmationAnswer.YES)
    _set(db, closed, escalated_at=now, priority=Priority.CRITICA)

    page = login(actors.admin).get("/admin").text
    positions = [page.index(_row(t)) for t in (escalated, overdue, critical, low, closed)]

    # Abiertos antes que cerrados; escalados, luego vencidos, luego por prioridad
    assert positions == sorted(positions)


def test_reasignar_desde_la_bandeja_vuelve_con_los_filtros(
    db: Session, actors: Actors, login: Login
) -> None:
    ticket = assigned_ticket(db, actors)
    admin = login(actors.admin)
    assert f'id="asignar-{ticket.id}"' in admin.get("/admin").text

    response = admin.post(
        f"/tickets/{ticket.public_code}/asignar",
        data={
            "technician_id": actors.other_technician.id,
            "reason": "Cambio de turno",
            "version": ticket.version,
            "volver": "/admin?estado=ASIGNADO",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/admin?estado=ASIGNADO"
    db.refresh(ticket)
    assert ticket.assigned_technician_id == actors.other_technician.id
    assert events_of(db, ticket, EventType.TICKET_ASSIGNED)[-1].safe_details_json["reason"] == (
        "Cambio de turno"
    )
    page = admin.get("/admin?estado=ASIGNADO").text
    assert f"Técnico asignado en {ticket.public_code}." in page


def test_reasignar_sin_motivo_avisa_y_no_cambia(db: Session, actors: Actors, login: Login) -> None:
    ticket = assigned_ticket(db, actors)
    admin = login(actors.admin)

    response = admin.post(
        f"/tickets/{ticket.public_code}/asignar",
        data={
            "technician_id": actors.other_technician.id,
            "reason": "",
            "version": ticket.version,
            "volver": "/admin",
        },
    )

    assert f"{ticket.public_code}: Este cambio requiere un motivo." in response.text
    db.refresh(ticket)
    assert ticket.assigned_technician_id == actors.technician.id


@pytest.mark.parametrize(
    "volver", ["https://otro-sitio.example/admin", "//otro-sitio.example/admin", "/tickets"]
)
def test_volver_solo_a_la_bandeja(db: Session, actors: Actors, login: Login, volver: str) -> None:
    ticket = new_ticket(db, actors.requester)

    response = login(actors.admin).post(
        f"/tickets/{ticket.public_code}/asignar",
        data={"technician_id": actors.technician.id, "version": ticket.version, "volver": volver},
        follow_redirects=False,
    )

    assert response.headers["location"] == f"/tickets/{ticket.public_code}"


def test_ticket_cerrado_no_ofrece_reasignar(db: Session, actors: Actors, login: Login) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, ConfirmationAnswer.YES)
    assert ticket.status == TicketStatus.CERRADO

    page = login(actors.admin).get("/admin").text

    assert _row(ticket) in page
    assert f'id="asignar-{ticket.id}"' not in page
