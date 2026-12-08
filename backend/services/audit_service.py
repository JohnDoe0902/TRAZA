"""Registro de eventos de auditoría (regla 3). Siempre dentro de la transacción del cambio."""

import logging
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core.permissions import is_admin
from backend.models import Ticket, TicketEvent, User
from backend.models.enums import ActorType, EventType, TicketStatus
from backend.repositories import event_repository
from backend.services.uow import atomic

logger = logging.getLogger("traza.audit")

# Eventos que solo ve el administrador en la bitácora. Un intento de acceso indebido lleva
# el nombre de quien lo intentó, y el dueño del ticket no necesita verlo (D-64).
ADMIN_ONLY_EVENTS = frozenset({EventType.ACCESS_DENIED})


def record_event(
    db: Session,
    *,
    ticket: Ticket,
    event_type: EventType,
    actor: User | None,
    correlation_id: uuid.UUID,
    actor_type: ActorType | None = None,
    old_state: TicketStatus | None = None,
    new_state: TicketStatus | None = None,
    details: dict[str, Any] | None = None,
) -> TicketEvent:
    """Agrega un evento sin confirmar la transacción: quien llama hace el commit del cambio."""
    event = TicketEvent(
        ticket_id=ticket.id,
        event_type=event_type,
        actor_type=actor_type or (ActorType.USER if actor else ActorType.SYSTEM),
        actor_id=actor.id if actor else None,
        old_state=old_state,
        new_state=new_state,
        safe_details_json=details or {},
        correlation_id=correlation_id,
    )
    return event_repository.add(db, event)


def record_access_denied(db: Session, *, ticket: Ticket, user: User) -> None:
    """Deja evidencia de que alguien pidió un ticket que no puede ver (A-2, CP-03, RNF-11).

    Se confirma en su propia transacción porque la petición termina en 403 y no hay otro
    cambio que confirmar. El evento guarda solo quién lo intentó, su rol y cuándo; nada del
    ticket ajeno. Si guardarlo falla, el usuario recibe igual el 403.
    """
    # Se leen antes de escribir: si la escritura falla, la sesión se revierte y los objetos
    # quedan vencidos, y volver a leerlos podría fallar (D-64).
    user_id, role = user.id, user.role.value
    try:
        with atomic(db):
            record_event(
                db,
                ticket=ticket,
                event_type=EventType.ACCESS_DENIED,
                actor=user,
                correlation_id=uuid.uuid4(),
                details={"actor_role": role},
            )
    except SQLAlchemyError:
        logger.warning("No se pudo registrar ACCESS_DENIED del usuario %s", user_id)


def events_visible_to(
    db: Session, user: User, ticket: Ticket, event_type: EventType | None = None
) -> Sequence[TicketEvent]:
    """Bitácora del ticket en orden cronológico, sin los eventos que solo ve el admin."""
    events = event_repository.list_for_ticket(db, ticket.id, event_type=event_type)
    if is_admin(user):
        return events
    return [event for event in events if event.event_type not in ADMIN_ONLY_EVENTS]
