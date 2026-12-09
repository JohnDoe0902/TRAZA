"""CP-31 y C-7: pantalla /admin/reglas para editar la matriz y los plazos de una facultad."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.rules import cell_field, deadline_field, readable
from backend.models import RuleChange, Unit, User
from backend.models.enums import Impact, Priority, Role, Urgency
from backend.repositories import unit_repository
from backend.services import rules_service
from backend.services.priority_rules import PRIORITY_MATRIX
from tests.helpers import Actors

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]

RULES = "/admin/reglas"
CELL = (Impact.AREA, Urgency.ALTA)


@pytest.fixture
def fisi(db: Session) -> Unit:
    return unit_repository.get_default(db)


@pytest.fixture
def fcf(db: Session) -> Unit:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()
    return unit


def form_of(unit: Unit, version: int, **changes: str) -> dict[str, str]:
    """El formulario tal como lo manda la página, con la matriz 7.1 y plazos válidos."""
    data = {cell_field(*cell): priority.value for cell, priority in PRIORITY_MATRIX.items()}
    data |= {
        deadline_field(Priority.CRITICA): "120",
        deadline_field(Priority.ALTA): "240",
        deadline_field(Priority.MEDIA): "1440",
        deadline_field(Priority.BAJA): "4320",
    }
    return data | {"facultad": str(unit.id), "version": str(version)} | changes


def submit(client: TestClient, data: dict[str, str], **kwargs: Any):
    """Envía el formulario como la página: con el token anti-CSRF de esa sesión."""
    found = re.search(r'name="csrf_token" value="([^"]+)"', client.get(RULES).text)
    token = {"csrf_token": found.group(1)} if found else {}
    return client.post(RULES, data=data | token, **kwargs)


def versions(db: Session, unit: Unit) -> list[int]:
    query = select(RuleChange.version).where(RuleChange.unit_id == unit.id)
    return sorted(db.scalars(query))


def test_cp31_admin_ve_las_reglas_de_su_facultad(
    db: Session, actors: Actors, fisi: Unit, login: Login
) -> None:
    page = login(actors.admin).get(RULES)
    assert page.status_code == 200
    assert "Reglas de prioridad · FISI" in page.text
    assert (
        f'name="version" value="{rules_service.rules_of(db, actors.admin, fisi.id).version}"'
        in (page.text)
    )
    assert f'name="{cell_field(*CELL)}"' in page.text
    assert "Carga inicial." in page.text
    # El admin no elige facultad
    assert 'id="facultad"' not in page.text


@pytest.mark.parametrize("role", [Role.TECHNICIAN, Role.REQUESTER])
def test_cp31_un_tecnico_o_solicitante_no_entra(
    db: Session, make_user: MakeUser, fisi: Unit, login: Login, role: Role
) -> None:
    client = login(make_user(role))
    before = versions(db, fisi)
    assert client.get(RULES).status_code == 403
    response = submit(client, form_of(fisi, before[-1], **{cell_field(*CELL): "BAJA"}))
    assert response.status_code == 403
    assert versions(db, fisi) == before


def test_cp31_guardar_crea_una_version_y_se_ve_en_el_historial(
    db: Session, actors: Actors, fisi: Unit, login: Login
) -> None:
    client = login(actors.admin)
    current = versions(db, fisi)[-1]
    response = submit(
        client, form_of(fisi, current, **{cell_field(*CELL): "MEDIA"}), follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"{RULES}?facultad={fisi.id}"
    assert versions(db, fisi)[-1] == current + 1
    assert rules_service.priority_for(db, fisi.id, *CELL) == Priority.MEDIA
    assert rules_service.deadline_minutes(db, fisi.id, Priority.CRITICA) == 120

    page = client.get(response.headers["location"])
    assert f"Se guardó la versión {current + 1}" in page.text
    assert "Ana Torres" in page.text
    assert "Área completa × Alta: Crítica → Media" in page.text


def test_cp31_guardar_lo_mismo_no_crea_version(
    db: Session, actors: Actors, fisi: Unit, login: Login
) -> None:
    client = login(actors.admin)
    rules = rules_service.rules_of(db, actors.admin, fisi.id)
    data = form_of(fisi, rules.version)
    data |= {deadline_field(p): str(m) for p, m in rules.deadlines.items()}
    page = submit(client, data)
    assert "No cambiaste nada" in page.text
    assert versions(db, fisi)[-1] == rules.version


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (deadline_field(Priority.ALTA), "0"),
        (deadline_field(Priority.ALTA), "-5"),
        (deadline_field(Priority.ALTA), "1,5"),
        (deadline_field(Priority.ALTA), ""),
        (deadline_field(Priority.ALTA), "525601"),
        (cell_field(*CELL), "URGENTE"),
        (cell_field(*CELL), ""),
    ],
)
def test_cp31_un_valor_invalido_se_rechaza_sin_cambiar_nada(
    db: Session, actors: Actors, fisi: Unit, login: Login, field: str, value: str
) -> None:
    before = versions(db, fisi)
    page = submit(login(actors.admin), form_of(fisi, before[-1], **{field: value}))
    assert page.status_code == 422
    assert "Revisa los campos marcados" in page.text
    assert "is-invalid" in page.text
    # El lector de pantalla anuncia el campo con error y su mensaje
    assert 'aria-invalid="true"' in page.text
    assert f'aria-describedby="{field}-error' in page.text
    assert f'id="{field}-error"' in page.text
    assert versions(db, fisi) == before


def test_cp31_falta_un_campo_se_rechaza(
    db: Session, actors: Actors, fisi: Unit, login: Login
) -> None:
    before = versions(db, fisi)
    data = form_of(fisi, before[-1])
    del data[deadline_field(Priority.BAJA)]
    assert submit(login(actors.admin), data).status_code == 422
    assert versions(db, fisi) == before


def test_cp31_version_vieja_no_pisa_el_cambio_de_otro(
    db: Session, actors: Actors, fisi: Unit, login: Login
) -> None:
    client = login(actors.admin)
    stale = versions(db, fisi)[-1]
    submit(client, form_of(fisi, stale, **{cell_field(*CELL): "MEDIA"}))
    response = submit(
        client, form_of(fisi, stale, **{cell_field(*CELL): "BAJA"}), follow_redirects=False
    )
    assert response.status_code == 303
    assert rules_service.priority_for(db, fisi.id, *CELL) == Priority.MEDIA
    assert "Otra persona cambió estas reglas" in client.get(response.headers["location"]).text


def test_c7_admin_de_otra_facultad_recibe_403(
    db: Session, make_user: MakeUser, fisi: Unit, fcf: Unit, login: Login
) -> None:
    client = login(make_user(Role.ADMIN, unit=fcf))
    assert client.get(f"{RULES}?facultad={fisi.id}").status_code == 403
    before = versions(db, fisi)
    response = submit(client, form_of(fisi, before[-1], **{cell_field(*CELL): "BAJA"}))
    assert response.status_code == 403
    assert versions(db, fisi) == before


def test_c7_facultad_sin_reglas_muestra_las_de_la_fisi_y_al_guardar_tiene_las_suyas(
    db: Session, make_user: MakeUser, fisi: Unit, fcf: Unit, login: Login
) -> None:
    client = login(make_user(Role.ADMIN, unit=fcf))
    page = client.get(RULES)
    assert "todavía usa las reglas de la FISI" in page.text
    assert 'name="version" value="0"' in page.text

    submit(client, form_of(fcf, 0, **{cell_field(*CELL): "BAJA"}))
    assert rules_service.priority_for(db, fcf.id, *CELL) == Priority.BAJA
    assert rules_service.priority_for(db, fisi.id, *CELL) == Priority.CRITICA
    page = client.get(RULES)
    assert "todavía usa las reglas" not in page.text
    assert "Primeras reglas propias de la facultad." in page.text


def test_c7_superadmin_elige_la_facultad(
    db: Session, make_user: MakeUser, fisi: Unit, fcf: Unit, login: Login
) -> None:
    client = login(make_user(Role.SUPERADMIN))
    page = client.get(RULES)
    assert "Reglas de prioridad · FISI" in page.text
    assert 'id="facultad"' in page.text
    assert "Reglas de prioridad · FCF" in client.get(f"{RULES}?facultad={fcf.id}").text

    submit(client, form_of(fcf, 0, **{cell_field(*CELL): "ALTA"}))
    assert rules_service.priority_for(db, fcf.id, *CELL) == Priority.ALTA
    assert client.get(f"{RULES}?facultad=999999").status_code == 404


def test_c7_el_menu_muestra_reglas_solo_a_administradores(actors: Actors, login: Login) -> None:
    assert 'href="/admin/reglas"' in login(actors.admin).get("/tickets").text
    assert 'href="/admin/reglas"' not in login(actors.technician).get("/tickets").text


@pytest.mark.parametrize(
    ("minutes", "text"),
    [(30, "30 min"), (90, "1 h 30 min"), (240, "4 h"), (1440, "1 día"), (4380, "3 días 1 h")],
)
def test_c7_plazo_legible(minutes: int, text: str) -> None:
    assert readable(minutes) == text


# --- CSRF (D-106) -----------------------------------------------------------------------------


@pytest.mark.parametrize("token", [None, "", "inventado"])
def test_c7_sin_el_token_de_la_sesion_no_se_guarda(
    db: Session, actors: Actors, fisi: Unit, login: Login, token: str | None
) -> None:
    client = login(actors.admin)
    before = versions(db, fisi)
    data = form_of(fisi, before[-1], **{cell_field(*CELL): "BAJA"})
    if token is not None:
        data["csrf_token"] = token
    response = client.post(RULES, data=data)
    assert response.status_code == 403
    assert "El formulario venció" in response.text
    assert versions(db, fisi) == before


def test_c7_el_token_de_otra_sesion_no_sirve(
    db: Session, actors: Actors, make_user: MakeUser, fisi: Unit, login: Login
) -> None:
    """Un atacante con su propia cuenta no puede usar su token en la sesión de la víctima."""
    attacker = login(make_user(Role.ADMIN))
    found = re.search(r'name="csrf_token" value="([^"]+)"', attacker.get(RULES).text)
    assert found
    before = versions(db, fisi)
    data = form_of(fisi, before[-1], **{cell_field(*CELL): "BAJA"}) | {"csrf_token": found.group(1)}
    assert login(actors.admin).post(RULES, data=data).status_code == 403
    assert versions(db, fisi) == before


def test_c7_el_token_se_mantiene_en_la_sesion_y_no_sale_en_la_url(
    actors: Actors, login: Login
) -> None:
    client = login(actors.admin)
    first = re.search(r'name="csrf_token" value="([^"]+)"', client.get(RULES).text)
    second = re.search(r'name="csrf_token" value="([^"]+)"', client.get(RULES).text)
    assert first and second and first.group(1) == second.group(1)
    assert len(first.group(1)) >= 40
    assert 'method="post"' in client.get(RULES).text
