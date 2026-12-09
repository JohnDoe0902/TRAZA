"""Entorno de Jinja2: plantillas, filtros de fechas y etiquetas en español (RNF-07)."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.templating import Jinja2Templates

from backend.core.config import get_settings
from backend.models import TicketEvent, User
from backend.models.enums import (
    ADMIN_ROLES,
    AlertReason,
    Category,
    EventType,
    Impact,
    MessageType,
    NotificationStatus,
    Priority,
    Role,
    TicketStatus,
    Urgency,
)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"

STATUS_LABELS = {
    TicketStatus.PENDIENTE: "Pendiente",
    TicketStatus.ASIGNADO: "Asignado",
    TicketStatus.EN_PROCESO: "En proceso",
    TicketStatus.PENDIENTE_CONFIRMACION: "Pendiente de confirmación",
    TicketStatus.CERRADO: "Cerrado",
    TicketStatus.REABIERTO: "Reabierto",
}
# Tono visual de cada estado. Las plantillas lo usan como clase (tone-<tono>) y el color
# real lo decide el CSS en un solo lugar (static/css/components.css), no cada plantilla.
# Pocos colores a propósito: el avance lo muestra el anillo de la etiqueta, no el color.
# Azul mientras se atiende, azul marino al cerrarse y rojo solo para lo que pide atención.
STATUS_TONES = {
    TicketStatus.PENDIENTE: "neutral",
    TicketStatus.ASIGNADO: "blue",
    TicketStatus.EN_PROCESO: "blue",
    TicketStatus.PENDIENTE_CONFIRMACION: "blue",
    TicketStatus.CERRADO: "navy",
    TicketStatus.REABIERTO: "red",
}
# La «traza» que ve el usuario: los pasos de un ticket desde que se registra hasta que
# el solicitante confirma el cierre (regla 1: solo el usuario cierra).
TRACE_STEPS = ("Registrado", "Asignado", "En proceso", "Por confirmar", "Cerrado")
# Paso de la traza en el que está cada estado. Un ticket reabierto vuelve al técnico.
STATUS_STEPS = {
    TicketStatus.PENDIENTE: 0,
    TicketStatus.ASIGNADO: 1,
    TicketStatus.EN_PROCESO: 2,
    TicketStatus.PENDIENTE_CONFIRMACION: 3,
    TicketStatus.CERRADO: 4,
    TicketStatus.REABIERTO: 2,
}
PRIORITY_LABELS = {
    Priority.BAJA: "Baja",
    Priority.MEDIA: "Media",
    Priority.ALTA: "Alta",
    Priority.CRITICA: "Crítica",
}
# Nivel de 1 a 4 de cada prioridad: se dibuja como barras de señal junto al nombre.
PRIORITY_LEVELS = {
    Priority.BAJA: 1,
    Priority.MEDIA: 2,
    Priority.ALTA: 3,
    Priority.CRITICA: 4,
}
ROLE_LABELS = {
    Role.REQUESTER: "Solicitante",
    Role.TECHNICIAN: "Técnico",
    Role.ADMIN: "Administrador",
    Role.SUPERADMIN: "Superadministrador",
}
CATEGORY_LABELS = {
    Category.REDES: "Redes",
    Category.HARDWARE: "Hardware",
    Category.SOFTWARE: "Software",
    Category.ACCESOS: "Accesos",
    Category.SEGURIDAD: "Seguridad",
    Category.OTROS: "Otros",
}
IMPACT_LABELS = {
    Impact.INDIVIDUAL: "Individual",
    Impact.EQUIPO: "Equipo",
    Impact.AREA: "Área completa",
}
URGENCY_LABELS = {Urgency.BAJA: "Baja", Urgency.MEDIA: "Media", Urgency.ALTA: "Alta"}
EVENT_LABELS = {
    EventType.TICKET_CREATED: "Solicitud registrada",
    EventType.TICKET_CLASSIFIED: "Clasificación automática",
    EventType.CLASSIFICATION_FALLBACK: "Clasificación por reglas (respaldo)",
    EventType.CLASSIFICATION_VALIDATED: "Clasificación validada",
    EventType.TICKET_ASSIGNED: "Técnico asignado",
    EventType.TICKET_STATUS_CHANGED: "Cambio de estado",
    EventType.RESOLUTION_PROPOSED: "Solución propuesta",
    EventType.CONFIRMATION_REQUESTED: "Confirmación solicitada",
    EventType.CONFIRMATION_ACCEPTED: "El solicitante confirmó la solución",
    EventType.CONFIRMATION_REJECTED: "El solicitante indicó que el problema continúa",
    EventType.TICKET_REOPENED: "Ticket reabierto",
    EventType.CONFIRMATION_REMINDER: "Recordatorio de confirmación",
    EventType.ADMIN_ALERT: "Alerta al administrador",
    EventType.NOTIFICATION_SENT: "Mensaje enviado",
    EventType.NOTIFICATION_FAILED: "Falla de envío de mensaje",
    EventType.SLA_BREACHED: "Plazo vencido",
    EventType.DUPLICATE_ANSWER_IGNORED: "Respuesta repetida o tardía ignorada",
    EventType.TICKET_CLOSED_BY_ADMIN: "Cierre excepcional del administrador",
    EventType.TICKET_ESCALATED: "Ticket escalado al administrador",
    EventType.ACCESS_DENIED: "Acceso denegado",
    EventType.ATTACHMENT_ADDED: "Foto adjunta",
}
# Color del punto de cada evento en la bitácora, con los mismos tonos de los estados:
# azul el avance, azul marino el cierre y rojo los problemas. Los demás van en gris.
EVENT_TONES = {
    EventType.TICKET_CREATED: "blue",
    EventType.TICKET_ASSIGNED: "blue",
    EventType.RESOLUTION_PROPOSED: "blue",
    EventType.CONFIRMATION_REQUESTED: "blue",
    EventType.CONFIRMATION_REMINDER: "blue",
    EventType.CONFIRMATION_ACCEPTED: "navy",
    EventType.TICKET_CLOSED_BY_ADMIN: "navy",
    EventType.CONFIRMATION_REJECTED: "red",
    EventType.TICKET_REOPENED: "red",
    EventType.TICKET_ESCALATED: "red",
    EventType.SLA_BREACHED: "red",
    EventType.NOTIFICATION_FAILED: "red",
    EventType.ACCESS_DENIED: "red",
}
MESSAGE_TYPE_LABELS = {
    MessageType.A1: "Ticket recibido",
    MessageType.A2: "Técnico asignado",
    MessageType.A3: "Pedido de confirmación",
    MessageType.A4: "Cierre confirmado",
    MessageType.A5: "Reapertura",
    MessageType.A6: "Falla de envío",
    MessageType.A7: "Recordatorio",
    MessageType.A8: "Aviso al técnico",
    MessageType.A9: "Plazo vencido al técnico",
    MessageType.A10: "Alerta al administrador",
}
NOTIFICATION_STATUS_LABELS = {
    NotificationStatus.PENDING: "En cola",
    NotificationStatus.SENT: "Enviado",
    NotificationStatus.DELIVERED: "Entregado",
    NotificationStatus.READ: "Leído",
    NotificationStatus.FAILED: "Falló",
    NotificationStatus.RETRYING: "Reintentando",
    NotificationStatus.SIMULATED: "Simulado",
}
SOURCE_LABELS = {
    "WEB": "web",
    "SIMULATOR": "simulador",
    "WHATSAPP": "WhatsApp",
    "TELEGRAM": "Telegram",
}
ALERT_REASONS = {
    AlertReason.SLA_BREACHED: "venció el plazo de primera atención",
    AlertReason.CONFIRMATION_PENDING: "el solicitante aún no confirma la solución",
    AlertReason.NO_ACTIVE_TECHNICIANS: "no hay técnicos activos para asignar",
    AlertReason.JOB_FAILED: "un trabajo automático agotó sus reintentos",
    AlertReason.TICKET_ESCALATED: "segunda reapertura del ticket",
}
FALLBACK_REASONS = {
    "timeout": "el proveedor no respondió a tiempo",
    "invalid_output": "la respuesta del proveedor no era válida",
    "provider_error": "el proveedor devolvió un error",
}


def local_datetime(value: datetime | None, fmt: str = "%d/%m/%Y %H:%M") -> str:
    """Fecha guardada en UTC mostrada en la zona horaria configurada (America/Lima)."""
    if value is None:
        return "—"
    return value.astimezone(ZoneInfo(get_settings().timezone)).strftime(fmt)


def initials(full_name: str | None) -> str:
    """Iniciales para el avatar del menú: «Ana Torres Ruiz» → «AR»."""
    words = (full_name or "").split()
    if not words:
        return "?"
    last = words[-1][0] if len(words) > 1 else ""
    return (words[0][0] + last).upper()


def _classification_summary(values: dict) -> str:
    """Resumen como «Seguridad · individual · alta → prioridad alta» o «sin clasificar»."""
    if not values.get("category"):
        return "sin clasificar"
    return (
        f"{CATEGORY_LABELS[Category(values['category'])]} · "
        f"{IMPACT_LABELS[Impact(values['impact'])].lower()} · "
        f"{URGENCY_LABELS[Urgency(values['urgency'])].lower()} → "
        f"prioridad {PRIORITY_LABELS[Priority(values['priority'])].lower()}"
    )


def describe_event(event: TicketEvent, users: dict[int, User]) -> str:
    """Detalle legible de un evento para la línea de tiempo."""
    details = event.safe_details_json or {}

    def name(user_id: object) -> str:
        user = users.get(user_id) if isinstance(user_id, int) else None
        return user.full_name if user else "—"

    match event.event_type:
        case EventType.TICKET_CREATED if details.get("room_code"):
            return f"Desde el QR del aula {details['room_code']}"
        case (
            EventType.TICKET_STATUS_CHANGED
            | EventType.TICKET_REOPENED
            | EventType.TICKET_CLOSED_BY_ADMIN
        ):
            text = f"{STATUS_LABELS.get(event.old_state, '—')} → {STATUS_LABELS[event.new_state]}"
            if details.get("reason"):
                text += f". Motivo: {details['reason']}"
            return text
        case EventType.TICKET_CLASSIFIED:
            priority = PRIORITY_LABELS.get(Priority(details["priority"]), details["priority"])
            text = (
                f"{CATEGORY_LABELS.get(Category(details['category']))} · "
                f"impacto {IMPACT_LABELS.get(Impact(details['impact'])).lower()} · "
                f"urgencia {URGENCY_LABELS.get(Urgency(details['urgency'])).lower()} → "
                f"prioridad {priority.lower()} ({details['provider']})"
            )
            if details.get("review_required"):
                text += ". Requiere revisión humana"
            return text
        case EventType.TICKET_ESCALATED:
            return (
                f"Se reabrió {details.get('reopen_count')} veces: "
                "queda marcado para seguimiento del administrador"
            )
        case EventType.CLASSIFICATION_FALLBACK:
            return FALLBACK_REASONS.get(details.get("reason"), str(details.get("reason")))
        case EventType.CLASSIFICATION_VALIDATED:
            return (
                f"Antes: {_classification_summary(details.get('previous') or {})}. "
                f"Ahora: {_classification_summary(details.get('new') or {})}"
            )
        case EventType.TICKET_ASSIGNED:
            return f"{name(details.get('technician_id'))}. Motivo: {details.get('reason', '—')}"
        case EventType.RESOLUTION_PROPOSED:
            return str(details.get("summary", ""))
        case EventType.CONFIRMATION_ACCEPTED | EventType.CONFIRMATION_REJECTED:
            return f"Respuesta por {SOURCE_LABELS.get(details.get('source'), '—')}"
        case EventType.DUPLICATE_ANSWER_IGNORED:
            return f"Respuesta por {SOURCE_LABELS.get(details.get('source'), '—')} sin efecto"
        case EventType.NOTIFICATION_SENT:
            message_type = MessageType(details["message_type"])
            return f"{message_type.value} · {MESSAGE_TYPE_LABELS[message_type]}"
        case EventType.NOTIFICATION_FAILED:
            return f"Intento {details.get('attempt')}: {details.get('error_code')}"
        case EventType.ADMIN_ALERT:
            if details.get("permanent"):
                # Falló al primer intento, no tiene sentido decir que agotó los reintentos (D-90)
                return "un trabajo automático falló y no se volverá a intentar"
            return ALERT_REASONS.get(details.get("reason"), str(details.get("reason")))
        case EventType.ACCESS_DENIED:
            role = ROLE_LABELS.get(details.get("actor_role"), "usuario").lower()
            return f"Un {role} intentó ver este ticket sin permiso (respuesta 403)"
        case EventType.ATTACHMENT_ADDED:
            size_kb = max(1, round(int(details.get("size_bytes", 0)) / 1024))
            kind = "PNG" if details.get("content_type") == "image/png" else "JPG"
            return f"Foto {kind} de {size_kb} KB"
        case _:
            return ""


def _label(labels: dict) -> object:
    def apply(value: object) -> str:
        if value is None:
            return "—"
        return labels.get(value, str(value))

    return apply


templates = Jinja2Templates(directory=TEMPLATES_DIR)
templates.env.filters["local_datetime"] = local_datetime
templates.env.filters["status_label"] = _label(STATUS_LABELS)
templates.env.filters["priority_label"] = _label(PRIORITY_LABELS)
templates.env.filters["role_label"] = _label(ROLE_LABELS)
templates.env.filters["category_label"] = _label(CATEGORY_LABELS)
templates.env.filters["impact_label"] = _label(IMPACT_LABELS)
templates.env.filters["urgency_label"] = _label(URGENCY_LABELS)
templates.env.filters["initials"] = initials
# Igual que permissions.is_admin; no se importa de ahí porque permissions depende de errors
templates.env.globals["is_admin"] = lambda user: user.role in ADMIN_ROLES
# Lo que usan los componentes de components/ui.html (etiquetas, prioridad y traza)
templates.env.globals["STATUS_TONES"] = STATUS_TONES
templates.env.globals["STATUS_STEPS"] = STATUS_STEPS
templates.env.globals["TRACE_STEPS"] = TRACE_STEPS
templates.env.globals["PRIORITY_LEVELS"] = PRIORITY_LEVELS
templates.env.globals["EVENT_TONES"] = EVENT_TONES
templates.env.globals["STATUS_LABELS"] = STATUS_LABELS
templates.env.filters["event_label"] = _label(EVENT_LABELS)
templates.env.filters["message_type_label"] = _label(MESSAGE_TYPE_LABELS)
templates.env.filters["notification_status_label"] = _label(NOTIFICATION_STATUS_LABELS)
templates.env.globals["Role"] = Role
templates.env.globals["PRIORITY_LABELS"] = PRIORITY_LABELS
templates.env.globals["CATEGORY_LABELS"] = CATEGORY_LABELS
templates.env.globals["IMPACT_LABELS"] = IMPACT_LABELS
templates.env.globals["URGENCY_LABELS"] = URGENCY_LABELS
templates.env.globals["describe_event"] = describe_event
templates.env.globals["SIMULATOR_ENABLED"] = get_settings().is_development
