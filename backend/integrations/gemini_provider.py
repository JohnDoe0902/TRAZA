"""Adaptador de Gemini: la IA del proyecto (sección 13.1, D-73).

Gemini ofrece una API compatible con OpenAI, así que se usa la misma librería apuntando a su
dirección. Esa compatibilidad va por `chat.completions` y no por la API de respuestas.

- Instrucciones, esquema y enmascarado de datos son los de `openai_provider` (RN-14).
- Si Gemini rechaza el esquema, se pide en modo JSON y se valida igual con Pydantic.
- Un timeout se traduce a `TimeoutError` y una salida inutilizable a `ProviderOutputError`.
  La cuota agotada (429) y los demás errores se propagan. En todos los casos el servicio de
  clasificación pasa a las reglas y registra CLASSIFICATION_FALLBACK (RN-05).
"""

import json
from typing import Any, Protocol

import openai

from backend.integrations.base import ClassificationResult, ProviderOutputError, TicketText
from backend.integrations.openai_provider import (
    CLASSIFIER_INSTRUCTIONS,
    OpenAIClassificationOutput,
    ticket_prompt,
    to_result,
)
from backend.models.enums import ClassificationProvider

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
# En Gemini 3 el razonamiento no se puede apagar; "low" responde rápido y gasta menos cuota
REASONING_EFFORT = "low"


class ChatClient(Protocol):
    """Lo que este adaptador usa del cliente (permite inyectar uno falso)."""

    @property
    def chat(self) -> Any: ...


class GeminiProvider:
    name = ClassificationProvider.GEMINI

    def __init__(self, client: ChatClient, model: str) -> None:
        self._client = client
        self._model = model
        self.model_version: str | None = model

    def classify(self, text: TicketText) -> ClassificationResult:
        prompt = ticket_prompt(text)
        try:
            try:
                parsed = self._ask_with_schema(prompt)
            except openai.BadRequestError:
                parsed = self._ask_as_json(prompt)
        except openai.APITimeoutError as exc:
            raise TimeoutError("Gemini no respondió dentro del tiempo límite") from exc
        except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as exc:
            raise ProviderOutputError("Gemini cortó o bloqueó la respuesta") from exc
        return to_result(parsed)

    def _ask_with_schema(self, prompt: str) -> OpenAIClassificationOutput:
        response = self._client.chat.completions.parse(
            model=self._model,
            messages=_messages(CLASSIFIER_INSTRUCTIONS, prompt),
            response_format=OpenAIClassificationOutput,
            reasoning_effort=REASONING_EFFORT,
        )
        parsed = self._message(response).parsed
        if parsed is None:
            raise ProviderOutputError("Gemini no devolvió una clasificación (vacía o rechazada)")
        return parsed

    def _ask_as_json(self, prompt: str) -> OpenAIClassificationOutput:
        schema = json.dumps(OpenAIClassificationOutput.model_json_schema(), ensure_ascii=False)
        instructions = (
            f"{CLASSIFIER_INSTRUCTIONS}\nResponde solo con un objeto JSON que cumpla este "
            f"esquema:\n{schema}"
        )
        response = self._client.chat.completions.create(
            model=self._model,
            messages=_messages(instructions, prompt),
            response_format={"type": "json_object"},
            reasoning_effort=REASONING_EFFORT,
        )
        content = self._message(response).content
        if not content:
            raise ProviderOutputError("Gemini no devolvió una clasificación")
        # Un JSON roto o fuera del esquema lanza ValidationError
        return OpenAIClassificationOutput.model_validate_json(content)

    def _message(self, response: Any) -> Any:
        if not response.choices:
            raise ProviderOutputError("Gemini no devolvió ninguna respuesta")
        self.model_version = getattr(response, "model", None) or self._model
        return response.choices[0].message


def _messages(instructions: str, prompt: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": instructions}, {"role": "user", "content": prompt}]
