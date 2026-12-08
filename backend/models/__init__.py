"""Modelos SQLAlchemy. Importarlos aquí registra todas las tablas en `Base.metadata`."""

from backend.models.assignment import Assignment
from backend.models.attachment import Attachment
from backend.models.base import Base
from backend.models.classification import Classification
from backend.models.confirmation import Confirmation
from backend.models.notification import Notification
from backend.models.outbox_job import OutboxJob
from backend.models.priority_rule import PriorityRule
from backend.models.room import Room
from backend.models.rule_change import RuleChange
from backend.models.sla_policy import SlaPolicy
from backend.models.ticket import Ticket, ticket_code_seq
from backend.models.ticket_event import TicketEvent
from backend.models.unit import Unit
from backend.models.user import User
from backend.models.worker_heartbeat import WorkerHeartbeat

__all__ = [
    "Assignment",
    "Attachment",
    "Base",
    "Classification",
    "Confirmation",
    "Notification",
    "OutboxJob",
    "PriorityRule",
    "Room",
    "RuleChange",
    "SlaPolicy",
    "Ticket",
    "TicketEvent",
    "Unit",
    "User",
    "WorkerHeartbeat",
    "ticket_code_seq",
]
