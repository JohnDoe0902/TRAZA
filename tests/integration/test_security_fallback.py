"""D-89: un incidente de seguridad no debe asignarse solo porque Gemini esté caído.

La primera prueba describe lo que pasa hoy. La segunda es el comportamiento propuesto: está
marcada como falla esperada hasta que el equipo apruebe el cambio de RN-04
(docs/propuestas/d89_respaldo_con_revision.md). Es estricta: si alguien implementa la
propuesta, avisa para quitar la marca y borrar la primera.
"""

import pytest
from sqlalchemy.orm import Session

from backend.integrations.gemini_provider import GeminiProvider
from backend.models import Ticket
from backend.models.enums import Category, TicketStatus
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
