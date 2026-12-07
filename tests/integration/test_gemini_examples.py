"""C-9 y RN-14: Gemini ve las correcciones del administrador, sin datos personales."""

import json

from sqlalchemy.orm import Session

from backend.integrations.gemini_provider import GeminiProvider
from backend.integrations.openai_provider import OpenAIClassificationOutput
from backend.models.enums import Category, Impact, Urgency
from backend.services import classification_service
from backend.workers.process_outbox import drain
from tests.helpers import Actors, FakeGeminiClient, fake_providers, new_ticket

OUTPUT = OpenAIClassificationOutput(
    category=Category.OTROS,
    impact=Impact.INDIVIDUAL,
    urgency=Urgency.BAJA,
    human_review_required=False,
    confidence=0.9,
    rationale="Prueba.",
)


def corrected_ticket(db: Session, actors: Actors, title: str, description: str) -> None:
    ticket = new_ticket(db, actors.requester, title=title, description=description)
    drain(db, providers=fake_providers())
    db.refresh(ticket)
    classification_service.validate_classification(
        db,
        ticket,
        actors.admin,
        category=Category.HARDWARE,
        impact=Impact.EQUIPO,
        urgency=Urgency.ALTA,
    )


def sent_for_a_new_ticket(db: Session, actors: Actors) -> str:
    client = FakeGeminiClient(parsed=OUTPUT)
    new_ticket(db, actors.requester, title="Pantalla sin imagen en el aula")
    drain(db, providers=fake_providers(classifier=GeminiProvider(client, "gemini-falso")))
    return client.calls[-1]["messages"][1]["content"]


def test_c9_las_correcciones_van_como_ejemplos_sin_datos_personales(
    db: Session, actors: Actors
) -> None:
    corrected_ticket(
        db,
        actors,
        "Equipo de Elena Quispe apagado",
        "Soy Elena, escríbanme a elena.quispe@unmsm.edu.pe o al 987 654 321.",
    )

    sent = sent_for_a_new_ticket(db, actors)

    assert "category=HARDWARE, impact=EQUIPO, urgency=ALTA" in sent
    assert "Solicitud a clasificar:" in sent
    for personal in ("Elena", "Quispe", "elena.quispe@unmsm.edu.pe", "987 654 321"):
        assert personal not in sent
    assert "[nombre]" in sent and "[correo]" in sent and "[número]" in sent


def test_c9_sin_correcciones_el_pedido_no_cambia(db: Session, actors: Actors) -> None:
    sent = sent_for_a_new_ticket(db, actors)

    assert sent.startswith("Título: Pantalla sin imagen en el aula")
    assert "Ejemplos" not in sent


def test_c9_van_como_maximo_cinco_y_los_mas_recientes(db: Session, actors: Actors) -> None:
    for number in range(1, 8):
        corrected_ticket(db, actors, f"Corrección número {number}", "Descripción de la falla.")

    sent = sent_for_a_new_ticket(db, actors)

    examples = json.dumps(sent, ensure_ascii=False)
    assert examples.count("Clasificación correcta") == 5
    assert "Corrección número 7" in examples and "Corrección número 2" not in examples
