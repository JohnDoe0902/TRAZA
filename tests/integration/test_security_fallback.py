"""RN-04 y D-89: un incidente de seguridad no debe asignarse solo porque Gemini esté caído.

El equipo aprobó la opción (a) (D-110): todo lo que clasifica el respaldo por reglas pide
revisión del administrador. FALLBACK_REQUIRES_REVIEW=false queda solo para volver al
comportamiento anterior en una emergencia, sin desplegar código.
"""

import pytest
from sqlalchemy.orm import Session

from backend.core.config import Settings, get_settings
from backend.integrations.gemini_provider import GeminiProvider
from backend.integrations.openai_provider import OpenAIClassificationOutput
from backend.models import Ticket
from backend.models.enums import Category, Impact, TicketStatus, Urgency
from backend.services import classification_service
from backend.workers.process_outbox import drain
from tests.helpers import (
    Actors,
    FakeGeminiClient,
    fake_providers,
    new_ticket,
    openai_server_error,
)

# El caso que falló de verdad en la evaluación: ninguna de las cinco palabras de las reglas
INCIDENT = {
    "title": "Computadora se mueve sola",
    "description": "El puntero se mueve sin que nadie lo toque y se abren ventanas solas.",
    "location": "Oficina de decanato",
}


def register_with_gemini_down(db: Session, actors: Actors) -> Ticket:
    ticket = new_ticket(db, actors.requester, **INCIDENT)
    client = FakeGeminiClient(error=openai_server_error())
    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))
    db.refresh(ticket)
    return ticket


def test_d89_todo_respaldo_pide_revision(db: Session, actors: Actors) -> None:
    ticket = register_with_gemini_down(db, actors)

    # Las reglas no reconocen el incidente como seguridad, pero igual espera al administrador
    assert ticket.category != Category.SEGURIDAD
    assert ticket.review_required is True
    assert ticket.status == TicketStatus.PENDIENTE
    assert ticket.assigned_technician_id is None
    # El ticket no se pierde: tiene prioridad (de la matriz) y espera al administrador
    assert ticket.priority is not None


# --- FALLBACK_REQUIRES_REVIEW (D-110), encendida por defecto -----------------------------------

ANSWER = OpenAIClassificationOutput(
    category=Category.REDES,
    impact=Impact.INDIVIDUAL,
    urgency=Urgency.MEDIA,
    human_review_required=False,
    confidence=0.9,
    rationale="Prueba.",
)


def test_d89_la_regla_viene_encendida() -> None:
    assert Settings.model_fields["fallback_requires_review"].default is True


def test_d89_apagada_en_emergencia_vuelve_a_asignar_solo(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "fallback_requires_review", False)

    ticket = register_with_gemini_down(db, actors)

    assert ticket.review_required is False
    assert ticket.status == TicketStatus.ASIGNADO


def test_d89_con_gemini_sano_no_cambia_nada(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester)
    client = FakeGeminiClient(parsed=ANSWER)
    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))
    db.refresh(ticket)

    assert ticket.review_required is False
    assert ticket.status == TicketStatus.ASIGNADO


def test_d89_el_admin_valida_y_se_asigna(db: Session, actors: Actors) -> None:
    ticket = register_with_gemini_down(db, actors)
    classification_service.validate_classification(
        db,
        ticket,
        actors.admin,
        category=Category.SEGURIDAD,
        impact=Impact.INDIVIDUAL,
        urgency=Urgency.ALTA,
    )
    drain(db, providers=fake_providers())
    db.refresh(ticket)

    assert ticket.category == Category.SEGURIDAD
    assert ticket.status == TicketStatus.ASIGNADO
