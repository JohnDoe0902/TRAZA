"""A-8: página /superadmin, creación de facultades y del superadmin."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.models import User
from backend.models.enums import Role
from backend.repositories import unit_repository, user_repository
from backend.scripts.create_superadmin import create_superadmin, password_problem
from tests.helpers import Actors

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]

NEW_UNIT = {
    "code": " fcf ",
    "name": "Facultad de Ciencias Físicas",
    "admin_full_name": "Rosa Villanueva",
    "admin_email": "Admin.FCF@traza.test",
    "admin_password": "clave-segura-1",
}


@pytest.fixture
def superadmin_client(make_user: MakeUser, login: Login) -> TestClient:
    return login(make_user(Role.SUPERADMIN))


def test_el_superadmin_crea_una_facultad_con_su_administrador(
    db: Session, superadmin_client: TestClient, app: object
) -> None:
    response = superadmin_client.post(
        "/superadmin/facultades", data=NEW_UNIT, follow_redirects=False
    )

    assert response.status_code == 303
    unit = unit_repository.get_by_code(db, "FCF")
    assert unit is not None
    admin = user_repository.get_by_email(db, "admin.fcf@traza.test")
    assert admin is not None
    assert (admin.role, admin.unit_id) == (Role.ADMIN, unit.id)

    page = superadmin_client.get("/superadmin").text
    assert "Facultad de Ciencias Físicas" in page
    assert "Rosa Villanueva" in page

    # El administrador nuevo entra con la contraseña que le dieron
    with TestClient(app) as new_admin:  # type: ignore[arg-type]
        login = new_admin.post(
            "/api/auth/login",
            json={"email": "admin.fcf@traza.test", "password": NEW_UNIT["admin_password"]},
        )
        assert login.status_code == 200


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"code": "FISI"}, "Ya existe una facultad con el código FISI"),
        ({"code": "F C F"}, "Revisa los campos marcados"),
        ({"admin_email": "sin-arroba"}, "Revisa los campos marcados"),
        ({"admin_password": "corta"}, "Revisa los campos marcados"),
    ],
)
def test_datos_invalidos_no_crean_nada(
    db: Session, superadmin_client: TestClient, changes: dict[str, str], message: str
) -> None:
    units_before = len(unit_repository.list_all(db))

    response = superadmin_client.post("/superadmin/facultades", data={**NEW_UNIT, **changes})

    assert response.status_code == 422
    assert message in response.text
    assert NEW_UNIT["admin_password"] not in response.text
    assert len(unit_repository.list_all(db)) == units_before


def test_un_correo_repetido_no_crea_la_facultad(
    db: Session, actors: Actors, superadmin_client: TestClient
) -> None:
    response = superadmin_client.post(
        "/superadmin/facultades", data={**NEW_UNIT, "admin_email": actors.admin.email}
    )

    assert response.status_code == 422
    assert "Ya existe un usuario con ese correo" in response.text
    assert unit_repository.get_by_code(db, "FCF") is None


@pytest.mark.parametrize("role", [Role.ADMIN, Role.TECHNICIAN, Role.REQUESTER])
def test_solo_el_superadmin_entra_a_la_pagina(
    make_user: MakeUser, login: Login, role: Role
) -> None:
    client = login(make_user(role))

    assert client.get("/superadmin").status_code == 403
    assert client.post("/superadmin/facultades", data=NEW_UNIT).status_code == 403


def test_el_menu_muestra_facultades_solo_al_superadmin(
    actors: Actors, superadmin_client: TestClient, login: Login
) -> None:
    assert 'href="/superadmin"' in superadmin_client.get("/tickets").text
    assert 'href="/superadmin"' not in login(actors.admin).get("/tickets").text


def test_el_script_crea_un_superadmin_sin_facultad(db: Session) -> None:
    user = create_superadmin(db, " Sofía Medina ", "Super@Traza.test", "clave-segura-1")

    assert (user.role, user.unit_id, user.email) == (Role.SUPERADMIN, None, "super@traza.test")
    with pytest.raises(ValueError, match="Ya existe"):
        create_superadmin(db, "Otra", "super@traza.test", "clave-segura-2")


@pytest.mark.parametrize(
    ("password", "problem"),
    [("corta", "al menos"), ("semilla-123", "SEED_PASSWORD"), ("clave-segura-1", None)],
)
def test_el_script_exige_una_contrasena_propia(password: str, problem: str | None) -> None:
    result = password_problem(password, "semilla-123")

    assert (result is None) if problem is None else (problem in (result or ""))
