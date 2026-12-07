"""Migración 0006: reglas y plazos por facultad con su historial (C-7, D-94)."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.models import PriorityRule, RuleChange, SlaPolicy, Unit
from backend.models.enums import Impact, Priority, Urgency
from backend.repositories import unit_repository
from backend.services.priority_rules import PRIORITY_MATRIX


@pytest.fixture
def fisi(db: Session) -> Unit:
    return unit_repository.get_default(db)


def _deadlines_from_settings() -> dict[Priority, int]:
    settings = get_settings()
    return {
        Priority.CRITICA: settings.sla_critica_minutes,
        Priority.ALTA: settings.sla_alta_minutes,
        Priority.MEDIA: settings.sla_media_minutes,
        Priority.BAJA: settings.sla_baja_minutes,
    }


def test_la_fisi_tiene_la_matriz_actual(db: Session, fisi: Unit) -> None:
    rules = db.scalars(select(PriorityRule).where(PriorityRule.unit_id == fisi.id)).all()

    assert {(r.impact, r.urgency): r.priority for r in rules} == PRIORITY_MATRIX


def test_la_fisi_tiene_los_plazos_de_la_configuracion(db: Session, fisi: Unit) -> None:
    policies = db.scalars(select(SlaPolicy).where(SlaPolicy.unit_id == fisi.id)).all()

    assert {p.priority: p.minutes for p in policies} == _deadlines_from_settings()


def test_la_carga_inicial_es_la_version_1_de_la_fisi(db: Session, fisi: Unit) -> None:
    change = db.scalars(select(RuleChange).where(RuleChange.unit_id == fisi.id)).one()

    assert change.version == 1
    assert change.changed_by is None
    assert change.before_json is None
    matrix = change.after_json["matrix"]
    assert {
        (Impact(i), Urgency(u)): Priority(p) for i, row in matrix.items() for u, p in row.items()
    } == PRIORITY_MATRIX
    assert {Priority(p): m for p, m in change.after_json["deadlines"].items()} == (
        _deadlines_from_settings()
    )


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            "INSERT INTO priority_rules (unit_id, impact, urgency, priority)"
            " VALUES (:unit, 'AREA', 'ALTA', 'ALTA')",
            "uq_priority_rules_unit_id_impact_urgency",
        ),
        (
            "INSERT INTO priority_rules (unit_id, impact, urgency, priority)"
            " VALUES (:unit, 'GALAXIA', 'ALTA', 'ALTA')",
            "ck_priority_rules_impact",
        ),
        (
            "INSERT INTO sla_policies (unit_id, priority, minutes) VALUES (:unit, 'ALTA', 10)",
            "uq_sla_policies_unit_id_priority",
        ),
        (
            "UPDATE sla_policies SET minutes = 0 WHERE unit_id = :unit",
            "ck_sla_policies_minutes_positive",
        ),
        (
            "INSERT INTO rule_changes (unit_id, version, after_json, correlation_id)"
            " VALUES (:unit, 1, '{}', gen_random_uuid())",
            "uq_rule_changes_unit_id_version",
        ),
        (
            "INSERT INTO rule_changes (unit_id, version, after_json, correlation_id)"
            " VALUES (:unit, 0, '{}', gen_random_uuid())",
            "ck_rule_changes_version_positive",
        ),
    ],
)
def test_las_reglas_rechazan_datos_invalidos(
    db: Session, fisi: Unit, statement: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint), db.begin_nested():
        db.execute(text(statement), {"unit": fisi.id})


def test_otra_facultad_puede_tener_sus_propias_reglas(db: Session) -> None:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()

    db.add(
        PriorityRule(
            unit_id=unit.id, impact=Impact.AREA, urgency=Urgency.ALTA, priority=Priority.ALTA
        )
    )
    db.add(SlaPolicy(unit_id=unit.id, priority=Priority.ALTA, minutes=60))
    db.add(RuleChange(unit_id=unit.id, version=1, after_json={}, correlation_id=uuid.uuid4()))
    db.flush()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE rule_changes SET version = 99 WHERE unit_id = :unit",
        "DELETE FROM rule_changes WHERE unit_id = :unit",
        "TRUNCATE rule_changes",
    ],
)
def test_el_historial_de_reglas_es_solo_de_insercion(
    db: Session, fisi: Unit, statement: str
) -> None:
    with pytest.raises(DBAPIError, match="rule_changes es solo de inserción"), db.begin_nested():
        db.execute(text(statement), {"unit": fisi.id})


def test_la_bitacora_tiene_indice_por_tipo_y_fecha(db: Session) -> None:
    definition = db.scalar(
        text(
            "SELECT indexdef FROM pg_indexes"
            " WHERE indexname = 'ix_ticket_events_event_type_created_at'"
        )
    )

    assert definition is not None
    assert "(event_type, created_at)" in definition
