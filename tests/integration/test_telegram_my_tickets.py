"""Consulta de tickets por Telegram con /mis_tickets (regla 8).

Cada rol ve lo mismo que en la web. Nunca aparecen tickets de otra persona.
"""

import pytest
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.models.enums import ConfirmationAnswer, Priority, TicketStatus
from backend.services import telegram_bot_service, telegram_tickets_service
from backend.services.telegram_draft_service import NOT_LINKED_TEXT, InMemoryDraftStore
from backend.services.uow import atomic
from tests.helpers import (
    Actors,
    answer,
    assigned_ticket,
    new_ticket,
    pending_confirmation_ticket,
)
from tests.telegram_fakes import FakeTelegram, text_update, use_telegram

REQUESTER_CHAT = 720_000_001
TECHNICIAN_CHAT = 720_000_002
OTHER_TECHNICIAN_CHAT = 720_000_003
ADMIN_CHAT = 720_000_004
STRANGER_CHAT = 720_000_099


@pytest.fixture(autouse=True)
def _telegram(monkeypatch: pytest.MonkeyPatch, actors: Actors, db: Session) -> None:
    use_telegram(monkeypatch)
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    actors.technician.telegram_chat_id = TECHNICIAN_CHAT
    actors.other_technician.telegram_chat_id = OTHER_TECHNICIAN_CHAT
    actors.admin.telegram_chat_id = ADMIN_CHAT
    db.flush()


def ask(db: Session, chat_id: int) -> str:
    bot = FakeTelegram()
    update = text_update(chat_id, "/mis_tickets")
    telegram_bot_service.handle_update(db, bot, update, utcnow(), InMemoryDraftStore())
    [reply] = bot.sent
    return reply.text


# --- Solicitante ------------------------------------------------------------------------------


def test_solicitante_ve_sus_tickets_abiertos(db: Session, actors: Actors) -> None:
    ticket = new_ticket(db, actors.requester, title="Proyector del aula 101 apagado")

    reply = ask(db, REQUESTER_CHAT)

    assert reply.startswith("📋 Tus solicitudes abiertas")
    assert ticket.public_code in reply
    assert "Proyector del aula 101 apagado" in reply
    assert "Pendiente · prioridad sin clasificar" in reply


def test_muestra_estado_y_prioridad_legibles(db: Session, actors: Actors) -> None:
    ticket = assigned_ticket(db, actors)
    with atomic(db):
        ticket.priority = Priority.CRITICA

    assert "Asignado · prioridad crítica" in ask(db, REQUESTER_CHAT)


def test_los_cerrados_solo_se_cuentan(db: Session, actors: Actors) -> None:
    cerrado = pending_confirmation_ticket(db, actors)
    answer(db, cerrado, actors.requester, ConfirmationAnswer.YES)
    abierto = new_ticket(db, actors.requester)

    reply = ask(db, REQUESTER_CHAT)

    assert abierto.public_code in reply
    assert cerrado.public_code not in reply
    assert "Cerrados: 1." in reply


def test_sin_abiertos_invita_a_registrar(db: Session, actors: Actors) -> None:
    cerrado = pending_confirmation_ticket(db, actors)
    answer(db, cerrado, actors.requester, ConfirmationAnswer.YES)

    reply = ask(db, REQUESTER_CHAT)

    assert "No tienes solicitudes abiertas" in reply
    assert "/nueva" in reply
    assert "Cerrados: 1." in reply


def test_sin_ningun_ticket(db: Session) -> None:
    reply = ask(db, REQUESTER_CHAT)

    assert "No tienes solicitudes abiertas" in reply
    assert "Cerrados" not in reply


def test_recuerda_responder_si_hay_una_solucion_esperando(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    assert ticket.status == TicketStatus.PENDIENTE_CONFIRMACION

    reply = ask(db, REQUESTER_CHAT)

    assert "Pendiente de confirmación" in reply
    assert "esperando tu respuesta" in reply


def test_lista_larga_muestra_las_mas_recientes(db: Session, actors: Actors) -> None:
    total = telegram_tickets_service.MAX_LISTED + 3
    tickets = [new_ticket(db, actors.requester) for _ in range(total)]

    reply = ask(db, REQUESTER_CHAT)

    assert tickets[-1].public_code in reply
    assert tickets[0].public_code not in reply
    assert "… y 3 más." in reply


# --- Técnico y administrador ------------------------------------------------------------------


def test_tecnico_ve_solo_los_asignados_a_el(db: Session, actors: Actors) -> None:
    suyo = assigned_ticket(db, actors)
    sin_asignar = new_ticket(db, actors.requester)

    reply = ask(db, TECHNICIAN_CHAT)

    assert reply.startswith("🛠️ Tickets asignados a ti")
    assert suyo.public_code in reply
    assert sin_asignar.public_code not in reply


def test_otro_tecnico_no_ve_tickets_ajenos(db: Session, actors: Actors) -> None:
    ajeno = assigned_ticket(db, actors)

    reply = ask(db, OTHER_TECHNICIAN_CHAT)

    assert ajeno.public_code not in reply
    assert "No tienes tickets abiertos asignados" in reply


def test_administrador_ve_todos(db: Session, actors: Actors) -> None:
    asignado = assigned_ticket(db, actors)
    pendiente = new_ticket(db, actors.requester)

    reply = ask(db, ADMIN_CHAT)

    assert asignado.public_code in reply
    assert pendiente.public_code in reply


# --- Sin vincular -----------------------------------------------------------------------------


def test_chat_sin_vincular_no_ve_nada(db: Session, actors: Actors) -> None:
    new_ticket(db, actors.requester)

    assert ask(db, STRANGER_CHAT) == NOT_LINKED_TEXT


def test_usuario_desactivado_no_ve_nada(db: Session, actors: Actors) -> None:
    new_ticket(db, actors.requester)
    with atomic(db):
        actors.requester.is_active = False

    assert ask(db, REQUESTER_CHAT) == NOT_LINKED_TEXT


def test_el_saludo_menciona_mis_tickets(db: Session) -> None:
    bot = FakeTelegram()
    update = text_update(REQUESTER_CHAT, "hola")
    telegram_bot_service.handle_update(db, bot, update, utcnow(), InMemoryDraftStore())

    assert "/mis_tickets" in bot.sent[-1].text
