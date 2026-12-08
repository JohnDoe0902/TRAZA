"""CP-31 y C-7: reglas de prioridad y plazos por facultad."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import BusinessRuleViolation, ConcurrencyConflict, NotAuthorized, NotFound
from backend.integrations.mock_provider import MockProvider
from backend.integrations.rule_provider import RuleProvider
from backend.models import RuleChange, Ticket, Unit, User
from backend.models.enums import Category, Impact, Priority, Role, Urgency
from backend.repositories import unit_repository
from backend.services import classification_service, rules_service
from backend.services.priority_rules import PRIORITY_MATRIX
from tests.helpers import Actors, new_ticket

MakeUser = Callable[..., User]
DEADLINES = {Priority.CRITICA: 10, Priority.ALTA: 20, Priority.MEDIA: 60, Priority.BAJA: 600}
# El mock clasifica el ticket de prueba como AREA y ALTA, que en la matriz 7.1 es CRITICA
CELL = (Impact.AREA, Urgency.ALTA)
CHANGED = PRIORITY_MATRIX | {CELL: Priority.MEDIA}


@pytest.fixture
def fisi(db: Session) -> Unit:
    return unit_repository.get_default(db)


@pytest.fixture
def other_unit(db: Session) -> Unit:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()
    return unit


def save(db: Session, actor: User, unit: Unit, version: int, **changes: Any) -> int:
    data = {"matrix": CHANGED, "deadlines": DEADLINES} | changes
    return rules_service.save(
        db, actor, unit.id, data["matrix"], data["deadlines"], expected_version=version
    )


def classify(db: Session, ticket: Ticket):
    return classification_service.classify_ticket(
        db, ticket.id, uuid.uuid4(), provider=MockProvider(), fallback=RuleProvider()
    )


def history(db: Session, unit: Unit) -> list[RuleChange]:
    query = select(RuleChange).where(RuleChange.unit_id == unit.id).order_by(RuleChange.version)
    return list(db.scalars(query))


def test_cp31_cambiar_la_matriz_cambia_la_prioridad(
    db: Session, actors: Actors, fisi: Unit
) -> None:
    before = classify(db, new_ticket(db, actors.requester))
    assert (before.priority_computed, before.rules_version) == (Priority.CRITICA, f"u{fisi.id}-v1")

    assert save(db, actors.admin, fisi, 1) == 2
    ticket = new_ticket(db, actors.requester)
    after = classify(db, ticket)

    assert (after.priority_computed, after.rules_version) == (Priority.MEDIA, f"u{fisi.id}-v2")
    assert ticket.priority == Priority.MEDIA
    # Lo ya clasificado no se toca
    db.refresh(before)
    assert before.priority_computed == Priority.CRITICA


def test_cp31_la_correccion_del_administrador_usa_las_reglas_vigentes(
    db: Session, actors: Actors, fisi: Unit
) -> None:
    ticket = new_ticket(db, actors.requester)
    classify(db, ticket)
    save(db, actors.admin, fisi, 1)

    validated = classification_service.validate_classification(
        db, ticket, actors.admin, category=Category.REDES, impact=CELL[0], urgency=CELL[1]
    )

    assert validated.priority_computed == Priority.MEDIA
    assert validated.rules_version == f"u{fisi.id}-v2"


def test_cp31_cada_edicion_sube_la_version_y_queda_registrada(
    db: Session, actors: Actors, fisi: Unit
) -> None:
    save(db, actors.admin, fisi, 1)
    save(db, actors.admin, fisi, 2, matrix=PRIORITY_MATRIX)

    _, second, third = history(db, fisi)
    assert (second.version, third.version) == (2, 3)
    assert second.changed_by == actors.admin.id
    assert second.before_json["matrix"]["AREA"]["ALTA"] == "CRITICA"
    assert second.after_json["matrix"]["AREA"]["ALTA"] == "MEDIA"
    assert second.after_json["deadlines"] == {"BAJA": 600, "MEDIA": 60, "ALTA": 20, "CRITICA": 10}
    assert third.before_json == second.after_json
    assert second.correlation_id != third.correlation_id


@pytest.mark.parametrize("role", [Role.TECHNICIAN, Role.REQUESTER])
def test_cp31_solo_un_administrador_edita_las_reglas(
    db: Session, make_user: MakeUser, fisi: Unit, role: Role
) -> None:
    with pytest.raises(NotAuthorized):
        save(db, make_user(role), fisi, 1)

    assert len(history(db, fisi)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"matrix": {k: v for k, v in PRIORITY_MATRIX.items() if k != CELL}},
        {"matrix": PRIORITY_MATRIX | {CELL: "URGENTISIMA"}},
        {"deadlines": {k: v for k, v in DEADLINES.items() if k != Priority.BAJA}},
        {"deadlines": DEADLINES | {Priority.BAJA: 0}},
        {"deadlines": DEADLINES | {Priority.BAJA: -5}},
        {"deadlines": DEADLINES | {Priority.BAJA: 1.5}},
        {"deadlines": DEADLINES | {Priority.BAJA: True}},
        {"deadlines": DEADLINES | {Priority.BAJA: rules_service.MAX_DEADLINE_MINUTES + 1}},
    ],
)
def test_cp31_reglas_incompletas_o_invalidas_se_rechazan(
    db: Session, actors: Actors, fisi: Unit, changes: dict
) -> None:
    deadlines = rules_service.deadlines_for(db, fisi.id)

    with pytest.raises(BusinessRuleViolation):
        save(db, actors.admin, fisi, 1, **changes)

    assert len(history(db, fisi)) == 1
    assert rules_service.deadlines_for(db, fisi.id) == deadlines
    assert rules_service.matrix_for(db, fisi.id).cells == PRIORITY_MATRIX


def test_c7_una_facultad_sin_reglas_usa_las_de_la_fisi(
    db: Session, make_user: MakeUser, fisi: Unit, other_unit: Unit
) -> None:
    matrix = rules_service.matrix_for(db, other_unit.id)

    assert matrix.label == f"u{fisi.id}-v1"
    assert rules_service.priority_for(db, other_unit.id, *CELL) == Priority.CRITICA
    assert rules_service.deadlines_for(db, other_unit.id) == rules_service.deadlines_for(
        db, fisi.id
    )
    ticket = new_ticket(db, make_user(Role.REQUESTER, unit=other_unit))
    assert classify(db, ticket).rules_version == f"u{fisi.id}-v1"


def test_c7_editar_una_facultad_no_cambia_otra(
    db: Session, make_user: MakeUser, actors: Actors, fisi: Unit, other_unit: Unit
) -> None:
    other_admin = make_user(Role.ADMIN, unit=other_unit)
    fisi_critical = rules_service.deadline_minutes(db, fisi.id, Priority.CRITICA)

    assert save(db, other_admin, other_unit, 0) == 1

    assert rules_service.priority_for(db, other_unit.id, *CELL) == Priority.MEDIA
    assert rules_service.deadline_minutes(db, other_unit.id, Priority.CRITICA) == 10
    assert rules_service.priority_for(db, fisi.id, *CELL) == Priority.CRITICA
    assert rules_service.deadline_minutes(db, fisi.id, Priority.CRITICA) == fisi_critical
    assert history(db, other_unit)[0].before_json is None
    ticket = new_ticket(db, make_user(Role.REQUESTER, unit=other_unit))
    assert classify(db, ticket).rules_version == f"u{other_unit.id}-v1"
    assert classify(db, new_ticket(db, actors.requester)).priority_computed == Priority.CRITICA


def test_c7_un_administrador_no_edita_las_reglas_de_otra_facultad(
    db: Session, actors: Actors, other_unit: Unit
) -> None:
    with pytest.raises(NotAuthorized):
        save(db, actors.admin, other_unit, 0)

    assert history(db, other_unit) == []


def test_c7_el_superadmin_edita_cualquier_facultad(
    db: Session, make_user: MakeUser, fisi: Unit, other_unit: Unit
) -> None:
    superadmin = make_user(Role.SUPERADMIN)

    assert save(db, superadmin, other_unit, 0) == 1
    assert save(db, superadmin, fisi, 1) == 2
    with pytest.raises(NotFound):
        rules_service.save(db, superadmin, 999_999, CHANGED, DEADLINES, expected_version=0)


def test_c7_guardar_sobre_una_version_vieja_no_pisa_el_cambio_de_otro(
    db: Session, actors: Actors, fisi: Unit
) -> None:
    save(db, actors.admin, fisi, 1)

    with pytest.raises(ConcurrencyConflict, match="Recarga"):
        save(db, actors.admin, fisi, 1, matrix=PRIORITY_MATRIX)

    assert rules_service.priority_for(db, fisi.id, *CELL) == Priority.MEDIA
    assert len(history(db, fisi)) == 2


def test_c7_guardar_sin_cambios_no_crea_una_version(
    db: Session, actors: Actors, fisi: Unit
) -> None:
    save(db, actors.admin, fisi, 1)

    assert save(db, actors.admin, fisi, 2) == 2
    assert len(history(db, fisi)) == 2
