"""Textos de la bitácora para las respuestas de confirmación."""

import pytest

from backend.core.templating import (
    ALERT_REASONS,
    MESSAGE_TYPE_LABELS,
    SOURCE_LABELS,
    describe_event,
)
from backend.models import TicketEvent
from backend.models.enums import AlertReason, ConfirmationSource, EventType, MessageType


@pytest.mark.parametrize("source", list(ConfirmationSource))
def test_cada_origen_de_respuesta_tiene_nombre(source: ConfirmationSource) -> None:
    assert source.value in SOURCE_LABELS


def test_la_bitacora_dice_que_la_respuesta_llego_por_telegram() -> None:
    event = TicketEvent(
        event_type=EventType.CONFIRMATION_ACCEPTED,
        safe_details_json={"source": ConfirmationSource.TELEGRAM.value},
    )

    assert describe_event(event, {}) == "Respuesta por Telegram"


@pytest.mark.parametrize("message_type", list(MessageType))
def test_cada_aviso_enviado_tiene_nombre_en_la_bitacora(message_type: MessageType) -> None:
    # Antes faltaba A9 y la bitácora fallaba al mostrar un recordatorio al técnico
    event = TicketEvent(
        event_type=EventType.NOTIFICATION_SENT,
        safe_details_json={"message_type": message_type.value},
    )

    assert (
        describe_event(event, {}) == f"{message_type.value} · {MESSAGE_TYPE_LABELS[message_type]}"
    )


@pytest.mark.parametrize("reason", list(AlertReason))
def test_cada_motivo_de_alerta_tiene_nombre(reason: AlertReason) -> None:
    event = TicketEvent(
        event_type=EventType.ADMIN_ALERT, safe_details_json={"reason": reason.value}
    )

    assert describe_event(event, {}) == ALERT_REASONS[reason]


def test_d90_una_falla_definitiva_no_dice_que_agoto_los_reintentos() -> None:
    event = TicketEvent(
        event_type=EventType.ADMIN_ALERT,
        safe_details_json={"reason": AlertReason.JOB_FAILED.value, "permanent": True},
    )

    assert describe_event(event, {}) == "un trabajo automático falló y no se volverá a intentar"
