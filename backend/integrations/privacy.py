"""Protección de datos antes de enviar texto a un servicio externo (RN-14)."""

import re
from collections.abc import Iterable

EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Siete o más dígitos, con o sin "+", espacios o guiones: teléfonos, DNI y similares.
PHONE_PATTERN = re.compile(r"\+?\d(?:[\s-]?\d){6,}")


def redact_names(text: str, full_names: Iterable[str]) -> str:
    """Reemplaza los nombres de las personas registradas, completos o por partes."""
    parts = {part for name in full_names for part in (name, *name.split()) if len(part) > 2}
    # Primero los más largos para que el nombre completo salga como un solo marcador
    for part in sorted(parts, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(part)}\b", "[nombre]", text, flags=re.IGNORECASE)
    return text


def redact_personal_data(text: str) -> str:
    """Reemplaza correos y números largos por marcadores; el resto del texto no cambia."""
    text = EMAIL_PATTERN.sub("[correo]", text)
    return PHONE_PATTERN.sub("[número]", text)
