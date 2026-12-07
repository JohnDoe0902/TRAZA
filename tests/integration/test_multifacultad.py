"""A-8: multifacultad y superadministrador (CP-25)."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import BusinessRuleViolation, NotAuthorized
from backend.models import Ticket, TicketEvent, Unit, User
from backend.models.enums import EventType, Role
from backend.services import (
    assignment_service,
    notification_service,
    simulator_service,
    ticket_service,
)
from tests.helpers import Actors, new_ticket

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]


@dataclass
class OtherUnit:
    unit: Unit
    admin: User
    technician: User
    requester: User


@pytest.fixture
def fcf(db: Session, make_user: MakeUser) -> OtherUnit:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()
    return OtherUnit(
        unit=unit,
        admin=make_user(Role.ADMIN, unit=unit, full_name="Admin FCF"),
        technician=make_user(Role.TECHNICIAN, unit=unit, full_name="Técnico FCF"),
        requester=make_user(Role.REQUESTER, unit=unit, full_name="Solicitante FCF"),
    )


@pytest.fixture
def superadmin(make_user: MakeUser) -> User:
    return make_user(Role.SUPERADMIN, full_name="Superadmin")


def _tickets_of(db: Session, unit_id: int) -> int:
    return len(db.scalars(select(Ticket.id).where(Ticket.unit_id == unit_id)).all())


def test_cp25_aislamiento_entre_facultades(
    db: Session, actors: Actors, fcf: OtherUnit, login: Login
) -> None:
    fisi_ticket = new_ticket(db, actors.requester, title="Proyector del aula 201 apagado")
    fisi_ticket.escalated_at = utcnow()  # para que aparezca en las alertas del panel
    fcf_ticket = new_ticket(db, fcf.requester, title="Osciloscopio del laboratorio apagado")
    db.flush()
    client = login(fcf.admin)

    # El detalle ajeno da 403 por web y por API, y queda registrado
    assert client.get(f"/tickets/{fisi_ticket.public_code}").status_code == 403
    assert client.get(f"/api/tickets/{fisi_ticket.public_code}").status_code == 403
    denied = db.scalars(
        select(TicketEvent).where(
            TicketEvent.ticket_id == fisi_ticket.id,
            TicketEvent.event_type == EventType.ACCESS_DENIED,
        )
    ).all()
    assert [event.actor_id for event in denied] == [fcf.admin.id, fcf.admin.id]

    # Tampoco puede actuar sobre él
    response = client.post(
        f"/api/tickets/{fisi_ticket.public_code}/assign",
        json={"technician_id": fcf.technician.id},
    )
    assert response.status_code == 403

    # No aparece en ningún listado, ni en la exportación
    for url in ("/tickets", "/admin", "/admin/exportar.csv"):
        page = client.get(url)
        assert page.status_code == 200, url
        assert fisi_ticket.public_code not in page.text, url
        assert fcf_ticket.public_code in page.text, url
    codes = [t["public_code"] for t in client.get("/api/tickets").json()]
    assert codes == [fcf_ticket.public_code]

    # Las métricas y las alertas del panel solo cuentan lo suyo
    metrics = client.get("/api/dashboard/metrics").json()
    assert metrics["total_tickets"] == _tickets_of(db, fcf.unit.id) == 1
    panel = client.get("/monitoreo/panel")
    assert panel.status_code == 200
    assert fisi_ticket.public_code not in panel.text

    fisi_admin = login(actors.admin)
    fisi_metrics = fisi_admin.get("/api/dashboard/metrics").json()
    assert fisi_metrics["total_tickets"] == _tickets_of(db, fisi_ticket.unit_id) == 1
    assert fisi_ticket.public_code in fisi_admin.get("/monitoreo/panel").text


def test_el_superadmin_ve_y_administra_todas_las_facultades(
    db: Session, actors: Actors, fcf: OtherUnit, superadmin: User, login: Login
) -> None:
    fisi_ticket = new_ticket(db, actors.requester)
    fcf_ticket = new_ticket(db, fcf.requester)
    client = login(superadmin)

    for ticket in (fisi_ticket, fcf_ticket):
        assert client.get(f"/tickets/{ticket.public_code}").status_code == 200
    inbox = client.get("/admin").text
    assert fisi_ticket.public_code in inbox
    assert fcf_ticket.public_code in inbox
    assert "FCF" in inbox  # la columna Facultad solo la ve el superadmin
    assert client.get("/api/dashboard/metrics").json()["total_tickets"] == 2

    response = client.post(
        f"/api/tickets/{fcf_ticket.public_code}/assign",
        json={"technician_id": fcf.technician.id},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ASIGNADO"


def test_el_tecnico_no_ve_tickets_de_otra_facultad(
    db: Session, actors: Actors, fcf: OtherUnit
) -> None:
    fisi_ticket = new_ticket(db, actors.requester)

    assert ticket_service.list_tickets_for_user(db, fcf.technician) == []
    with pytest.raises(NotAuthorized):
        ticket_service.get_ticket_for_user(db, fcf.technician, fisi_ticket.public_code)


def test_la_asignacion_automatica_elige_un_tecnico_de_la_facultad(
    db: Session, actors: Actors, fcf: OtherUnit
) -> None:
    # El técnico de la FISI no tiene carga y tiene un id menor: aun así no debe ser elegido
    ticket = new_ticket(db, fcf.requester)

    chosen = assignment_service.auto_assign(db, ticket.id, uuid.uuid4())

    assert chosen is not None
    assert chosen.id == fcf.technician.id


def test_sin_tecnicos_en_la_facultad_no_se_asigna(
    db: Session, actors: Actors, make_user: MakeUser
) -> None:
    unit = Unit(code="FQIQ", name="Facultad de Química")
    db.add(unit)
    db.flush()
    ticket = new_ticket(db, make_user(Role.REQUESTER, unit=unit))

    assert assignment_service.auto_assign(db, ticket.id, uuid.uuid4()) is None
    assert ticket.assigned_technician_id is None


def test_la_asignacion_manual_rechaza_un_tecnico_de_otra_facultad(
    db: Session, actors: Actors, fcf: OtherUnit
) -> None:
    ticket = new_ticket(db, actors.requester)

    with pytest.raises(BusinessRuleViolation, match="otra facultad"):
        assignment_service.assign_ticket(db, ticket, actors.admin, fcf.technician.id)


def test_el_detalle_solo_ofrece_tecnicos_de_la_facultad(
    db: Session, actors: Actors, fcf: OtherUnit, login: Login
) -> None:
    ticket = new_ticket(db, actors.requester)

    page = login(actors.admin).get(f"/tickets/{ticket.public_code}").text

    assert actors.technician.full_name in page
    assert fcf.technician.full_name not in page


def test_los_avisos_van_a_los_admins_de_la_facultad(
    db: Session, actors: Actors, fcf: OtherUnit, superadmin: User
) -> None:
    ticket = new_ticket(db, fcf.requester)

    assert list(notification_service.admins_to_alert(db, ticket)) == [fcf.admin]


def test_sin_admins_en_la_facultad_los_avisos_van_al_superadmin(
    db: Session, actors: Actors, fcf: OtherUnit, superadmin: User
) -> None:
    ticket = new_ticket(db, fcf.requester)
    fcf.admin.is_active = False
    db.flush()

    assert list(notification_service.admins_to_alert(db, ticket)) == [superadmin]


def test_el_simulador_no_muestra_chats_de_otra_facultad(
    db: Session, actors: Actors, fcf: OtherUnit
) -> None:
    with pytest.raises(NotAuthorized, match="otra facultad"):
        simulator_service.ensure_can_view_chat(fcf.admin, actors.requester)
    simulator_service.ensure_can_view_chat(actors.admin, actors.requester)
