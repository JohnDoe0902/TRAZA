"""RF-21, RN-05 y RN-14: adaptador de Gemini con un cliente falso (nunca la API real)."""

import json
from decimal import Decimal

import openai
import pytest
from pydantic import ValidationError

from backend.integrations.base import ProviderOutputError, TicketText
from backend.integrations.gemini_provider import REASONING_EFFORT, GeminiProvider
from backend.integrations.openai_provider import (
    CLASSIFIER_INSTRUCTIONS,
    OpenAIClassificationOutput,
)
from backend.models.enums import Category, ClassificationProvider, Impact, Urgency
from tests.helpers import (
    FakeGeminiClient,
    openai_bad_request,
    openai_quota_error,
    openai_server_error,
    openai_timeout,
)

TEXT = TicketText(
    title="Laboratorio 3 sin internet",
    description="Hay clase en una hora. Escríbanme a elena.quispe@unmsm.edu.pe o al 987 654 321.",
    location="Laboratorio de cómputo 3",
)

OUTPUT = {
    "category": "REDES",
    "impact": "AREA",
    "urgency": "ALTA",
    "human_review_required": False,
    "confidence": 0.914,
    "rationale": "Laboratorio completo sin conexión y con clase próxima.",
}


def valid_output() -> OpenAIClassificationOutput:
    return OpenAIClassificationOutput.model_validate(OUTPUT)


def test_rf21_respuesta_valida_se_convierte_al_esquema_13_1() -> None:
    client = FakeGeminiClient(parsed=valid_output(), model="gemini-falso-2026-12")
    provider = GeminiProvider(client, "gemini-falso")

    result = provider.classify(TEXT)

    assert provider.name == ClassificationProvider.GEMINI
    assert (result.category, result.impact, result.urgency) == (
        Category.REDES,
        Impact.AREA,
        Urgency.ALTA,
    )
    assert result.confidence == Decimal("0.91")
    assert provider.model_version == "gemini-falso-2026-12"


def test_rf21_peticion_con_esquema() -> None:
    client = FakeGeminiClient(parsed=valid_output())

    GeminiProvider(client, "gemini-falso").classify(TEXT)

    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["model"] == "gemini-falso"
    assert call["response_format"] is OpenAIClassificationOutput
    assert call["reasoning_effort"] == REASONING_EFFORT
    assert call["messages"][0] == {"role": "system", "content": CLASSIFIER_INSTRUCTIONS}


def test_rn14_no_se_envian_correos_ni_telefonos() -> None:
    client = FakeGeminiClient(parsed=valid_output())

    GeminiProvider(client, "gemini-falso").classify(TEXT)

    sent = json.dumps(client.calls[0]["messages"], ensure_ascii=False)
    assert "elena.quispe@unmsm.edu.pe" not in sent
    assert "987 654 321" not in sent
    assert "[correo]" in sent and "[número]" in sent


def test_si_rechaza_el_esquema_se_pide_en_modo_json() -> None:
    client = FakeGeminiClient(parse_error=openai_bad_request(), json_text=json.dumps(OUTPUT))

    result = GeminiProvider(client, "gemini-falso").classify(TEXT)

    assert result.category == Category.REDES
    assert len(client.calls) == 2
    assert client.calls[1]["response_format"] == {"type": "json_object"}
    assert '"category"' in client.calls[1]["messages"][0]["content"]


@pytest.mark.parametrize("json_text", ["no es json", '{"category": "REDES"}'])
def test_rn05_json_invalido_no_pasa(json_text: str) -> None:
    client = FakeGeminiClient(parse_error=openai_bad_request(), json_text=json_text)
    with pytest.raises(ValidationError):
        GeminiProvider(client, "gemini-falso").classify(TEXT)


@pytest.mark.parametrize(
    "client",
    [FakeGeminiClient(parsed=None), FakeGeminiClient(parse_error=openai_bad_request())],
)
def test_rn05_salida_vacia_es_salida_invalida(client: FakeGeminiClient) -> None:
    with pytest.raises(ProviderOutputError):
        GeminiProvider(client, "gemini-falso").classify(TEXT)


def test_rn05_timeout_se_traduce_a_timeout_error() -> None:
    client = FakeGeminiClient(error=openai_timeout())
    with pytest.raises(TimeoutError):
        GeminiProvider(client, "gemini-falso").classify(TEXT)
    assert len(client.calls) == 1


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (openai_quota_error(), openai.RateLimitError),
        (openai_server_error(), openai.InternalServerError),
    ],
)
def test_rn05_cuota_y_error_del_servidor_se_propagan_sin_reintentar(
    error: Exception, expected: type[Exception]
) -> None:
    client = FakeGeminiClient(error=error)
    with pytest.raises(expected):
        GeminiProvider(client, "gemini-falso").classify(TEXT)
    assert len(client.calls) == 1
