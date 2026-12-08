"""Migración 0005: facultades, superadmin, aulas y adjuntos (A-7)."""

from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import Attachment, Room, Unit, User
from backend.models.enums import Role
from backend.repositories import unit_repository
from tests.helpers import Actors, new_ticket

MakeUser = Callable[..., User]


@pytest.fixture
def other_unit(db: Session) -> Unit:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()
    return unit


def _attachment(**values: object) -> Attachment:
    defaults = {
        "file_name": "proyector.jpg",
        "content_type": "image/jpeg",
        "size_bytes": 2048,
        "storage_path": f"adjuntos/{values['ticket_id']}/proyector.jpg",
    }
    return Attachment(**{**defaults, **values})


def test_la_fisi_existe_y_es_la_facultad_por_defecto(db: Session) -> None:
    unit = unit_repository.get_default(db)

    assert unit.code == "FISI"
    assert unit.name == "Facultad de Ingeniería de Sistemas e Informática"
    assert unit.is_active


def test_los_usuarios_de_prueba_quedan_en_la_fisi(db: Session, actors: Actors) -> None:
    fisi = unit_repository.get_default(db)

    assert {actors.requester.unit_id, actors.technician.unit_id, actors.admin.unit_id} == {fisi.id}


def test_el_ticket_toma_la_facultad_del_solicitante(
    db: Session, make_user: MakeUser, other_unit: Unit
) -> None:
    requester = make_user(Role.REQUESTER, unit=other_unit)

    ticket = new_ticket(db, requester)

    assert ticket.unit_id == other_unit.id


def test_el_superadmin_puede_no_tener_facultad(db: Session, make_user: MakeUser) -> None:
    # El valor SUPERADMIN del enum llega con A-8; aquí se prueba solo la base
    user = make_user(Role.ADMIN)

    db.execute(
        text("UPDATE users SET role = 'SUPERADMIN', unit_id = NULL WHERE id = :id"),
        {"id": user.id},
    )

    row = db.execute(text("SELECT role, unit_id FROM users WHERE id = :id"), {"id": user.id}).one()
    assert tuple(row) == ("SUPERADMIN", None)


@pytest.mark.parametrize("role", [Role.REQUESTER, Role.TECHNICIAN, Role.ADMIN])
def test_los_demas_roles_exigen_facultad(db: Session, make_user: MakeUser, role: Role) -> None:
    user = make_user(role)

    with pytest.raises(IntegrityError, match="ck_users_unit_required"), db.begin_nested():
        db.execute(text("UPDATE users SET unit_id = NULL WHERE id = :id"), {"id": user.id})


def test_el_ticket_exige_facultad(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)

    with pytest.raises(IntegrityError, match="unit_id"), db.begin_nested():
        db.execute(text("UPDATE tickets SET unit_id = NULL WHERE id = :id"), {"id": ticket.id})


def test_el_codigo_de_facultad_no_se_repite(db: Session) -> None:
    with pytest.raises(IntegrityError, match="uq_units_code"), db.begin_nested():
        db.add(Unit(code="FISI", name="Otra FISI"))
        db.flush()


def test_el_codigo_de_aula_no_se_repite_en_una_facultad(db: Session, other_unit: Unit) -> None:
    fisi = unit_repository.get_default(db)
    db.add(Room(unit_id=fisi.id, code="LAB-1", name="Laboratorio 1"))
    # Otra facultad sí puede usar el mismo código
    db.add(Room(unit_id=other_unit.id, code="LAB-1", name="Laboratorio de Física"))
    db.flush()

    with pytest.raises(IntegrityError, match="uq_rooms_unit_id_code"), db.begin_nested():
        db.add(Room(unit_id=fisi.id, code="LAB-1", name="Laboratorio repetido"))
        db.flush()


def test_el_adjunto_se_guarda_con_sus_datos(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    attachment = _attachment(ticket_id=ticket.id, author_id=actors.requester.id)
    db.add(attachment)
    db.flush()
    db.refresh(attachment)

    assert attachment.id is not None
    assert attachment.created_at is not None


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"size_bytes": 0}, "ck_attachments_size_positive"),
        ({"ticket_id": 0}, "fk_attachments_ticket_id_tickets"),
        ({"author_id": 0}, "fk_attachments_author_id_users"),
    ],
)
def test_el_adjunto_rechaza_datos_invalidos(
    db: Session, actors: Actors, overrides: dict[str, object], constraint: str
) -> None:
    ticket = new_ticket(db, actors.requester)
    values = {"ticket_id": ticket.id, "author_id": actors.requester.id, **overrides}

    with pytest.raises(IntegrityError, match=constraint), db.begin_nested():
        db.add(_attachment(**values))
        db.flush()


def test_la_ruta_del_adjunto_no_se_repite(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    db.add(_attachment(ticket_id=ticket.id, author_id=actors.requester.id))
    db.flush()

    with pytest.raises(IntegrityError, match="uq_attachments_storage_path"), db.begin_nested():
        db.add(_attachment(ticket_id=ticket.id, author_id=actors.requester.id))
        db.flush()
