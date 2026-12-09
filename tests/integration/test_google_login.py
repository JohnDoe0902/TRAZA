"""A-9 y CP-28: entrar con una cuenta de Google @unmsm.edu.pe (D-97).

Usa un proveedor falso en lugar de Google: las pruebas nunca salen a internet.
"""

from collections.abc import Callable, Iterator
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.api.google_auth import get_google_login
from backend.core.security import verify_password
from backend.integrations.base import GoogleIdentity, LoginProviderError
from backend.models import User
from backend.models.enums import Role
from backend.repositories import unit_repository
from tests.helpers import TEST_PASSWORD

MakeUser = Callable[..., User]
CALLBACK = "/auth/google/callback"


class FakeGoogle:
    """Hace de Google: guarda lo que se le pidió y devuelve la identidad que se le indique."""

    def __init__(self) -> None:
        self.identity = GoogleIdentity(
            email="ana.torres@unmsm.edu.pe",
            email_verified=True,
            hosted_domain="unmsm.edu.pe",
            name="Ana Torres",
            nonce=None,
        )
        self.error: LoginProviderError | None = None
        self.state: str | None = None
        self.nonce: str | None = None
        self.redirect_uris: list[str] = []

    def authorization_url(self, *, state: str, nonce: str, redirect_uri: str) -> str:
        self.state, self.nonce = state, nonce
        self.redirect_uris.append(redirect_uri)
        return f"https://accounts.google.test/auth?state={state}"

    def fetch_identity(self, *, code: str, redirect_uri: str) -> GoogleIdentity:
        self.redirect_uris.append(redirect_uri)
        if self.error is not None:
            raise self.error
        # Como Google: devuelve en el id_token el nonce que recibió al empezar
        nonce = self.identity.nonce if self.identity.nonce is not None else self.nonce
        return replace(self.identity, nonce=nonce)


@pytest.fixture
def google(app: FastAPI) -> Iterator[FakeGoogle]:
    fake = FakeGoogle()
    app.dependency_overrides[get_google_login] = lambda: fake
    yield fake


def go_to_google(client: TestClient, google: FakeGoogle, siguiente: str = "") -> str:
    url = "/auth/google" + (f"?siguiente={siguiente}" if siguiente else "")
    response = client.get(url, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("https://accounts.google.test/")
    assert google.state is not None
    return google.state


def come_back(client: TestClient, state: str, code: str = "codigo-1") -> object:
    return client.get(f"{CALLBACK}?code={code}&state={state}", follow_redirects=False)


def unmsm_user(make_user: MakeUser, db: Session, email: str, **kwargs: object) -> User:
    user = make_user(**kwargs)
    user.email = email
    db.flush()
    return user


def users_with_email(db: Session, email: str) -> int:
    query = select(func.count()).select_from(User).where(func.lower(User.email) == email.lower())
    return db.scalar(query) or 0


# --- CP-28 ------------------------------------------------------------------------------------


def test_cp28_dominio_no_permitido_rechazado(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    google.identity = replace(google.identity, email="ana.torres@gmail.com", hosted_domain=None)
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 401
    assert "Solo se puede entrar con una cuenta @unmsm.edu.pe" in response.text
    assert client.get("/api/me").status_code == 401
    assert users_with_email(db, "ana.torres@gmail.com") == 0


def test_cp28_correo_unmsm_sin_dominio_de_google_rechazado(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    # Una cuenta personal de Google creada con un correo @unmsm.edu.pe no trae `hd`:
    # Google no garantiza que la universidad la administre.
    google.identity = replace(google.identity, hosted_domain=None)
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 401
    assert client.get("/api/me").status_code == 401
    assert users_with_email(db, "ana.torres@unmsm.edu.pe") == 0


def test_cp28_correo_no_verificado_rechazado(client: TestClient, google: FakeGoogle) -> None:
    google.identity = replace(google.identity, email_verified=False)
    state = go_to_google(client, google)

    assert come_back(client, state).status_code == 401
    assert client.get("/api/me").status_code == 401


def test_cp28_dominio_que_solo_termina_igual_rechazado(
    client: TestClient, google: FakeGoogle
) -> None:
    google.identity = replace(
        google.identity, email="ana@nounmsm.edu.pe", hosted_domain="nounmsm.edu.pe"
    )
    state = go_to_google(client, google)

    assert come_back(client, state).status_code == 401
    assert client.get("/api/me").status_code == 401


# --- Cuentas que entran (D-97) -----------------------------------------------------------------


def test_a9_cuenta_registrada_entra_con_su_rol(
    client: TestClient, google: FakeGoogle, make_user: MakeUser, db: Session
) -> None:
    technician = unmsm_user(make_user, db, "Ana.Torres@unmsm.edu.pe", role=Role.TECHNICIAN)
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 303
    assert response.headers["location"] == "/tickets"
    me = client.get("/api/me").json()
    assert me["id"] == technician.id
    assert me["role"] == "TECHNICIAN"
    # Entrar con Google no crea otra cuenta ni cambia su contraseña local
    assert users_with_email(db, "ana.torres@unmsm.edu.pe") == 1
    assert verify_password(technician.password_hash, TEST_PASSWORD)


def test_a9_cuenta_nueva_se_crea_como_solicitante_de_la_fisi(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 303
    user = db.scalar(select(User).where(User.email == "ana.torres@unmsm.edu.pe"))
    assert user is not None
    assert user.role == Role.REQUESTER
    assert user.unit_id == unit_repository.get_default(db).id
    assert user.full_name == "Ana Torres"
    assert user.is_active is True
    assert client.get("/api/me").json()["id"] == user.id
    # Sin contraseña local: ni la del seed ni una vacía abren la cuenta
    for password in (TEST_PASSWORD, "", user.password_hash):
        assert not verify_password(user.password_hash, password)
    local = TestClient(client.app)
    for password in (TEST_PASSWORD, user.password_hash):
        attempt = local.post("/api/auth/login", json={"email": user.email, "password": password})
        assert attempt.status_code == 401


def test_a9_cuenta_nueva_entra_dos_veces_sin_duplicarse(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    come_back(client, go_to_google(client, google))
    client.post("/logout")

    response = come_back(client, go_to_google(client, google))

    assert response.status_code == 303
    assert users_with_email(db, "ana.torres@unmsm.edu.pe") == 1


def test_a9_sin_nombre_usa_el_usuario_del_correo(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    google.identity = replace(google.identity, name="  ")
    come_back(client, go_to_google(client, google))

    user = db.scalar(select(User).where(User.email == "ana.torres@unmsm.edu.pe"))
    assert user is not None
    assert user.full_name == "ana.torres"


def test_a9_cuenta_desactivada_no_entra(
    client: TestClient, google: FakeGoogle, make_user: MakeUser, db: Session
) -> None:
    unmsm_user(make_user, db, "ana.torres@unmsm.edu.pe", is_active=False)
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 401
    assert "desactivada" in response.text
    assert client.get("/api/me").status_code == 401


def test_a9_vuelve_a_la_pagina_pedida(client: TestClient, google: FakeGoogle) -> None:
    state = go_to_google(client, google, siguiente="/tickets/nuevo?facultad=FISI%26aula=LAB-3")

    response = come_back(client, state)

    assert response.headers["location"] == "/tickets/nuevo?facultad=FISI&aula=LAB-3"


def test_a9_no_vuelve_a_otro_sitio(client: TestClient, google: FakeGoogle) -> None:
    state = go_to_google(client, google, siguiente="//otro-sitio.com/")

    response = come_back(client, state)

    assert response.headers["location"] == "/tickets"


# --- Protección del flujo ---------------------------------------------------------------------


def test_a9_state_distinto_se_rechaza(client: TestClient, google: FakeGoogle) -> None:
    go_to_google(client, google)

    response = come_back(client, "state-inventado")

    assert response.status_code == 400
    assert client.get("/api/me").status_code == 401


def test_a9_vuelta_sin_haber_empezado_se_rechaza(client: TestClient, google: FakeGoogle) -> None:
    response = come_back(client, "cualquiera")

    assert response.status_code == 400
    assert client.get("/api/me").status_code == 401


def test_a9_la_vuelta_no_se_puede_repetir(
    client: TestClient, google: FakeGoogle, make_user: MakeUser, db: Session
) -> None:
    unmsm_user(make_user, db, "ana.torres@unmsm.edu.pe")
    state = go_to_google(client, google)
    come_back(client, state)
    client.post("/logout")

    response = come_back(client, state)

    assert response.status_code == 400
    assert client.get("/api/me").status_code == 401


def test_a9_nonce_distinto_se_rechaza(client: TestClient, google: FakeGoogle) -> None:
    google.identity = replace(google.identity, nonce="nonce-de-otro-login")
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 401
    assert client.get("/api/me").status_code == 401


def test_a9_cancelar_en_google_no_entra(client: TestClient, google: FakeGoogle) -> None:
    state = go_to_google(client, google)

    response = client.get(f"{CALLBACK}?error=access_denied&state={state}", follow_redirects=False)

    assert response.status_code == 401
    assert "No se completó el inicio de sesión con Google" in response.text
    assert client.get("/api/me").status_code == 401


def test_a9_google_falla(client: TestClient, google: FakeGoogle) -> None:
    google.error = LoginProviderError("Google rechazó el código (HTTP 400).")
    state = go_to_google(client, google)

    response = come_back(client, state)

    assert response.status_code == 401
    assert "No se pudo iniciar sesión con Google" in response.text


def test_a9_la_direccion_de_vuelta_es_la_publica(client: TestClient, google: FakeGoogle) -> None:
    come_back(client, go_to_google(client, google))

    assert google.redirect_uris == ["http://localhost:8000/auth/google/callback"] * 2


# --- Página de login --------------------------------------------------------------------------


def test_a9_el_login_muestra_el_boton_de_google(client: TestClient, google: FakeGoogle) -> None:
    page = client.get("/login?siguiente=/tickets/nuevo?aula=LAB-3")

    assert "Entrar con Google" in page.text
    href = page.text.split('href="/auth/google', 1)[1].split('"', 1)[0]
    assert parse_qs(urlsplit(href).query)["siguiente"] == ["/tickets/nuevo?aula=LAB-3"]


def test_a9_sin_credenciales_no_hay_boton_ni_ruta(client: TestClient) -> None:
    # Las pruebas corren sin GOOGLE_CLIENT_ID: es como una PC que no configuró Google
    assert "Entrar con Google" not in client.get("/login").text
    assert client.get("/auth/google", follow_redirects=False).status_code == 404
    assert client.get(f"{CALLBACK}?code=c&state=s", follow_redirects=False).status_code == 404


def test_a9_login_con_contrasena_sigue_igual(
    client: TestClient, google: FakeGoogle, make_user: MakeUser
) -> None:
    user = make_user(Role.ADMIN)

    response = client.post(
        "/login", data={"email": user.email, "password": TEST_PASSWORD}, follow_redirects=False
    )

    assert response.status_code == 303
    wrong = client.post("/login", data={"email": user.email, "password": "otra"})
    assert wrong.status_code == 401
    assert "Entrar con Google" in wrong.text
