"""Exportación de tickets a CSV para el administrador (RF-22, A-5, D-68).

Sin datos personales innecesarios: no incluye nombre, correo ni teléfono del solicitante, ni
la descripción (donde el solicitante puede haber escrito datos propios). Las fechas van en la
hora configurada (America/Lima) y el archivo lleva BOM para que Excel lea bien las tildes.
"""

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.core.config import get_settings
from backend.models import Ticket

HEADER = (
    "codigo",
    "titulo",
    "estado",
    "prioridad",
    "categoria",
    "impacto",
    "urgencia",
    "requiere_revision",
    "tecnico",
    "reaperturas",
    "registrado",
    "primera_atencion",
    "plazo_vencido",
    "escalado",
    "cerrado",
)

# Un valor que empieza así Excel lo ejecutaría como fórmula (inyección CSV, OWASP)
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
UTF8_BOM = "﻿"


def safe_cell(value: object) -> str:
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(FORMULA_PREFIXES) else text


def _local(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(ZoneInfo(get_settings().timezone)).strftime("%Y-%m-%d %H:%M")


def ticket_row(ticket: Ticket) -> Sequence[str]:
    technician = ticket.assigned_technician.full_name if ticket.assigned_technician else ""
    values: Iterable[object] = (
        ticket.public_code,
        ticket.title,
        ticket.status.value,
        ticket.priority.value if ticket.priority else "",
        ticket.category.value if ticket.category else "",
        ticket.impact.value if ticket.impact else "",
        ticket.urgency.value if ticket.urgency else "",
        "si" if ticket.review_required else "no",
        technician,
        ticket.reopen_count,
        _local(ticket.created_at),
        _local(ticket.first_response_at),
        _local(ticket.sla_breached_at),
        _local(ticket.escalated_at),
        _local(ticket.closed_at),
    )
    return [safe_cell(value) for value in values]


def tickets_csv(tickets: Iterable[Ticket]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(HEADER)
    writer.writerows(ticket_row(ticket) for ticket in tickets)
    return UTF8_BOM + buffer.getvalue()
