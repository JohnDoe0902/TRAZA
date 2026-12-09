"""Plazos de primera atención en horario hábil (CP-27 y RN-13).

Con SLA_BUSINESS_HOURS encendido el plazo solo corre de lunes a viernes de 8 a.m. a 6 p.m.
en hora de Lima y se salta los feriados. La hora se controla pasando now al servicio.
"""

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.models import Ticket
from backend.models.enums import EventType, Priority
from backend.repositories import ticket_repository
from backend.services import sla_service
from backend.services.uow import atomic
from tests.helpers import Actors, assigned_ticket, events_of

LIMA = ZoneInfo("America/Lima")


def lima(day: int, hour: int, minute: int = 0) -> datetime:
    """Una hora de diciembre de 2026 en Lima. El 8 y el 9 son feriados nacionales."""
    return datetime(2026, 12, day, hour, minute, tzinfo=LIMA)


@pytest.fixture
def business_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "sla_business_hours", True)
    monkeypatch.setattr(settings, "business_days", (1, 2, 3, 4, 5))
    monkeypatch.setattr(settings, "business_open", time(8, 0))
    monkeypatch.setattr(settings, "business_close", time(18, 0))
    monkeypatch.setattr(settings, "timezone", "America/Lima")


def critical_ticket_created_at(db: Session, actors: Actors, created_at: datetime) -> Ticket:
    ticket = assigned_ticket(db, actors)
    with atomic(db):
        ticket.priority = Priority.CRITICA
        ticket.created_at = created_at
    return ticket


def breaches(db: Session, ticket: Ticket) -> int:
    return len(events_of(db, ticket, EventType.SLA_BREACHED))


def due_now(db: Session, now: datetime) -> list[Ticket]:
    return list(ticket_repository.list_sla_due(db, sla_service.sla_cutoffs(db, now)))


@pytest.mark.usefixtures("business_hours")
def test_cp27_plazo_salta_noche_y_feriado(db: Session, actors: Actors) -> None:
    # Lunes 7 a las 5:50 p.m. quedan 10 minutos hábiles. Martes y miércoles son feriado
    ticket = critical_ticket_created_at(db, actors, lima(7, 17, 50))

    assert sla_service.run_checks(db, lima(7, 23, 0)).sla_breached == 0
    assert sla_service.run_checks(db, lima(8, 12, 0)).sla_breached == 0
    assert sla_service.run_checks(db, lima(10, 8, 4)).sla_breached == 0
    assert sla_service.run_checks(db, lima(10, 8, 5)).sla_breached == 1
    assert breaches(db, ticket) == 1


@pytest.mark.usefixtures("business_hours")
def test_cp27_ticket_del_viernes_de_noche_vence_el_lunes(db: Session, actors: Actors) -> None:
    ticket = critical_ticket_created_at(db, actors, lima(4, 19, 0))

    assert sla_service.run_checks(db, lima(5, 10, 0)).sla_breached == 0
    assert sla_service.run_checks(db, lima(7, 8, 14)).sla_breached == 0
    assert sla_service.run_checks(db, lima(7, 8, 15)).sla_breached == 1

    [breach] = events_of(db, ticket, EventType.SLA_BREACHED)
    assert breach.safe_details_json["business_hours"] is True
    assert breach.safe_details_json["deadline_minutes"] == 15


@pytest.mark.usefixtures("business_hours")
def test_cp27_la_consulta_no_trae_tickets_que_aun_no_vencen(db: Session, actors: Actors) -> None:
    # Si la base los trajera el worker bloquearía la fila cada 5 segundos todo el fin de semana
    ticket = critical_ticket_created_at(db, actors, lima(4, 19, 0))

    assert due_now(db, lima(6, 15, 0)) == []
    assert due_now(db, lima(7, 8, 15)) == [ticket]


@pytest.mark.usefixtures("business_hours")
def test_cp27_sin_nada_vencido_siguen_siendo_tres_consultas(db: Session, actors: Actors) -> None:
    critical_ticket_created_at(db, actors, lima(4, 19, 0))
    statements: list[str] = []

    def record(conn: object, cursor: object, statement: str, *args: object) -> None:
        statements.append(statement)

    connection = db.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        sla_service.run_checks(db, lima(6, 15, 0))
    finally:
        event.remove(connection, "before_cursor_execute", record)

    # El horario hábil no agrega consultas: plazos de las facultades, vencidos y recordatorios
    assert len(statements) == 3


def test_cp27_apagado_el_plazo_corre_las_24_horas(db: Session, actors: Actors) -> None:
    # Es el comportamiento de siempre y el de la demo
    ticket = critical_ticket_created_at(db, actors, lima(4, 19, 0))

    assert sla_service.run_checks(db, lima(4, 19, 15)).sla_breached == 1
    [breach] = events_of(db, ticket, EventType.SLA_BREACHED)
    assert breach.safe_details_json["business_hours"] is False


@pytest.mark.usefixtures("business_hours")
def test_cp27_atendido_a_tiempo_no_vence(db: Session, actors: Actors) -> None:
    ticket = critical_ticket_created_at(db, actors, lima(4, 19, 0))
    with atomic(db):
        ticket.first_response_at = lima(7, 8, 5)

    assert sla_service.run_checks(db, lima(7, 12, 0)).sla_breached == 0
