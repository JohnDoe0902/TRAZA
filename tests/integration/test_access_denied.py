"""A-2 · CP-03 y RNF-11: cada acceso indebido a un ticket queda registrado (ACCESS_DENIED)."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.models import TicketEvent, User
from backend.models.enums import ActorType, EventType, Role, TicketStatus
from backend.services import audit_service
from tests.helpers import Actors, assigned_ticket, events_of, new_ticket

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]


def _denied(db: Session, ticket) -> list:  # noqa: ANN001
    return events_of(db, ticket, EventType.ACCESS_DENIED)


def test_cp03_acceso_ajeno_queda_registrado_sin_datos_del_ticket(
    db: Session, actors: Actors, make_user: MakeUser, login: Login
) -> None:
    ticket = new_ticket(db, actors.requester, title="Proyector del aula 105 apagado")
    intruder = make_user(Role.REQUESTER)
    version_before = ticket.version

    response = login(intruder).get(f"/api/tickets/{ticket.public_code}")

    assert response.status_code == 403
    (event,) = _denied(db, ticket)
    assert event.actor_type == ActorType.USER
    assert event.actor_id == intruder.id
    assert event.old_state is None and event.new_state is None
    assert event.created_at is not None
    # Solo quién lo intentó y su rol: nada del ticket ajeno
    assert event.safe_details_json == {"actor_role": "REQUESTER"}
    db.refresh(ticket)
    assert ticket.version == version_before  # el ticket no cambió
    assert ticket.status == TicketStatus.PENDIENTE


def test_cp03_tecnico_no_asignado_queda_registrado(
    db: Session, actors: Actors, login: Login
) -> None:
    ticket = assigned_ticket(db, actors)

    response = login(actors.other_technician).get(f"/api/tickets/{ticket.public_code}/events")

    assert response.status_code == 403
    (event,) = _denied(db, ticket)
    assert event.actor_id == actors.other_technician.id
    assert event.safe_details_json == {"actor_role": "TECHNICIAN"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/tickets/{code}"),  # detalle web
        ("post", "/tickets/{code}/iniciar"),  # acción web
        ("post", "/api/tickets/{code}/confirm"),  # acción de la API
    ],
)
def test_cp03_toda_ruta_con_codigo_registra_el_intento(
    db: Session, actors: Actors, make_user: MakeUser, login: Login, method: str, path: str
) -> None:
    ticket = new_ticket(db, actors.requester)
    client = login(make_user(Role.REQUESTER))
    url = path.format(code=ticket.public_code)

    response = client.get(url) if method == "get" else client.post(url, json={"answer": "YES"})

    assert response.status_code == 403
    assert len(_denied(db, ticket)) == 1


def test_cada_intento_queda_registrado(
    db: Session, actors: Actors, make_user: MakeUser, login: Login
) -> None:
    ticket = new_ticket(db, actors.requester)
    client = login(make_user(Role.REQUESTER))

    for _ in range(3):
        assert client.get(f"/api/tickets/{ticket.public_code}").status_code == 403

    assert len(_denied(db, ticket)) == 3


def test_acceso_permitido_no_registra_nada(db: Session, actors: Actors, login: Login) -> None:
    ticket = assigned_ticket(db, actors)

    for user in (actors.requester, actors.technician, actors.admin):
        assert login(user).get(f"/api/tickets/{ticket.public_code}").status_code == 200

    assert _denied(db, ticket) == []


def _all_denied(db: Session) -> int:
    query = select(func.count(TicketEvent.id)).where(
        TicketEvent.event_type == EventType.ACCESS_DENIED
    )
    return db.scalar(query) or 0


def test_ticket_inexistente_404_sin_evento(db: Session, actors: Actors, login: Login) -> None:
    before = _all_denied(db)

    response = login(actors.requester).get("/api/tickets/TRZ-999999")

    assert response.status_code == 404
    assert _all_denied(db) == before


def test_solo_el_admin_ve_el_intento_en_la_bitacora(
    db: Session, actors: Actors, make_user: MakeUser, login: Login
) -> None:
    ticket = new_ticket(db, actors.requester)
    intruder = make_user(Role.REQUESTER, full_name="Persona Intrusa")
    login(intruder).get(f"/api/tickets/{ticket.public_code}")
    owner, admin = login(actors.requester), login(actors.admin)
    url = f"/api/tickets/{ticket.public_code}/events"

    owner_types = [e["event_type"] for e in owner.get(url).json()]
    admin_types = [e["event_type"] for e in admin.get(url).json()]
    assert "ACCESS_DENIED" not in owner_types
    assert "ACCESS_DENIED" in admin_types
    # Lo mismo en la página de detalle: el dueño no ve el nombre de quien lo intentó
    owner_page = owner.get(f"/tickets/{ticket.public_code}").text
    admin_page = admin.get(f"/tickets/{ticket.public_code}").text
    assert "Acceso denegado" not in owner_page and "Persona Intrusa" not in owner_page
    assert "Acceso denegado" in admin_page and "Persona Intrusa" in admin_page
    assert "Un solicitante intentó ver este ticket sin permiso" in admin_page


def test_si_no_se_puede_registrar_igual_responde_403(
    db: Session,
    actors: Actors,
    make_user: MakeUser,
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket = new_ticket(db, actors.requester, title="Monitor del decanato")

    def failing_record_event(*args: object, **kwargs: object) -> None:
        raise SQLAlchemyError("falla simulada de la base")

    monkeypatch.setattr(audit_service, "record_event", failing_record_event)

    response = login(make_user(Role.REQUESTER)).get(f"/api/tickets/{ticket.public_code}")

    assert response.status_code == 403
    assert "Monitor del decanato" not in response.text
