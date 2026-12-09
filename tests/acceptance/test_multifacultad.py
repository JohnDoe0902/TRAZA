"""Aceptación de punta a punta con dos facultades (C-7, C-10, A-8).

Un administrador cambia las reglas de su facultad en la pantalla, un solicitante registra un
ticket, Gemini (falso) sugiere la clasificación, la matriz de esa facultad decide la prioridad,
el worker asigna dentro de la facultad, la bitácora guarda la versión de las reglas y el panel
cuenta solo lo de cada facultad. Un administrador de otra facultad no ve nada de eso.

Sin red: Gemini es `FakeGeminiClient` y los avisos van al simulador.
"""

import re
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.api.rules import cell_field, deadline_field
from backend.integrations.gemini_provider import GeminiProvider
from backend.integrations.openai_provider import OpenAIClassificationOutput
from backend.models import Ticket, Unit, User
from backend.models.enums import (
    Category,
    ClassificationProvider,
    EventType,
    Impact,
    Priority,
    Role,
    TicketStatus,
    Urgency,
)
from backend.repositories import classification_repository, ticket_repository, unit_repository
from backend.services import rules_service, sla_service
from backend.services.priority_rules import PRIORITY_MATRIX
from backend.workers.process_outbox import drain
from tests.helpers import VALID_TICKET, Actors, FakeGeminiClient, events_of, fake_providers

MakeUser = Callable[..., User]
Login = Callable[[User], TestClient]

RULES = "/admin/reglas"
# Lo que sugiere Gemini. En la matriz inicial (FISI) EQUIPO × MEDIA es ALTA
ANSWER = OpenAIClassificationOutput(
    category=Category.REDES,
    impact=Impact.EQUIPO,
    urgency=Urgency.MEDIA,
    human_review_required=False,
    confidence=0.9,
    rationale="Varias computadoras sin red.",
)
CELL = (Impact.EQUIPO, Urgency.MEDIA)
FCF_DEADLINES = {Priority.CRITICA: 20, Priority.ALTA: 45, Priority.MEDIA: 180, Priority.BAJA: 2880}


@pytest.fixture
def fisi(db: Session) -> Unit:
    return unit_repository.get_default(db)


@pytest.fixture
def fcf(db: Session) -> Unit:
    unit = Unit(code="FCF", name="Facultad de Ciencias Físicas")
    db.add(unit)
    db.flush()
    return unit


def save_rules(client: TestClient, unit: Unit, version: int, priority: Priority) -> None:
    """Como lo hace el administrador en la página: con el token anti-CSRF de su sesión."""
    page = client.get(f"{RULES}?facultad={unit.id}")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
    assert page.status_code == 200 and token
    data = {cell_field(*cell): p.value for cell, p in PRIORITY_MATRIX.items()}
    data[cell_field(*CELL)] = priority.value
    data |= {deadline_field(p): str(minutes) for p, minutes in FCF_DEADLINES.items()}
    data |= {"csrf_token": token.group(1), "facultad": str(unit.id), "version": str(version)}
    response = client.post(RULES, data=data, follow_redirects=False)
    assert response.status_code == 303, response.text


def register(client: TestClient, db: Session) -> Ticket:
    created = client.post("/api/tickets", json=VALID_TICKET)
    assert created.status_code == 201, created.text
    ticket = ticket_repository.get_by_code(db, created.json()["public_code"])
    assert ticket is not None
    return ticket


def run_worker(db: Session) -> None:
    gemini = GeminiProvider(FakeGeminiClient(parsed=ANSWER), "gemini-falso")
    drain(db, providers=fake_providers(classifier=gemini))


def test_flujo_completo_con_dos_facultades(
    db: Session, actors: Actors, make_user: MakeUser, fisi: Unit, fcf: Unit, login: Login
) -> None:
    fcf_admin = login(make_user(Role.ADMIN, unit=fcf, full_name="Admin FCF"))
    fcf_technician = make_user(Role.TECHNICIAN, unit=fcf)
    fcf_requester = login(make_user(Role.REQUESTER, unit=fcf))
    fisi_admin = login(actors.admin)

    # 1. El admin de la FCF, que heredaba las reglas de la FISI, pone EQUIPO × MEDIA en BAJA
    save_rules(fcf_admin, fcf, 0, Priority.BAJA)
    assert rules_service.priority_for(db, fcf.id, *CELL) == Priority.BAJA
    assert rules_service.priority_for(db, fisi.id, *CELL) == Priority.ALTA

    # 2-3. Un ticket en cada facultad con la misma sugerencia de Gemini
    fcf_ticket = register(fcf_requester, db)
    fisi_ticket = register(login(actors.requester), db)
    run_worker(db)
    db.refresh(fcf_ticket)
    db.refresh(fisi_ticket)

    # 4. Cada matriz decide la prioridad de su facultad
    assert fcf_ticket.unit_id == fcf.id and fisi_ticket.unit_id == fisi.id
    assert fcf_ticket.priority == Priority.BAJA
    assert fisi_ticket.priority == Priority.ALTA

    # 5. La asignación automática no cruza facultades
    assert fcf_ticket.status == TicketStatus.ASIGNADO
    assert fcf_ticket.assigned_technician_id == fcf_technician.id
    assert fisi_ticket.assigned_technician_id in {
        actors.technician.id,
        actors.other_technician.id,
    }

    # 6. La clasificación y la bitácora guardan qué versión de las reglas decidió
    fcf_label = f"u{fcf.id}-v1"
    classification = classification_repository.latest_for_ticket(db, fcf_ticket.id)
    assert classification.provider == ClassificationProvider.GEMINI
    assert classification.rules_version == fcf_label
    [classified] = events_of(db, fcf_ticket, EventType.TICKET_CLASSIFIED)
    assert classified.safe_details_json["rules_version"] == fcf_label
    assert classified.safe_details_json["ai"]["provider"] == "gemini"

    # 7. Otra edición sube la versión, pero el ticket ya clasificado conserva la suya
    save_rules(fcf_admin, fcf, 1, Priority.MEDIA)
    db.refresh(fcf_ticket)
    assert fcf_ticket.priority == Priority.BAJA
    assert classification_repository.latest_for_ticket(db, fcf_ticket.id).rules_version == (
        fcf_label
    )

    # 8. El panel de cada admin cuenta solo su facultad
    fcf_metrics = fcf_admin.get("/api/dashboard/metrics").json()
    assert fcf_metrics["total_tickets"] == 1
    assert fcf_metrics["tickets_by_priority"]["BAJA"] == 1
    fisi_metrics = fisi_admin.get("/api/dashboard/metrics").json()
    assert fisi_metrics["tickets_by_priority"]["BAJA"] == 0
    assert fisi_metrics["tickets_by_priority"]["ALTA"] == 1

    # 9. El admin de la FISI no llega a nada de la FCF
    code = fcf_ticket.public_code
    for path in (
        f"/api/tickets/{code}",
        f"/api/tickets/{code}/events",
        f"/tickets/{code}",
        f"{RULES}?facultad={fcf.id}",
        f"/api/dashboard/metrics?facultad={fcf.id}",
        f"/monitoreo/exportar.csv?facultad={fcf.id}",
    ):
        response = fisi_admin.get(path)
        assert response.status_code == 403, path
        assert code not in response.text


def test_el_worker_usa_los_plazos_de_la_facultad(
    db: Session, make_user: MakeUser, fcf: Unit, login: Login
) -> None:
    fcf_admin = login(make_user(Role.ADMIN, unit=fcf))
    make_user(Role.TECHNICIAN, unit=fcf)
    save_rules(fcf_admin, fcf, 0, Priority.BAJA)
    ticket = register(login(make_user(Role.REQUESTER, unit=fcf)), db)
    run_worker(db)
    db.refresh(ticket)

    assert ticket.priority == Priority.BAJA
    minutes = sla_service.deadline_minutes(db, ticket.unit_id, ticket.priority)
    assert minutes == FCF_DEADLINES[Priority.BAJA]
    cutoffs = sla_service.sla_cutoffs(db, ticket.created_at)
    assert (fcf.id, Priority.BAJA) in cutoffs
