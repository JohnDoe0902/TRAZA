"""Registro de solicitudes desde Telegram con /nueva (RF-23 y CP-26).

Cada prueba usa su propio almacén de borradores y el Telegram falso.
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.models import Ticket
from backend.models.enums import EventType, JobType, TicketStatus
from backend.services import telegram_bot_service, telegram_draft_service
from backend.services.telegram_draft_service import InMemoryDraftStore
from tests.helpers import Actors, events_of, jobs_of
from tests.telegram_fakes import FakeTelegram, button_update, text_update, use_telegram

REQUESTER_CHAT = 710_000_001
TECHNICIAN_CHAT = 710_000_002
STRANGER_CHAT = 710_000_099

TITLE = "Laboratorio 3 sin internet"
DESCRIPTION = "Desde las 8 a.m. ninguna PC del laboratorio carga páginas web."
LOCATION = "Pabellón nuevo, aula 205"

REGISTER = "n:ok"
CANCEL = "n:cancel"
SKIP = "n:skip"


@pytest.fixture(autouse=True)
def _telegram(monkeypatch: pytest.MonkeyPatch, actors: Actors, db: Session) -> None:
    use_telegram(monkeypatch)
    actors.requester.telegram_chat_id = REQUESTER_CHAT
    actors.technician.telegram_chat_id = TECHNICIAN_CHAT
    db.flush()


class Chat:
    """Un chat de Telegram con el bot. Guarda el reloj para simular el paso del tiempo."""

    def __init__(self, db: Session, chat_id: int) -> None:
        self.db = db
        self.chat_id = chat_id
        self.bot = FakeTelegram()
        self.store = InMemoryDraftStore()
        self.now: datetime = utcnow()

    def write(self, text: str) -> str:
        update = text_update(self.chat_id, text)
        telegram_bot_service.handle_update(self.db, self.bot, update, self.now, self.store)
        return self.bot.sent[-1].text

    def press(self, data: str) -> str:
        update = button_update(self.chat_id, data)
        telegram_bot_service.handle_update(self.db, self.bot, update, self.now, self.store)
        return self.bot.callback_answers[-1]

    def wait(self, minutes: int) -> None:
        self.now += timedelta(minutes=minutes)

    def fill(self, location: str | None = LOCATION) -> None:
        self.write("/nueva")
        self.write(TITLE)
        self.write(DESCRIPTION)
        if location is None:
            self.press(SKIP)
        else:
            self.write(location)

    def last_buttons(self) -> list[str]:
        return [b.callback_data for b in self.bot.sent[-1].buttons or []]


def tickets_of(db: Session, actors: Actors) -> list[Ticket]:
    query = select(Ticket).where(Ticket.requester_id == actors.requester.id)
    return list(db.scalars(query))


def ticket_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Ticket)) or 0


# --- Camino feliz -----------------------------------------------------------------------------


def test_cp26_conversacion_completa_registra_el_ticket(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()

    assert "Revisa tu solicitud" in chat.bot.sent[-1].text
    assert chat.last_buttons() == [REGISTER, CANCEL]

    assert chat.press(REGISTER) == telegram_draft_service.NOTICE_REGISTERED

    [ticket] = tickets_of(db, actors)
    assert (ticket.title, ticket.description, ticket.location) == (TITLE, DESCRIPTION, LOCATION)
    assert ticket.status == TicketStatus.PENDIENTE
    assert ticket.public_code in chat.bot.sent[-1].text


def test_cp26_el_ticket_deja_evento_y_trabajo_como_desde_la_web(
    db: Session, actors: Actors
) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()
    chat.press(REGISTER)

    [ticket] = tickets_of(db, actors)
    [created] = events_of(db, ticket, EventType.TICKET_CREATED)
    assert created.actor_id == actors.requester.id
    assert JobType.CLASSIFY_TICKET in {job.job_type for job in jobs_of(db, ticket)}


def test_cp26_lugar_omitido_queda_vacio(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill(location=None)

    assert "Lugar: sin indicar" in chat.bot.sent[-1].text
    chat.press(REGISTER)

    [ticket] = tickets_of(db, actors)
    assert ticket.location is None


def test_cp26_el_paso_del_lugar_ofrece_omitir(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")
    chat.write(TITLE)
    chat.write(DESCRIPTION)

    assert chat.last_buttons() == [SKIP]


# --- Datos inválidos --------------------------------------------------------------------------


def test_cp26_titulo_corto_se_vuelve_a_pedir(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")

    assert "al menos 5" in chat.write("PC")
    assert "Paso 2 de 3" in chat.write(TITLE)


def test_cp26_descripcion_corta_se_vuelve_a_pedir(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")
    chat.write(TITLE)

    assert "al menos 10" in chat.write("no va")
    assert "Paso 3 de 3" in chat.write(DESCRIPTION)


def test_cp26_textos_demasiado_largos_se_rechazan(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")

    assert "como máximo 120" in chat.write("x" * 121)
    chat.write(TITLE)
    assert "como máximo 2000" in chat.write("x" * 2001)
    chat.write(DESCRIPTION)
    assert "como máximo 120" in chat.write("x" * 121)
    assert chat.last_buttons() == [SKIP]


def test_cp26_escribir_en_el_resumen_no_registra(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()

    reply = chat.write("ya está")

    assert "Usa los botones" in reply
    assert chat.last_buttons() == [REGISTER, CANCEL]
    assert tickets_of(db, actors) == []


# --- Idempotencia y botones viejos ------------------------------------------------------------


def test_cp26_registrar_dos_veces_crea_un_solo_ticket(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()

    chat.press(REGISTER)
    segunda = chat.press(REGISTER)

    assert segunda == telegram_draft_service.NOTICE_NOT_VALID
    assert len(tickets_of(db, actors)) == 1


def test_cp26_cada_boton_pulsado_pierde_sus_botones(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()
    chat.press(REGISTER)

    assert len(chat.bot.removed_buttons) == 1


def test_cp26_omitir_fuera_del_paso_del_lugar_no_hace_nada(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()

    assert chat.press(SKIP) == telegram_draft_service.NOTICE_NOT_VALID
    assert "Lugar: " + LOCATION in chat.write("hola")


def test_cp26_boton_desconocido_no_hace_nada(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()

    assert chat.press("n:otra-cosa") == telegram_draft_service.NOTICE_NOT_VALID
    assert tickets_of(db, actors) == []


# --- Cancelar y vencer ------------------------------------------------------------------------


def test_cp26_cancelar_con_el_boton_no_registra(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()

    assert chat.press(CANCEL) == telegram_draft_service.NOTICE_CANCELLED
    assert chat.press(REGISTER) == telegram_draft_service.NOTICE_NOT_VALID
    assert tickets_of(db, actors) == []


def test_cp26_cancelar_con_el_comando_a_mitad_de_camino(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")
    chat.write(TITLE)

    assert chat.write("/cancelar") == telegram_draft_service.CANCELLED_TEXT
    # Sin borrador el texto libre vuelve a ser un saludo normal
    assert "Ya estás vinculado" in chat.write("hola")
    assert tickets_of(db, actors) == []


def test_cp26_cancelar_sin_nada_en_curso(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)

    assert chat.write("/cancelar") == telegram_draft_service.NOTHING_TO_CANCEL


def test_cp26_borrador_vencido_no_registra(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()
    chat.wait(16)

    assert chat.press(REGISTER) == telegram_draft_service.NOTICE_NOT_VALID
    assert tickets_of(db, actors) == []


def test_cp26_texto_tras_vencer_avisa_y_pide_empezar_de_nuevo(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")
    chat.wait(16)

    assert "venció" in chat.write(TITLE)
    # El siguiente texto ya no es parte de ninguna solicitud
    assert "Ya estás vinculado" in chat.write(TITLE)


def test_cp26_cada_respuesta_renueva_el_plazo(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")
    chat.wait(10)
    chat.write(TITLE)
    chat.wait(10)
    chat.write(DESCRIPTION)
    chat.wait(10)
    chat.write(LOCATION)
    chat.wait(10)

    chat.press(REGISTER)

    assert len(tickets_of(db, actors)) == 1


def test_cp26_nueva_otra_vez_empieza_de_cero(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.write("/nueva")
    chat.write("Título que se descarta")

    assert "Paso 1 de 3" in chat.write("/nueva")
    chat.write(TITLE)
    chat.write(DESCRIPTION)
    chat.write(LOCATION)
    chat.press(REGISTER)

    [ticket] = tickets_of(db, actors)
    assert ticket.title == TITLE


def test_los_borradores_vencidos_se_limpian_al_empezar_otro() -> None:
    store = InMemoryDraftStore()
    now = utcnow()
    old = telegram_draft_service.Draft(step=telegram_draft_service.Step.TITLE, expires_at=now)
    store.save(1, old)

    store.purge_expired(now)

    assert store.get(1) is None


# --- Quién puede usarlo -----------------------------------------------------------------------


def test_cp26_chat_sin_vincular_no_puede_registrar(db: Session) -> None:
    chat = Chat(db, STRANGER_CHAT)
    before = ticket_count(db)

    assert "Primero vincula" in chat.write("/nueva")
    assert "Hola, soy el bot" in chat.write(TITLE)
    assert ticket_count(db) == before


def test_cp26_tecnico_no_registra_solicitudes(db: Session) -> None:
    chat = Chat(db, TECHNICIAN_CHAT)
    before = ticket_count(db)

    reply = chat.write("/nueva")

    assert "Solo los solicitantes" in reply
    assert "técnico" in reply
    assert ticket_count(db) == before


def test_cp26_desvinculado_a_mitad_no_registra(db: Session, actors: Actors) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()
    actors.requester.telegram_chat_id = None
    db.flush()

    assert chat.press(REGISTER) == telegram_draft_service.NOTICE_NOT_VALID
    assert "Primero vincula" in chat.bot.sent[-1].text
    assert tickets_of(db, actors) == []


def test_cp26_usuario_desactivado_no_registra(db: Session, actors: Actors) -> None:
    actors.requester.is_active = False
    db.flush()
    chat = Chat(db, REQUESTER_CHAT)

    assert "Primero vincula" in chat.write("/nueva")


def test_cp26_si_telegram_falla_al_responder_el_ticket_igual_queda(
    db: Session, actors: Actors
) -> None:
    chat = Chat(db, REQUESTER_CHAT)
    chat.fill()
    chat.bot.fail_sends = True

    chat.press(REGISTER)

    assert len(tickets_of(db, actors)) == 1


def test_el_saludo_del_vinculado_menciona_nueva(db: Session) -> None:
    chat = Chat(db, REQUESTER_CHAT)

    assert "/nueva" in chat.write("hola")
