"""Arranque de los procesos: worker de la cola y bot de Telegram.

Se prueba lo que pasa al ejecutarlos desde la terminal. Mala configuración
modo --once y cierre con Ctrl+C. Nunca se llama al Telegram real.
"""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy.orm import Session

from backend.core.config import ConfigurationError
from backend.integrations import factory
from backend.integrations.telegram_client import TelegramError
from backend.models.enums import JobStatus
from backend.workers import process_outbox, telegram_bot
from tests.helpers import Actors, fake_providers, jobs_of, new_ticket
from tests.telegram_fakes import FakeTelegram


@pytest.fixture(autouse=True)
def _session_de_prueba(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Los procesos abren su propia sesión. Aquí usan la de la prueba que se revierte al final."""

    @contextmanager
    def session() -> Iterator[Session]:
        yield db

    monkeypatch.setattr(process_outbox, "SessionLocal", session)
    monkeypatch.setattr(telegram_bot, "SessionLocal", session)
    # Sin pausas reales entre ciclos
    monkeypatch.setattr(process_outbox.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(telegram_bot.time, "sleep", lambda seconds: None)


def run_cli(monkeypatch: pytest.MonkeyPatch, module: Any, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", [module.__name__, *args])
    module.main()


class ScriptedTelegram(FakeTelegram):
    """Telegram falso que responde a getUpdates en el orden que diga la lista."""

    def __init__(self, replies: list[Any]) -> None:
        super().__init__()
        self.replies = replies
        self.calls = 0

    def get_updates(self, offset: int | None, timeout_seconds: int) -> list[dict[str, Any]]:
        self.calls += 1
        reply = self.replies.pop(0) if self.replies else []
        if isinstance(reply, BaseException):
            raise reply
        return reply


# --- Worker de la cola ------------------------------------------------------------------------


def test_worker_sin_configuracion_valida_no_arranca(monkeypatch: pytest.MonkeyPatch) -> None:
    def sin_key() -> None:
        raise ConfigurationError("falta la key del clasificador")

    monkeypatch.setattr(process_outbox, "Providers", sin_key)

    with pytest.raises(SystemExit) as salida:
        run_cli(monkeypatch, process_outbox)

    assert salida.value.code == 2


def test_worker_once_procesa_la_cola_y_termina(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket = new_ticket(db, actors.requester)
    monkeypatch.setattr(process_outbox, "Providers", fake_providers)

    run_cli(monkeypatch, process_outbox, "--once")

    assert {job.status for job in jobs_of(db, ticket)} == {JobStatus.DONE}


def test_worker_se_detiene_limpio_con_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    ciclos: list[int] = []

    def ciclo(db: Session, *, providers: Any) -> int:
        ciclos.append(1)
        if len(ciclos) == 2:
            raise KeyboardInterrupt
        return 0

    monkeypatch.setattr(process_outbox, "Providers", fake_providers)
    monkeypatch.setattr(process_outbox, "process_batch", ciclo)

    run_cli(monkeypatch, process_outbox)

    assert len(ciclos) == 2


# --- Bot de Telegram --------------------------------------------------------------------------


def test_bot_sin_token_no_arranca(monkeypatch: pytest.MonkeyPatch) -> None:
    def sin_token() -> None:
        raise ConfigurationError("falta TELEGRAM_BOT_TOKEN")

    monkeypatch.setattr(factory, "telegram_client", sin_token)

    with pytest.raises(SystemExit) as salida:
        run_cli(monkeypatch, telegram_bot)

    assert salida.value.code == 2


def test_bot_once_sin_mensajes_termina(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedTelegram([[]])
    monkeypatch.setattr(factory, "telegram_client", lambda: client)

    run_cli(monkeypatch, telegram_bot, "--once")

    assert client.calls == 1


def test_bot_carga_el_menu_de_comandos_al_arrancar(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedTelegram([[]])
    monkeypatch.setattr(factory, "telegram_client", lambda: client)

    run_cli(monkeypatch, telegram_bot, "--once")

    assert [name for name, _ in client.commands] == ["/nueva", "/mis_tickets", "/cancelar"]


def test_bot_arranca_aunque_falle_el_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedTelegram([[]])

    def sin_menu(commands: list[tuple[str, str]]) -> None:
        raise TelegramError("setMyCommands: 502")

    client.set_commands = sin_menu  # type: ignore[method-assign]
    monkeypatch.setattr(factory, "telegram_client", lambda: client)

    run_cli(monkeypatch, telegram_bot, "--once")

    assert client.calls == 1


def test_bot_once_con_telegram_caido_sale_con_error(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedTelegram([TelegramError("getUpdates: ConnectTimeout")])
    monkeypatch.setattr(factory, "telegram_client", lambda: client)

    with pytest.raises(SystemExit) as salida:
        run_cli(monkeypatch, telegram_bot, "--once")

    assert salida.value.code == 1


def test_bot_sigue_escuchando_si_telegram_falla_y_cierra_con_ctrl_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Primero una caída de Telegram y luego el usuario pulsa Ctrl+C
    client = ScriptedTelegram([TelegramError("getUpdates: 502"), [], KeyboardInterrupt()])
    monkeypatch.setattr(factory, "telegram_client", lambda: client)

    run_cli(monkeypatch, telegram_bot)

    assert client.calls == 3
