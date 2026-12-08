"""A-10: aulas de cada facultad y su QR para registrar solicitudes."""

from collections.abc import Callable
from urllib.parse import urlencode

import pytest
import segno
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.models import Room, Ticket, TicketEvent, Unit, User
from backend.models.enums import EventType, Role
from backend.repositories import unit_repository
from backend.services import room_service
from tests.helpers import TEST_PASSWORD, Actors

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]

ROOMS = "/admin/aulas"


@pytest.fixture
def fisi(db: Session) -> Unit:
    return unit_repository.get_default(db)


@pytest.fixture
def fcf(db: Session) -> Unit:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()
    return unit


@pytest.fixture
def lab3(db: Session, fisi: Unit) -> Room:
    room = Room(unit_id=fisi.id, code="LAB-3", name="Laboratorio 3 (pabellón nuevo)")
    db.add(room)
    db.flush()
    return room


@pytest.fixture
def base_url(monkeypatch: pytest.MonkeyPatch) -> str:
    url = "https://traza.ejemplo.test"
    monkeypatch.setattr(get_settings(), "public_base_url", url)
    return url


def _qr_path(unit_code: str, room_code: str) -> str:
    return f"/tickets/nuevo?{urlencode({'facultad': unit_code, 'aula': room_code})}"


def _rooms_of(db: Session, unit: Unit) -> list[str]:
    return list(db.scalars(select(Room.code).where(Room.unit_id == unit.id)).all())


# --- El QR ---


def test_a10_qr_apunta_al_formulario_con_el_aula(
    db: Session, actors: Actors, lab3: Room, base_url: str, login: Login
) -> None:
    db.refresh(lab3)
    url = room_service.qr_url(lab3)
    assert url == f"{base_url}/tickets/nuevo?facultad=FISI&aula=LAB-3"

    # El SVG es el QR de ese enlace, hecho localmente
    svg = room_service.qr_svg(url)
    assert svg.startswith("<svg")
    assert svg == segno.make(url, error="m").svg_inline(dark="#212529", border=2, omitsize=True)

    page = login(actors.admin).get(f"{ROOMS}/imprimir")
    assert page.status_code == 200
    assert url.replace("&", "&amp;") in page.text
    assert "Laboratorio 3 (pabellón nuevo)" in page.text
    assert page.text.count("<svg") == 1


def test_a10_url_publica_se_normaliza() -> None:
    from backend.core.config import Settings

    settings = Settings(public_base_url=" https://traza-fisi.duckdns.org/ ")
    assert settings.public_base_url == "https://traza-fisi.duckdns.org"
    with pytest.raises(ValueError, match="http"):
        Settings(public_base_url="traza-fisi.duckdns.org")


# --- El formulario que abre el QR ---


def test_a10_formulario_desde_qr_trae_el_aula(actors: Actors, lab3: Room, login: Login) -> None:
    page = login(actors.requester).get(_qr_path("fisi", "lab-3"))  # sin importar mayúsculas
    assert page.status_code == 200
    assert 'value="Laboratorio 3 (pabellón nuevo)"' in page.text
    assert 'name="aula" value="LAB-3"' in page.text
    assert 'name="facultad" value="FISI"' in page.text
    assert "La atenderá el soporte de esa facultad" in page.text


def test_a10_qr_de_aula_inexistente_avisa(actors: Actors, login: Login) -> None:
    page = login(actors.requester).get(_qr_path("FISI", "NO-EXISTE"))
    assert page.status_code == 200
    assert "No encontramos el aula de ese código QR" in page.text
    assert 'name="aula"' not in page.text


def test_a10_sin_sesion_el_qr_lleva_al_login_y_vuelve(
    client: TestClient, actors: Actors, lab3: Room
) -> None:
    qr_path = _qr_path("FISI", "LAB-3")
    response = client.get(qr_path, follow_redirects=False)
    assert response.status_code == 303
    login_url = response.headers["location"]
    assert login_url == f"/login?{urlencode({'siguiente': qr_path})}"

    # El login guarda a dónde volver y, al entrar, regresa al formulario del aula
    login_page = client.get(login_url)
    assert 'name="siguiente"' in login_page.text
    response = client.post(
        "/login",
        data={"email": actors.requester.email, "password": TEST_PASSWORD, "siguiente": qr_path},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == qr_path


@pytest.mark.parametrize(
    "siguiente", ["//sitio-malo.test", "/\\sitio-malo.test", "https://sitio-malo.test", "/a\nb"]
)
def test_a10_login_no_redirige_fuera_del_sitio(
    client: TestClient, actors: Actors, siguiente: str
) -> None:
    response = client.post(
        "/login",
        data={"email": actors.requester.email, "password": TEST_PASSWORD, "siguiente": siguiente},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/tickets"


# --- El ticket registrado desde el QR ---


def test_a10_ticket_desde_qr_va_a_la_facultad_del_aula(
    db: Session, make_user: MakeUser, fcf: Unit, lab3: Room, login: Login
) -> None:
    # Un alumno de otra facultad reporta un problema en un aula de la FISI
    visitor = make_user(Role.REQUESTER, unit=fcf, full_name="Alumno FCF")
    response = login(visitor).post(
        "/tickets/nuevo",
        data={
            "title": "Proyector sin imagen",
            "description": "El proyector enciende pero no muestra nada desde esta mañana.",
            "location": "",
            "facultad": "FISI",
            "aula": "LAB-3",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    ticket = db.scalars(select(Ticket).where(Ticket.requester_id == visitor.id)).one()
    assert ticket.unit_id == lab3.unit_id
    assert ticket.location == "Laboratorio 3 (pabellón nuevo)"
    created = db.scalars(
        select(TicketEvent).where(
            TicketEvent.ticket_id == ticket.id,
            TicketEvent.event_type == EventType.TICKET_CREATED,
        )
    ).one()
    assert created.safe_details_json["room_code"] == "LAB-3"
    assert created.safe_details_json["room_unit_id"] == lab3.unit_id

    # El solicitante sigue viendo su ticket, y la bitácora dice de dónde vino
    detail = login(visitor).get(response.headers["location"])
    assert detail.status_code == 200
    assert "Desde el QR del aula LAB-3" in detail.text


def test_a10_ticket_sin_qr_va_a_la_facultad_del_solicitante(
    db: Session, make_user: MakeUser, fcf: Unit, login: Login
) -> None:
    requester = make_user(Role.REQUESTER, unit=fcf)
    response = login(requester).post(
        "/tickets/nuevo",
        data={
            "title": "Wifi caído",
            "description": "No hay conexión en todo el segundo piso.",
            "location": "Segundo piso",
            "facultad": "FISI",
            "aula": "BORRADA",  # el aula se borró mientras llenaba el formulario
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    ticket = db.scalars(select(Ticket).where(Ticket.requester_id == requester.id)).one()
    assert ticket.unit_id == fcf.id
    assert ticket.location == "Segundo piso"


# --- Gestión de aulas ---


def test_a10_admin_crea_renombra_y_borra_aulas_de_su_facultad(
    db: Session, actors: Actors, fisi: Unit, login: Login
) -> None:
    client = login(actors.admin)
    response = client.post(
        ROOMS, data={"code": " lab-7 ", "name": "Laboratorio 7"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert _rooms_of(db, fisi) == ["LAB-7"]
    room = db.scalars(select(Room).where(Room.unit_id == fisi.id)).one()

    # Código repetido: se rechaza y no se duplica
    response = client.post(ROOMS, data={"code": "LAB-7", "name": "Otro nombre"})
    assert response.status_code == 422
    assert "Ya existe un aula con el código LAB-7" in response.text
    assert _rooms_of(db, fisi) == ["LAB-7"]

    # Código con caracteres no válidos
    assert client.post(ROOMS, data={"code": "LAB 7?", "name": "Lab"}).status_code == 422

    response = client.post(
        f"{ROOMS}/{room.id}/renombrar", data={"name": "Laboratorio 7 (2.º piso)"}
    )
    assert response.status_code == 200
    db.refresh(room)
    assert room.name == "Laboratorio 7 (2.º piso)"

    response = client.post(f"{ROOMS}/{room.id}/eliminar")
    assert response.status_code == 200
    assert "Su QR ya no sirve" in response.text
    assert _rooms_of(db, fisi) == []


def test_a10_admin_no_toca_aulas_de_otra_facultad(
    db: Session, make_user: MakeUser, fcf: Unit, lab3: Room, login: Login
) -> None:
    client = login(make_user(Role.ADMIN, unit=fcf))
    page = client.get(ROOMS)
    assert page.status_code == 200
    assert "pabellón nuevo" not in page.text
    assert "pabellón nuevo" not in client.get(f"{ROOMS}/imprimir").text

    assert client.post(f"{ROOMS}/{lab3.id}/renombrar", data={"name": "Mío"}).status_code == 403
    assert client.post(f"{ROOMS}/{lab3.id}/eliminar").status_code == 403
    db.refresh(lab3)
    assert lab3.name == "Laboratorio 3 (pabellón nuevo)"

    # Crea en su propia facultad aunque mande otra
    fisi_id = lab3.unit_id
    client.post(ROOMS, data={"code": "LAB-3", "name": "Lab FCF", "unit_id": str(fisi_id)})
    assert _rooms_of(db, fcf) == ["LAB-3"]


@pytest.mark.parametrize("role", [Role.TECHNICIAN, Role.REQUESTER])
def test_a10_solo_administradores_gestionan_aulas(
    db: Session, make_user: MakeUser, fisi: Unit, lab3: Room, login: Login, role: Role
) -> None:
    client = login(make_user(role))
    assert client.get(ROOMS).status_code == 403
    assert client.get(f"{ROOMS}/imprimir").status_code == 403
    assert client.post(ROOMS, data={"code": "LAB-9", "name": "Lab 9"}).status_code == 403
    assert client.post(f"{ROOMS}/{lab3.id}/eliminar").status_code == 403
    assert _rooms_of(db, fisi) == ["LAB-3"]


def test_a10_superadmin_elige_la_facultad_del_aula(
    db: Session, make_user: MakeUser, fisi: Unit, fcf: Unit, lab3: Room, login: Login
) -> None:
    client = login(make_user(Role.SUPERADMIN))
    page = client.get(ROOMS)
    assert "LAB-3" in page.text
    assert "Facultad de Ciencias Físicas" in page.text  # en el selector

    response = client.post(ROOMS, data={"code": "AUD-1", "name": "Auditorio"})
    assert response.status_code == 422
    assert "Elige la facultad del aula" in response.text

    response = client.post(
        ROOMS,
        data={"code": "AUD-1", "name": "Auditorio", "unit_id": str(fcf.id)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert _rooms_of(db, fcf) == ["AUD-1"]

    # Puede borrar aulas de cualquier facultad
    assert client.post(f"{ROOMS}/{lab3.id}/eliminar").status_code == 200
    assert _rooms_of(db, fisi) == []
