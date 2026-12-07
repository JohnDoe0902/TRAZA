"""Prueba de aceptación del escalamiento (CP-32, tarea B-5).

alta → asignación → solución → No → solución → No → escalado al admin (A10) → solución → Sí

Se usa la API HTTP como lo haría cada persona y el worker para lo automático. Nunca se llama a
la IA ni a Telegram reales: clasificador mock y mensajería simulada.
"""

from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.models import Notification, Ticket, User
from backend.models.enums import MessageType, NotificationStatus, TicketStatus
from backend.repositories import ticket_repository
from backend.workers.process_outbox import drain
from tests.helpers import VALID_TICKET, Actors, fake_providers, notifications_of

Login = Callable[[User], TestClient]


def _run_worker(db: Session) -> None:
    drain(db, providers=fake_providers())


def _of_type(db: Session, ticket: Ticket, message_type: MessageType) -> list[Notification]:
    return [n for n in notifications_of(db, ticket) if n.message_type == message_type]


def _attend_and_resolve(db: Session, technician: TestClient, code: str, text: str) -> None:
    assert technician.post(f"/api/tickets/{code}/start", json={}).status_code == 200
    resolved = technician.post(f"/api/tickets/{code}/resolve", json={"resolution_text": text})
    assert resolved.json()["status"] == "PENDIENTE_CONFIRMACION"
    _run_worker(db)


def _answer(db: Session, requester: TestClient, ticket: Ticket, answer: str) -> None:
    question = _of_type(db, ticket, MessageType.A3)[-1]
    response = requester.post(
        "/simulador/responder", data={"notification_id": question.id, "answer": answer}
    )
    assert response.status_code == 200
    _run_worker(db)
    db.refresh(ticket)


def test_cp32_escalamiento_de_punta_a_punta(db: Session, actors: Actors, login: Login) -> None:
    # El admin recibe avisos por el canal simulado, como si tuviera Telegram vinculado
    actors.admin.whatsapp_opt_in = True
    actors.admin.phone_e164 = "+51900000100"
    db.flush()
    requester = login(actors.requester)
    admin = login(actors.admin)

    # 1. Alta. El worker clasifica y asigna al técnico con menos carga
    created = requester.post("/api/tickets", json=VALID_TICKET)
    assert created.status_code == 201
    code = created.json()["public_code"]
    ticket = ticket_repository.get_by_code(db, code)
    assert ticket is not None
    _run_worker(db)
    db.refresh(ticket)
    assert ticket.status == TicketStatus.ASIGNADO
    technician = login(actors.technician)

    # 2. Primera solución y primer No. Se reabre pero todavía no se escala
    _attend_and_resolve(db, technician, code, "Se reinició el switch del laboratorio 3.")
    _answer(db, requester, ticket, "NO")
    assert ticket.status == TicketStatus.REABIERTO
    assert ticket.escalated_at is None
    assert _of_type(db, ticket, MessageType.A10) == []

    # 3. Segunda solución y segundo No. Se escala y el admin recibe el A10
    _attend_and_resolve(db, technician, code, "Se cambió el puerto del switch del laboratorio.")
    _answer(db, requester, ticket, "NO")
    assert ticket.status == TicketStatus.REABIERTO
    assert ticket.reopen_count == 2
    assert ticket.escalated_at is not None
    (a10,) = _of_type(db, ticket, MessageType.A10)
    assert a10.recipient_user_id == actors.admin.id
    assert a10.status == NotificationStatus.SIMULATED
    assert code in a10.body
    assert "se reabrió por segunda vez" in a10.body

    # 4. El admin lo ve primero en su bandeja con el filtro de escalados
    inbox = admin.get("/admin", params={"escalados": "1"})
    assert inbox.status_code == 200
    assert code in inbox.text
    assert "Escalado" in inbox.text

    # 5. Tercera solución y Sí. Solo el solicitante cierra y el escalamiento queda en la historia
    _attend_and_resolve(db, technician, code, "Se reemplazó el cable dañado del rack.")
    _answer(db, requester, ticket, "YES")
    assert ticket.status == TicketStatus.CERRADO
    assert ticket.escalated_at is not None
    assert len(_of_type(db, ticket, MessageType.A10)) == 1

    # La bitácora muestra un solo escalamiento con su alerta, en el orden en que pasó
    types = [e["event_type"] for e in admin.get(f"/api/tickets/{code}/events").json()]
    assert types.count("TICKET_ESCALATED") == 1
    escalated_at = types.index("TICKET_ESCALATED")
    assert types[escalated_at - 1] == "TICKET_REOPENED"
    assert "ADMIN_ALERT" in types[escalated_at:]
    assert types.count("CONFIRMATION_ACCEPTED") == 1
