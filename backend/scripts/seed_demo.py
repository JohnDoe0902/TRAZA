"""Datos de demostración: unos 40 tickets en estados variados (tarea A-6, D-67).

Uso: python -m backend.scripts.seed --demo

Cada ticket recorre el flujo real con los mismos servicios que la web y el worker (alta,
clasificación, asignación automática, transiciones, respuestas y escalamiento), así que su
bitácora es auténtica. Para que haya tickets con plazo vencido y otros al día se arma en dos
fases: primero los "antiguos", luego se revisan los plazos como si hubiera pasado una semana
y al final se crean los "recientes".

- Clasifica siempre con el mock (nunca llama a Gemini ni a OpenAI).
- No envía mensajes: los avisos quedan en la cola para el worker, por el canal configurado.
- Todos los datos son sintéticos.
"""

import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.integrations.mock_provider import MockProvider
from backend.integrations.rule_provider import RuleProvider
from backend.models import Ticket, User
from backend.models.enums import ConfirmationAnswer, ConfirmationSource, Role, TicketStatus
from backend.repositories import ticket_repository, user_repository
from backend.schemas.ticket import TicketCreate
from backend.services import (
    assignment_service,
    classification_service,
    confirmation_service,
    sla_service,
    ticket_service,
)

# Cuánto "tiempo pasa" entre la fase de antiguos y la de recientes al revisar los plazos
ELAPSED_FOR_OLD_TICKETS = timedelta(days=7)


class Scenario(StrEnum):
    """Hasta dónde avanza cada ticket de la demo."""

    SIN_CLASIFICAR = "sin_clasificar"  # recién creado, el worker aún no lo clasifica
    REVISION = "revision"  # seguridad: espera la validación del admin
    VALIDADO = "validado"  # seguridad validada por el admin y asignada
    ASIGNADO = "asignado"
    REASIGNADO = "reasignado"  # el admin lo pasó a otro técnico con motivo
    EN_PROCESO = "en_proceso"
    PENDIENTE_CONFIRMACION = "pendiente_confirmacion"
    CERRADO = "cerrado"
    REABIERTO = "reabierto"
    CERRADO_TRAS_REAPERTURA = "cerrado_tras_reapertura"
    ESCALADO = "escalado"  # dos "No": queda reabierto y escalado


@dataclass(frozen=True)
class DemoTicket:
    requester_email: str
    title: str
    description: str
    location: str | None
    scenario: Scenario


S1, S2, S3 = "solicitante1@traza.test", "solicitante2@traza.test", "solicitante3@traza.test"
S = Scenario

# Fase 1: tickets "antiguos". Tras ellos se revisan los plazos como si pasara una semana, así
# que los que aún no tenían primera atención quedan con plazo vencido.
OLD_TICKETS: tuple[DemoTicket, ...] = (
    DemoTicket(
        S1,
        "Proyector del aula 201 no enciende",
        "El proyector del aula 201 no enciende y hay clase a las 10.",
        "Aula 201",
        S.CERRADO,
    ),
    DemoTicket(
        S2,
        "Sin internet en la oficina de grados",
        "No hay internet en toda la oficina de grados y títulos desde la mañana.",
        "Oficina de grados",
        S.CERRADO,
    ),
    DemoTicket(
        S3,
        "Olvidé la contraseña del correo",
        "Olvidé la contraseña de mi cuenta de correo institucional y no puedo entrar.",
        None,
        S.CERRADO,
    ),
    DemoTicket(
        S1,
        "Mouse del laboratorio 2 no responde",
        "El mouse de la PC 12 del laboratorio 2 no responde.",
        "Laboratorio 2",
        S.CERRADO,
    ),
    DemoTicket(
        S2,
        "Instalar programa estadístico",
        "Necesito instalar un programa estadístico para el curso de investigación.",
        "Sala de docentes",
        S.CERRADO,
    ),
    DemoTicket(
        S3,
        "Monitor parpadea",
        "El monitor de mi escritorio parpadea cada pocos minutos.",
        "Secretaría académica",
        S.CERRADO,
    ),
    DemoTicket(
        S1,
        "Wifi inestable en el auditorio",
        "El wifi del auditorio se cae a cada rato durante las conferencias.",
        "Auditorio",
        S.REABIERTO,
    ),
    DemoTicket(
        S2,
        "Impresora atasca hojas",
        "La impresora de la oficina atasca las hojas en cada impresión.",
        "Oficina de bienestar",
        S.REABIERTO,
    ),
    DemoTicket(
        S3,
        "Sistema de matrícula no carga",
        "El sistema de matrícula no carga la lista de cursos desde ayer.",
        None,
        S.CERRADO_TRAS_REAPERTURA,
    ),
    DemoTicket(
        S1,
        "Teclado con teclas pegadas",
        "Varias teclas del teclado de la recepción están pegadas.",
        "Recepción",
        S.CERRADO_TRAS_REAPERTURA,
    ),
    DemoTicket(
        S2,
        "Red cableada del laboratorio 4 cae",
        "La red cableada de todo el laboratorio 4 se cae varias veces al día.",
        "Laboratorio 4",
        S.ESCALADO,
    ),
    DemoTicket(
        S3,
        "Cuenta bloqueada tras cambiar clave",
        "Mi cuenta se bloquea cada vez que cambio la contraseña.",
        None,
        S.ESCALADO,
    ),
    DemoTicket(
        S1,
        "Parlantes del aula 105 sin sonido",
        "Los parlantes del aula 105 no tienen sonido para las clases virtuales.",
        "Aula 105",
        S.ASIGNADO,
    ),
    DemoTicket(
        S2,
        "Sin acceso a la carpeta compartida",
        "Tres compañeros no tienen acceso a la carpeta compartida del área.",
        "Oficina de planificación",
        S.ASIGNADO,
    ),
    DemoTicket(
        S3,
        "PC de la biblioteca lenta",
        "La PC de consulta de la biblioteca está muy lenta.",
        "Biblioteca",
        S.ASIGNADO,
    ),
    DemoTicket(
        S1,
        "Mensaje con enlace sospechoso",
        "Recibí un mensaje con un enlace sospechoso que pedía mis credenciales.",
        None,
        S.REVISION,
    ),
    DemoTicket(
        S2,
        "Pantalla táctil del kiosco no responde",
        "La pantalla del kiosco de información no responde al tacto.",
        "Hall principal",
        S.PENDIENTE_CONFIRMACION,
    ),
    DemoTicket(
        S3,
        "No imprime en color",
        "La impresora de la dirección no imprime en color.",
        "Dirección",
        S.PENDIENTE_CONFIRMACION,
    ),
    DemoTicket(
        S1,
        "Actualizar navegador del laboratorio 1",
        "Hay que actualizar el navegador en todas las PC del laboratorio 1.",
        "Laboratorio 1",
        S.EN_PROCESO,
    ),
    DemoTicket(
        S2,
        "Cámara web no detectada",
        "La cámara web de la sala de reuniones no es detectada.",
        "Sala de reuniones",
        S.EN_PROCESO,
    ),
)

# Fase 2: tickets "recientes", creados después de la revisión de plazos: siguen al día.
RECENT_TICKETS: tuple[DemoTicket, ...] = (
    DemoTicket(
        S3,
        "Escáner no envía al correo",
        "El escáner no envía los documentos al correo.",
        "Mesa de partes",
        S.ASIGNADO,
    ),
    DemoTicket(
        S1,
        "Sin internet en el laboratorio 3",
        "El laboratorio 3 se quedó sin internet, tengo clase en una hora.",
        "Laboratorio 3",
        S.ASIGNADO,
    ),
    DemoTicket(
        S2,
        "Disco lleno en la PC de contabilidad",
        "La PC de contabilidad avisa que el disco está lleno.",
        "Contabilidad",
        S.ASIGNADO,
    ),
    DemoTicket(
        S3,
        "Licencia del antivirus vencida",
        "Aparece un aviso de licencia vencida del antivirus.",
        "Imagen institucional",
        S.EN_PROCESO,
    ),
    DemoTicket(
        S1,
        "Proyector con colores alterados",
        "El proyector del aula 302 muestra los colores alterados.",
        "Aula 302",
        S.EN_PROCESO,
    ),
    DemoTicket(
        S2,
        "Usuario sin permisos en el sistema de notas",
        "No tengo permisos para registrar notas en el sistema.",
        None,
        S.PENDIENTE_CONFIRMACION,
    ),
    DemoTicket(
        S3,
        "Cable de red dañado",
        "El cable de red de mi escritorio está dañado.",
        "Coordinación",
        S.PENDIENTE_CONFIRMACION,
    ),
    DemoTicket(
        S1,
        "Lentitud en la red del segundo piso",
        "La red del segundo piso está muy lenta en las tardes.",
        "Segundo piso",
        S.REASIGNADO,
    ),
    DemoTicket(
        S2,
        "Impresora sin tóner",
        "La impresora del área de tesis se quedó sin tóner.",
        "Unidad de tesis",
        S.REASIGNADO,
    ),
    DemoTicket(
        S3,
        "Correo con archivo sospechoso",
        "Llegó un correo con un archivo sospechoso que pide credenciales del banco.",
        None,
        S.VALIDADO,
    ),
    DemoTicket(
        S1,
        "Silla del laboratorio rota",
        "Una silla del laboratorio 5 está rota.",
        "Laboratorio 5",
        S.CERRADO,
    ),
    DemoTicket(
        S2,
        "Configurar firma en el correo",
        "Necesito configurar la firma institucional en mi correo.",
        None,
        S.CERRADO,
    ),
    DemoTicket(
        S3,
        "Extensión telefónica sin tono",
        "La extensión de la secretaría no tiene tono.",
        "Secretaría",
        S.CERRADO,
    ),
    DemoTicket(
        S1,
        "Pizarra digital descalibrada",
        "La pizarra digital del aula 210 está descalibrada.",
        "Aula 210",
        S.SIN_CLASIFICAR,
    ),
    DemoTicket(
        S2,
        "Error al abrir el sistema de trámites",
        "Me sale un error al abrir el sistema de tramites desde casa.",
        None,
        S.SIN_CLASIFICAR,
    ),
)

DEMO_TICKETS = OLD_TICKETS + RECENT_TICKETS

RESOLUTIONS = (
    "Se revisó el equipo, se reinició el servicio y se verificó que funcione.",
    "Se reemplazó la pieza dañada y se hicieron pruebas con el usuario.",
    "Se reconfiguró la conexión y se comprobó el acceso desde el equipo.",
    "Se restableció la cuenta y se confirmó el ingreso con el usuario.",
)


@dataclass
class DemoContext:
    users: dict[str, User]
    admin: User
    technicians: list[User]
    answer_counter: int = 0


def is_loaded(db: Session) -> bool:
    """La demo ya se cargó si existe su primer ticket."""
    return ticket_repository.exists_with_title(db, DEMO_TICKETS[0].title)


def seed_demo(db: Session) -> Counter[str] | None:
    """Carga la demo sobre los usuarios del seed. None si ya estaba cargada."""
    if is_loaded(db):
        return None
    context = _load_users(db)
    for spec in OLD_TICKETS:
        _create_and_advance(db, context, spec)
    sla_service.run_checks(db, now=utcnow() + ELAPSED_FOR_OLD_TICKETS)
    for spec in RECENT_TICKETS:
        _create_and_advance(db, context, spec)
    return Counter(spec.scenario.value for spec in DEMO_TICKETS)


def _load_users(db: Session) -> DemoContext:
    emails = {S1, S2, S3, "admin@traza.test", "tecnico1@traza.test", "tecnico2@traza.test"}
    users = {email: user_repository.get_by_email(db, email) for email in emails}
    missing = [email for email, user in users.items() if user is None]
    if missing:
        raise RuntimeError(f"Faltan usuarios del seed: {', '.join(sorted(missing))}")
    technicians = [u for u in users.values() if u.role == Role.TECHNICIAN]
    return DemoContext(users=users, admin=users["admin@traza.test"], technicians=technicians)


def _create_and_advance(db: Session, context: DemoContext, spec: DemoTicket) -> Ticket:
    requester = context.users[spec.requester_email]
    ticket = ticket_service.create_ticket(
        db,
        requester,
        TicketCreate(title=spec.title, description=spec.description, location=spec.location),
    )
    if spec.scenario == Scenario.SIN_CLASIFICAR:
        return ticket
    classify_and_assign(db, ticket)
    for step in steps_for(spec.scenario):
        step(db, context, ticket)
    return ticket


def classify_and_assign(db: Session, ticket: Ticket) -> None:
    correlation_id = uuid.uuid4()
    classification_service.classify_ticket(
        db, ticket.id, correlation_id, provider=MockProvider(), fallback=RuleProvider()
    )
    if not ticket.review_required:
        assignment_service.auto_assign(db, ticket.id, correlation_id)


# --- Pasos que componen cada escenario --------------------------------------------------------

Step = Callable[[Session, "DemoContext", Ticket], None]


def _technician(context: DemoContext, ticket: Ticket) -> User:
    return next(t for t in context.technicians if t.id == ticket.assigned_technician_id)


def _start(db: Session, context: DemoContext, ticket: Ticket) -> None:
    ticket_service.start_work(db, ticket, _technician(context, ticket))


def _resolve(db: Session, context: DemoContext, ticket: Ticket) -> None:
    text = RESOLUTIONS[(ticket.id + ticket.reopen_count) % len(RESOLUTIONS)]
    ticket_service.propose_resolution(db, ticket, _technician(context, ticket), text)


def _answer(value: ConfirmationAnswer) -> Step:
    def step(db: Session, context: DemoContext, ticket: Ticket) -> None:
        context.answer_counter += 1
        # Se alternan respuestas por la web y por el simulador
        if context.answer_counter % 2:
            source, event_id = ConfirmationSource.WEB, None
        else:
            source = ConfirmationSource.SIMULATOR
            event_id = f"demo-{ticket.id}-{ticket.reopen_count + 1}-{value.value}"
        confirmation_service.register_answer(
            db,
            ticket=ticket,
            responder=context.users[_requester_email(context, ticket)],
            answer=value,
            source=source,
            provider_event_id=event_id,
        )

    return step


def _requester_email(context: DemoContext, ticket: Ticket) -> str:
    return next(email for email, u in context.users.items() if u.id == ticket.requester_id)


def _reassign(db: Session, context: DemoContext, ticket: Ticket) -> None:
    other = next(t for t in context.technicians if t.id != ticket.assigned_technician_id)
    assignment_service.assign_ticket(
        db, ticket, context.admin, other.id, reason="Redistribución de carga del día"
    )


def _validate_and_assign(db: Session, context: DemoContext, ticket: Ticket) -> None:
    assert ticket.category and ticket.impact and ticket.urgency
    classification_service.validate_classification(
        db,
        ticket,
        context.admin,
        category=ticket.category,
        impact=ticket.impact,
        urgency=ticket.urgency,
    )
    assignment_service.auto_assign(db, ticket.id, uuid.uuid4())


YES, NO = ConfirmationAnswer.YES, ConfirmationAnswer.NO


def steps_for(scenario: Scenario) -> Sequence[Step]:
    resolve_cycle: tuple[Step, ...] = (_start, _resolve)
    return {
        Scenario.REVISION: (),
        Scenario.VALIDADO: (_validate_and_assign,),
        Scenario.ASIGNADO: (),
        Scenario.REASIGNADO: (_reassign,),
        Scenario.EN_PROCESO: (_start,),
        Scenario.PENDIENTE_CONFIRMACION: resolve_cycle,
        Scenario.CERRADO: (*resolve_cycle, _answer(YES)),
        Scenario.REABIERTO: (*resolve_cycle, _answer(NO)),
        Scenario.CERRADO_TRAS_REAPERTURA: (
            *resolve_cycle,
            _answer(NO),
            *resolve_cycle,
            _answer(YES),
        ),
        Scenario.ESCALADO: (*resolve_cycle, _answer(NO), *resolve_cycle, _answer(NO)),
    }[scenario]


def summary_by_status(db: Session) -> Counter[TicketStatus]:
    """Cuántos tickets hay en cada estado (para mostrar al terminar)."""
    return Counter(t.status for t in ticket_repository.list_tickets(db))
