"""Cuentas del piloto: solo solicitantes y sin repetir."""

from sqlalchemy.orm import Session

from backend.models.enums import Role
from backend.repositories import user_repository
from backend.scripts import seed_pilot
from backend.services import auth_service
from tests.helpers import TEST_PASSWORD


def test_piloto_crea_solicitantes_que_pueden_entrar_y_no_repite(db: Session) -> None:
    assert len(seed_pilot.create_accounts(db, 3, TEST_PASSWORD)) == 3
    assert seed_pilot.create_accounts(db, 4, TEST_PASSWORD) == ["piloto4@traza.test"]

    user = auth_service.authenticate(db, "piloto1@traza.test", TEST_PASSWORD)

    assert user.role == Role.REQUESTER
    assert user_repository.count(db) == 4


def test_piloto_no_acepta_la_contrasena_del_administrador_ni_una_corta() -> None:
    assert seed_pilot.password_problem("clave-del-seed", "clave-del-seed")
    assert seed_pilot.password_problem("corta", "otra")
    assert seed_pilot.password_problem("clave-del-piloto", "clave-del-seed") is None
