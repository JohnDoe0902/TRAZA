"""Textos de la bitácora para las respuestas de confirmación."""

import pytest

from backend.core.templating import SOURCE_LABELS, describe_event
from backend.models import TicketEvent
from backend.models.enums import ConfirmationSource, EventType


@pytest.mark.parametrize("source", list(ConfirmationSource))
def test_cada_origen_de_respuesta_tiene_nombre(source: ConfirmationSource) -> None:
    assert source.value in SOURCE_LABELS


def test_la_bitacora_dice_que_la_respuesta_llego_por_telegram() -> None:
    event = TicketEvent(
        event_type=EventType.CONFIRMATION_ACCEPTED,
        safe_details_json={"source": ConfirmationSource.TELEGRAM.value},
    )

    assert describe_event(event, {}) == "Respuesta por Telegram"
