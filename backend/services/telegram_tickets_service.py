"""Consulta de tickets desde Telegram con /mis_tickets.

Usa la misma lista de la web así que respeta los permisos por objeto (regla 8).
El solicitante ve los suyos y el técnico los asignados. El administrador ve todos.
Primero van los abiertos y de los cerrados solo se dice cuántos hay.
"""

from collections.abc import Sequence

from sqlalchemy.orm import Session

from backend.core.templating import PRIORITY_LABELS, STATUS_LABELS
from backend.models import Ticket, User
from backend.models.enums import Role, TicketStatus
from backend.services import telegram_link_service, ticket_service
from backend.services.telegram_draft_service import NOT_LINKED_TEXT

MAX_LISTED = 10

HEADERS = {
    Role.REQUESTER: "📋 Tus solicitudes abiertas",
    Role.TECHNICIAN: "🛠️ Tickets asignados a ti",
    Role.ADMIN: "📋 Tickets abiertos de tu facultad",
    Role.SUPERADMIN: "📋 Tickets abiertos en TRAZA",
}
EMPTY_TEXTS = {
    Role.REQUESTER: "👌 No tienes solicitudes abiertas.\n\nPara registrar una escribe /nueva.",
    Role.TECHNICIAN: "👌 No tienes tickets abiertos asignados.",
    Role.ADMIN: "👌 No hay tickets abiertos en tu facultad.",
    Role.SUPERADMIN: "👌 No hay tickets abiertos.",
}
STATUS_ICONS = {
    TicketStatus.PENDIENTE: "⚪",
    TicketStatus.ASIGNADO: "🔵",
    TicketStatus.EN_PROCESO: "🟣",
    TicketStatus.PENDIENTE_CONFIRMACION: "🟡",
    TicketStatus.REABIERTO: "🔴",
    TicketStatus.CERRADO: "🟢",
}
NOT_CLASSIFIED = "sin clasificar"
MORE_TEXT = "… y {count} más."
CLOSED_TEXT = "Cerrados: {count}."
ANSWER_PENDING_TEXT = (
    "🟡 Tienes soluciones esperando tu respuesta. Usa los botones Sí / No del aviso."
)
WEB_TEXT = "El detalle completo está en la web de TRAZA."


def my_tickets_text(db: Session, chat_id: int) -> str:
    user = telegram_link_service.linked_user(db, chat_id)
    if user is None or not user.is_active:
        return NOT_LINKED_TEXT
    tickets = ticket_service.list_tickets_for_user(db, user)
    return render(user, tickets)


def render(user: User, tickets: Sequence[Ticket]) -> str:
    """Arma el texto. La lista ya viene de la más reciente a la más antigua."""
    open_tickets = [t for t in tickets if t.status != TicketStatus.CERRADO]
    closed = len(tickets) - len(open_tickets)
    if not open_tickets:
        footer = [CLOSED_TEXT.format(count=closed)] if closed else []
        return "\n\n".join([EMPTY_TEXTS[user.role], *footer])

    lines = [HEADERS[user.role], ""]
    lines += [_line(ticket) for ticket in open_tickets[:MAX_LISTED]]
    hidden = len(open_tickets) - MAX_LISTED
    if hidden > 0:
        lines.append(MORE_TEXT.format(count=hidden))

    footer = []
    if user.role == Role.REQUESTER and _waiting_answer(open_tickets):
        footer.append(ANSWER_PENDING_TEXT)
    if closed:
        footer.append(CLOSED_TEXT.format(count=closed))
    footer.append(WEB_TEXT)
    return "\n".join(lines) + "\n\n" + "\n".join(footer)


def _line(ticket: Ticket) -> str:
    priority = PRIORITY_LABELS[ticket.priority].lower() if ticket.priority else NOT_CLASSIFIED
    return (
        f"{STATUS_ICONS[ticket.status]} {ticket.public_code} · {ticket.title}\n"
        f"      {STATUS_LABELS[ticket.status]} · prioridad {priority}"
    )


def _waiting_answer(tickets: Sequence[Ticket]) -> bool:
    return any(t.status == TicketStatus.PENDIENTE_CONFIRMACION for t in tickets)
