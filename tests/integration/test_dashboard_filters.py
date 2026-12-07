"""Filtros, plazos, serie diaria, CSV, permisos y datos vacíos del panel."""

import csv
import io
import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.models import User
from backend.models.enums import Category, ConfirmationAnswer, Priority
from backend.services import dashboard_service, evaluation_service
from backend.services.dashboard_service import DashboardFilters
from backend.workers.process_outbox import drain
from tests.helpers import (
    Actors,
    answer,
    fake_providers,
    new_ticket,
    pending_confirmation_ticket,
)

Login = Callable[[User], TestClient]
PAGES = ("/monitoreo", "/monitoreo/panel", "/monitoreo/exportar.csv", "/api/dashboard/metrics")


def _mixed(db: Session, actors: Actors) -> None:
    """Un cerrado y uno por confirmar (redes) más uno de impresora, que es hardware."""
    answer(db, pending_confirmation_ticket(db, actors), actors.requester, ConfirmationAnswer.YES)
    pending_confirmation_ticket(db, actors)
    new_ticket(
        db,
        actors.requester,
        title="Impresora sin tinta",
        description="La impresora no tiene tinta.",
        location=None,
    )
    drain(db, providers=fake_providers())


def _count(db: Session, where: str) -> int:
    return db.execute(text(f"SELECT count(*) FROM tickets WHERE {where}")).scalar()


def test_filtros_por_categoria_y_prioridad_igualan_a_la_consulta_directa(
    db: Session, actors: Actors
) -> None:
    _mixed(db, actors)

    hardware = dashboard_service.metrics(db, filters=DashboardFilters(category=Category.HARDWARE))
    critical = dashboard_service.metrics(db, filters=DashboardFilters(priority=Priority.CRITICA))

    assert hardware.total_tickets == _count(db, "category = 'HARDWARE'") == 1
    assert critical.total_tickets == _count(db, "priority = 'CRITICA'")
    assert sum(hardware.tickets_by_status.values()) == 1
    assert hardware.classifications_by_provider["mock"] == 1


def test_filtro_de_fechas_usa_el_dia_de_lima(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    # 03:00 UTC del 10 es todavía el 9 en Lima
    db.execute(
        text("UPDATE tickets SET created_at = '2026-11-10 03:00+00' WHERE id = :id"),
        {"id": ticket.id},
    )
    day = utcnow().replace(year=2026, month=11, day=9).date()

    def total(start, end) -> int:
        filters = DashboardFilters(date_from=start, date_to=end)
        return dashboard_service.metrics(db, filters=filters).total_tickets

    assert total(day, day) == 1
    assert total(day + timedelta(days=1), None) == 0
    assert total(None, day - timedelta(days=1)) == 0


def test_serie_diaria_suma_lo_registrado_y_cerrado(db: Session, actors: Actors) -> None:
    _mixed(db, actors)

    result = dashboard_service.metrics(db)

    assert sum(day.created for day in result.daily) == 3
    assert sum(day.closed for day in result.daily) == 1


def test_cumplimiento_del_plazo(db: Session, actors: Actors) -> None:
    _mixed(db, actors)
    ticket = new_ticket(db, actors.requester)
    db.execute(text("UPDATE tickets SET sla_breached_at = now() WHERE id = :id"), {"id": ticket.id})

    result = dashboard_service.metrics(db)

    # Dos atendidos a tiempo, uno vencido; el de impresora aún está dentro del plazo
    assert (result.sla_met, result.sla_breached) == (2, 1)
    assert result.sla_compliance == pytest.approx(2 / 3, abs=0.0001)


def test_sin_datos_no_se_inventa_nada(db: Session, actors: Actors, login: Login) -> None:
    result = dashboard_service.metrics(db)
    page = login(actors.admin).get("/monitoreo").text

    assert result.daily == () and result.sla_compliance is None
    assert "Sin datos para estas fechas." in page
    assert "Sin llamadas medidas todavía." in page
    assert "Sin errores registrados." in page


def test_filtro_sin_resultados_lo_dice(db: Session, actors: Actors, login: Login) -> None:
    _mixed(db, actors)

    page = login(actors.admin).get("/monitoreo/panel?categoria=SEGURIDAD").text

    assert "No hay tickets con estos filtros." in page
    assert "<html" not in page


def test_la_pagina_ignora_valores_invalidos_y_la_api_los_rechaza(
    db: Session, actors: Actors, login: Login
) -> None:
    admin = login(actors.admin)
    wrong_order = "desde=2026-12-10&hasta=2026-12-01"

    assert admin.get("/monitoreo?desde=ayer&prioridad=URGENTISIMA&categoria=").status_code == 200
    assert "posterior a la final" in admin.get(f"/monitoreo?{wrong_order}").text
    assert admin.get(f"/api/dashboard/metrics?{wrong_order}").status_code == 422
    assert admin.get("/api/dashboard/metrics?prioridad=URGENTISIMA").status_code == 422


def test_el_csv_lleva_los_filtros_y_solo_cifras(db: Session, actors: Actors, login: Login) -> None:
    _mixed(db, actors)

    response = login(actors.admin).get("/monitoreo/exportar.csv?categoria=HARDWARE")

    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    body = response.content.decode("utf-8-sig")
    values = {(r["seccion"], r["indicador"]): r["valor"] for r in csv.DictReader(io.StringIO(body))}
    assert values[("filtro", "categoria")] == "HARDWARE"
    assert values[("tickets", "total_tickets")] == "1"
    for personal in (actors.requester.full_name, actors.requester.email, "Impresora sin tinta"):
        assert personal not in body


@pytest.mark.parametrize("path", PAGES)
def test_solo_el_administrador(actors: Actors, login: Login, client: TestClient, path: str) -> None:
    assert login(actors.requester).get(path).status_code == 403
    assert login(actors.technician).get(path).status_code == 403
    anonymous = client.get(path, follow_redirects=False)
    assert anonymous.status_code == (401 if path.startswith("/api") else 303)


def test_la_evaluacion_se_muestra_solo_si_existe_y_se_puede_leer(tmp_path: Path) -> None:
    path = tmp_path / "evaluacion.json"
    assert evaluation_service.latest(path) is None
    path.write_text("{roto", encoding="utf-8")
    assert evaluation_service.latest(path) is None
    path.write_text(
        json.dumps(
            {
                "generated_at": "07/12/2026 10:00",
                "compared": 2,
                "model": None,
                "variants": {
                    "Reglas": {
                        "answered": 2,
                        "attempted": 2,
                        "error_rate": 0.0,
                        "latency_ms": None,
                        "fields": {"category": {"accuracy": 0.5, "macro": {"f1": 0.4}}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    [row] = evaluation_service.latest(path)["rows"]

    assert row["category"] == (0.5, 0.4) and row["priority"] is None
