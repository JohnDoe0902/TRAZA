"""C-10: el panel por facultad. El superadmin elige una; el admin solo ve la suya (CP-25)."""

import csv
import io
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import Ticket, Unit, User
from backend.models.enums import Role
from backend.repositories import unit_repository
from tests.helpers import Actors, new_ticket

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]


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
def two_units(db: Session, actors: Actors, make_user: MakeUser, fcf: Unit) -> None:
    """Dos tickets en la FISI y uno en la FCF."""
    new_ticket(db, actors.requester)
    new_ticket(db, actors.requester)
    new_ticket(db, make_user(Role.REQUESTER, unit=fcf))


def tickets_of(db: Session, *units: Unit) -> int:
    query = select(func.count(Ticket.id)).where(Ticket.unit_id.in_([u.id for u in units]))
    return db.scalar(query) or 0


def csv_values(response) -> dict[tuple[str, str], str]:
    body = response.content.decode("utf-8-sig")
    return {(r["seccion"], r["indicador"]): r["valor"] for r in csv.DictReader(io.StringIO(body))}


def test_c10_superadmin_ve_todas_o_la_que_elige(
    db: Session, make_user: MakeUser, fisi: Unit, fcf: Unit, two_units: None, login: Login
) -> None:
    client = login(make_user(Role.SUPERADMIN))
    api = "/api/dashboard/metrics"

    assert client.get(api).json()["total_tickets"] == tickets_of(db, fisi, fcf)
    assert client.get(f"{api}?facultad={fisi.id}").json()["total_tickets"] == tickets_of(db, fisi)
    assert client.get(f"{api}?facultad={fcf.id}").json()["total_tickets"] == tickets_of(db, fcf)

    page = client.get(f"/monitoreo?facultad={fcf.id}")
    assert 'id="facultad"' in page.text
    assert f'<option value="{fcf.id}" selected>FCF</option>' in page.text
    assert "de FCF." in page.text
    assert f"/monitoreo/exportar.csv?facultad={fcf.id}" in page.text

    panel = client.get(f"/monitoreo/panel?facultad={fcf.id}")
    assert "de FCF." in panel.text

    values = csv_values(client.get(f"/monitoreo/exportar.csv?facultad={fcf.id}"))
    assert values[("filtro", "facultad")] == "FCF"
    assert values[("tickets", "total_tickets")] == str(tickets_of(db, fcf))
    assert csv_values(client.get("/monitoreo/exportar.csv"))[("filtro", "facultad")] == "todas"


def test_c10_admin_solo_ve_su_facultad_y_no_tiene_selector(
    db: Session, actors: Actors, fisi: Unit, fcf: Unit, two_units: None, login: Login
) -> None:
    client = login(actors.admin)
    assert client.get("/api/dashboard/metrics").json()["total_tickets"] == tickets_of(db, fisi)
    page = client.get("/monitoreo")
    assert 'id="facultad"' not in page.text
    assert "de FISI." in page.text
    assert csv_values(client.get("/monitoreo/exportar.csv"))[("filtro", "facultad")] == "FISI"
    # Pedir la suya explícitamente es lo mismo
    mine = client.get(f"/api/dashboard/metrics?facultad={fisi.id}").json()
    assert mine["total_tickets"] == tickets_of(db, fisi)


def registered_by_day(client: TestClient, query: str = "") -> int:
    values = csv_values(client.get(f"/monitoreo/exportar.csv{query}"))
    return sum(int(v) for (section, _), v in values.items() if section == "registrados_por_dia")


def test_c10_la_serie_por_dia_solo_cuenta_la_facultad_elegida(
    db: Session,
    actors: Actors,
    make_user: MakeUser,
    fisi: Unit,
    fcf: Unit,
    two_units: None,
    login: Login,
) -> None:
    """El gráfico y el CSV por día tampoco suman los tickets de otra facultad."""
    admin = login(actors.admin)
    assert f"Registrados: {tickets_of(db, fisi)}." in admin.get("/monitoreo/panel").text
    assert registered_by_day(admin) == tickets_of(db, fisi)

    superadmin = login(make_user(Role.SUPERADMIN))
    assert registered_by_day(superadmin) == tickets_of(db, fisi, fcf)
    assert registered_by_day(superadmin, f"?facultad={fcf.id}") == tickets_of(db, fcf)


@pytest.mark.parametrize(
    "path",
    ["/api/dashboard/metrics", "/monitoreo", "/monitoreo/panel", "/monitoreo/exportar.csv"],
)
def test_c10_admin_que_pide_otra_facultad_recibe_403(
    actors: Actors, fcf: Unit, two_units: None, login: Login, path: str
) -> None:
    response = login(actors.admin).get(f"{path}?facultad={fcf.id}")
    assert response.status_code == 403
    assert "FCF" not in response.text


def test_c10_facultad_inexistente_da_404_y_un_valor_raro_se_ignora(
    make_user: MakeUser, login: Login
) -> None:
    client = login(make_user(Role.SUPERADMIN))
    assert client.get("/monitoreo?facultad=999999").status_code == 404
    assert client.get("/api/dashboard/metrics?facultad=999999").status_code == 404
    assert client.get("/monitoreo?facultad=abc").status_code == 200
    assert client.get("/api/dashboard/metrics?facultad=abc").status_code == 422
