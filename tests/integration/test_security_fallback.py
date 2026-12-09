"""D-89: un incidente de seguridad no debe asignarse solo porque Gemini esté caído.

La primera prueba describe lo que pasa hoy. La propuesta (docs/propuestas/
d89_respaldo_con_revision.md) está lista detrás de FALLBACK_REQUIRES_REVIEW, apagada: las
pruebas con la opción activada muestran lo que haría. La marcada como falla esperada pide el
comportamiento por defecto y es estricta: si el equipo aprueba y cambia el valor por defecto,
avisa para quitar la marca y borrar la primera.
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


def test_d89_hoy_el_incidente_se_asigna_sin_revision(db: Session, actors: Actors) -> None:
    ticket = register_with_gemini_down(db, actors)

    assert ticket.category != Category.SEGURIDAD
    assert ticket.review_required is False
    assert ticket.status == TicketStatus.ASIGNADO


@pytest.mark.xfail(strict=True, reason="D-89: cambio de RN-04 pendiente de aprobación del equipo")
def test_d89_propuesta_todo_respaldo_pide_revision(db: Session, actors: Actors) -> None:
    ticket = register_with_gemini_down(db, actors)

    assert ticket.review_required is True
    assert ticket.status == TicketStatus.PENDIENTE
    assert ticket.assigned_technician_id is None


# --- La opción FALLBACK_REQUIRES_REVIEW (D-89), apagada por defecto ---------------------------

ANSWER = OpenAIClassificationOutput(
    category=Category.REDES,
    impact=Impact.INDIVIDUAL,
    urgency=Urgency.MEDIA,
    human_review_required=False,
    confidence=0.9,
    rationale="Prueba.",
)


@pytest.fixture
def review_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "fallback_requires_review", True)


def test_d89_la_opcion_viene_apagada() -> None:
    assert Settings.model_fields["fallback_requires_review"].default is False


def test_d89_con_la_opcion_el_incidente_espera_revision(
    db: Session, actors: Actors, review_on: None
) -> None:
    ticket = register_with_gemini_down(db, actors)

    assert ticket.review_required is True
    assert ticket.status == TicketStatus.PENDIENTE
    assert ticket.assigned_technician_id is None
    # El ticket no se pierde: tiene prioridad (de la matriz) y espera al administrador
    assert ticket.priority is not None


def test_d89_con_la_opcion_y_gemini_sano_no_cambia_nada(
    db: Session, actors: Actors, review_on: None
) -> None:
    ticket = new_ticket(db, actors.requester)
    client = FakeGeminiClient(parsed=ANSWER)
    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))
    db.refresh(ticket)

    assert ticket.review_required is False
    assert ticket.status == TicketStatus.ASIGNADO


def test_d89_con_la_opcion_el_admin_valida_y_se_asigna(
    db: Session, actors: Actors, review_on: None
) -> None:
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
