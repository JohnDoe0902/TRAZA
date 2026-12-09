"""C-7: cada facultad vence con sus propios plazos (sección 7.2 y D-104).

Los tickets de una prueba se crean en la misma transacción y comparten `created_at`. La hora
se controla pasando `now` a `run_checks`.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete, event
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.models import SlaPolicy, Ticket, Unit, User
from backend.models.enums import EventType, Priority, Role
from backend.repositories import ticket_repository, unit_repository
from backend.services import rules_service, sla_service
from backend.services.priority_rules import PRIORITY_MATRIX
from backend.services.uow import atomic
from tests.helpers import Actors, events_of, new_ticket

MakeUser = Callable[..., User]
# Más cortos que los de la FISI, que por defecto son 15, 30, 120 y 1440 minutos
FCF_DEADLINES = {Priority.CRITICA: 10, Priority.ALTA: 20, Priority.MEDIA: 60, Priority.BAJA: 600}


@pytest.fixture
def fisi(db: Session) -> Unit:
    return unit_repository.get_default(db)


@pytest.fixture
def fcf(db: Session) -> Unit:
    return unit_repository.add(db, Unit(code="FCF", name="Facultad de Ciencias Físicas"))


def new_unit(db: Session) -> Unit:
    return unit_repository.add(db, Unit(code="FLCH", name="Facultad de Letras"))


def critical_ticket(db: Session, requester: User) -> Ticket:
    ticket = new_ticket(db, requester)
    with atomic(db):
        ticket.priority = Priority.CRITICA
    return ticket


def minutes_after(ticket: Ticket, minutes: int) -> datetime:
    return ticket.created_at + timedelta(minutes=minutes)


def save_fcf_deadlines(db: Session, actor: User, fcf: Unit) -> None:
    rules_service.save(db, actor, fcf.id, PRIORITY_MATRIX, FCF_DEADLINES, expected_version=0)


def breach_minutes(db: Session, ticket: Ticket) -> list[int]:
    """El plazo con el que se registró cada vencimiento del ticket."""
    events = events_of(db, ticket, EventType.SLA_BREACHED)
    return [e.safe_details_json["deadline_minutes"] for e in events]


def count_queries(db: Session, action: Callable[[], object]) -> int:
    statements: list[str] = []

    def record(conn: object, cursor: object, statement: str, *args: object) -> None:
        statements.append(statement)

    connection = db.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        action()
    finally:
        event.remove(connection, "before_cursor_execute", record)
    return len(statements)


def test_c7_cada_facultad_vence_con_sus_plazos(
    db: Session, actors: Actors, make_user: MakeUser, fisi: Unit, fcf: Unit
) -> None:
    save_fcf_deadlines(db, make_user(Role.SUPERADMIN), fcf)
    fcf_ticket = critical_ticket(db, make_user(Role.REQUESTER, unit=fcf))
    fisi_ticket = critical_ticket(db, actors.requester)
    fisi_minutes = rules_service.deadline_minutes(db, fisi.id, Priority.CRITICA)
    assert fisi_minutes > FCF_DEADLINES[Priority.CRITICA]

    assert sla_service.run_checks(db, minutes_after(fcf_ticket, 9)).sla_breached == 0
    assert sla_service.run_checks(db, minutes_after(fcf_ticket, 10)).sla_breached == 1
    assert breach_minutes(db, fcf_ticket) == [10]
    assert breach_minutes(db, fisi_ticket) == []
    assert sla_service.run_checks(db, minutes_after(fisi_ticket, fisi_minutes)).sla_breached == 1
    assert breach_minutes(db, fisi_ticket) == [fisi_minutes]


def test_c7_una_facultad_sin_plazos_propios_vence_con_los_de_la_fisi(
    db: Session, actors: Actors, make_user: MakeUser, fisi: Unit, fcf: Unit
) -> None:
    fcf_ticket = critical_ticket(db, make_user(Role.REQUESTER, unit=fcf))
    fisi_ticket = critical_ticket(db, actors.requester)
    minutes = rules_service.deadline_minutes(db, fisi.id, Priority.CRITICA)

    assert sla_service.run_checks(db, minutes_after(fcf_ticket, minutes - 1)).sla_breached == 0
    # Las dos facultades comparten el corte y la base las revisa juntas
    assert sla_service.run_checks(db, minutes_after(fcf_ticket, minutes)).sla_breached == 2
    assert breach_minutes(db, fcf_ticket) == breach_minutes(db, fisi_ticket) == [minutes]


def test_c7_acortar_un_plazo_alcanza_a_los_tickets_abiertos(
    db: Session, make_user: MakeUser, fcf: Unit
) -> None:
    ticket = critical_ticket(db, make_user(Role.REQUESTER, unit=fcf))
    assert sla_service.run_checks(db, minutes_after(ticket, 12)).sla_breached == 0

    save_fcf_deadlines(db, make_user(Role.ADMIN, unit=fcf), fcf)

    # El vencimiento se calcula con los plazos vigentes de la facultad (D-104)
    assert sla_service.run_checks(db, minutes_after(ticket, 12)).sla_breached == 1
    assert breach_minutes(db, ticket) == [10]


def test_c7_cambiar_el_env_ya_no_cambia_los_plazos(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SLA_*_MINUTES solo dieron los valores iniciales de la FISI en la migración 0006
    monkeypatch.setattr(get_settings(), "sla_critica_minutes", 1)
    ticket = critical_ticket(db, actors.requester)

    assert sla_service.run_checks(db, minutes_after(ticket, 5)).sla_breached == 0


def test_c7_revisar_plazos_no_crece_con_las_facultades(
    db: Session, actors: Actors, make_user: MakeUser, fcf: Unit
) -> None:
    save_fcf_deadlines(db, make_user(Role.SUPERADMIN), fcf)
    new_unit(db)
    tickets = [critical_ticket(db, make_user(Role.REQUESTER, unit=fcf)) for _ in range(3)]
    tickets += [critical_ticket(db, actors.requester) for _ in range(3)]

    queries = count_queries(db, lambda: sla_service.run_checks(db, minutes_after(tickets[0], 1)))

    # Plazos de todas las facultades, vencidos y recordatorios
    assert queries == 3


def test_c7_los_plazos_de_todas_las_facultades_son_los_de_cada_una(
    db: Session, make_user: MakeUser, fisi: Unit, fcf: Unit
) -> None:
    flch = new_unit(db)
    # Un plazo suelto no basta: sin los cuatro la facultad usa los de la FISI
    db.add(SlaPolicy(unit_id=flch.id, priority=Priority.CRITICA, minutes=5))
    db.flush()
    save_fcf_deadlines(db, make_user(Role.SUPERADMIN), fcf)

    by_unit = rules_service.deadlines_by_unit(db)

    assert by_unit[fcf.id] == FCF_DEADLINES
    assert by_unit[flch.id] == by_unit[fisi.id]
    for unit in unit_repository.list_all(db):
        assert by_unit[unit.id] == rules_service.deadlines_for(db, unit.id)


def test_c7_el_vencimiento_usa_el_plazo_de_la_facultad(
    db: Session, make_user: MakeUser, fcf: Unit
) -> None:
    save_fcf_deadlines(db, make_user(Role.SUPERADMIN), fcf)
    requester = make_user(Role.REQUESTER, unit=fcf)
    ticket = critical_ticket(db, requester)
    # Sin clasificar todavía no tiene prioridad ni vencimiento
    unclassified = new_ticket(db, requester)

    assert sla_service.due_at(db, ticket) == minutes_after(ticket, 10)
    assert sla_service.due_at(db, unclassified) is None


def test_c7_sin_cortes_no_hay_tickets_vencidos(db: Session, actors: Actors) -> None:
    critical_ticket(db, actors.requester)

    assert list(ticket_repository.list_sla_due(db, {})) == []


def test_c7_sin_plazos_de_la_fisi_el_worker_no_adivina(db: Session, fisi: Unit) -> None:
    db.execute(delete(SlaPolicy).where(SlaPolicy.unit_id == fisi.id))

    with pytest.raises(RuntimeError, match="alembic upgrade"):
        rules_service.deadlines_by_unit(db)
