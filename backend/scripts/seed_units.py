"""Demo con dos facultades y sus aulas (tarea A-12, D-98).

Uso: python -m backend.scripts.seed --demo   (se carga después de la demo de la FISI)

Agrega:
- Aulas de la FISI con su QR.
- La Facultad de Ciencias Físicas (FCF) con su administrador, un técnico, dos solicitantes,
  dos aulas y tickets en estados variados.
- Un ticket que un solicitante de la FISI registra desde el QR de un aula de la FCF: va a la
  facultad del aula (D-96).

Cada ticket recorre el flujo real con los mismos servicios que la web, igual que `seed_demo`.
Todos los datos son sintéticos y la clasificación usa el mock (nunca llama a Gemini).
"""

from collections import Counter
from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.core.security import hash_password
from backend.models import Room, Ticket, Unit, User
from backend.models.enums import Role
from backend.repositories import room_repository, unit_repository, user_repository
from backend.schemas.ticket import TicketCreate
from backend.scripts import seed_demo
from backend.scripts.seed_demo import Scenario
from backend.services import ticket_service

SECOND_UNIT_CODE = "FCF"
SECOND_UNIT_NAME = "Facultad de Ciencias Físicas"

# (código de la facultad, código del aula, nombre)
ROOMS: tuple[tuple[str, str, str], ...] = (
    ("FISI", "LAB-1", "Laboratorio de cómputo 1"),
    ("FISI", "LAB-3", "Laboratorio de cómputo 3"),
    ("FISI", "AULA-201", "Aula 201"),
    ("FISI", "AUD", "Auditorio"),
    (SECOND_UNIT_CODE, "LAB-OPT", "Laboratorio de óptica"),
    (SECOND_UNIT_CODE, "AULA-105", "Aula 105"),
)


@dataclass(frozen=True)
class UnitUser:
    full_name: str
    email: str
    role: Role


SECOND_UNIT_USERS: tuple[UnitUser, ...] = (
    UnitUser("Hugo Ramírez", "admin.fcf@traza.test", Role.ADMIN),
    UnitUser("Irene Castro", "tecnico.fcf@traza.test", Role.TECHNICIAN),
    UnitUser("Julio Vargas", "solicitante.fcf@traza.test", Role.REQUESTER),
    UnitUser("Karen Flores", "solicitante2.fcf@traza.test", Role.REQUESTER),
)


@dataclass(frozen=True)
class UnitTicket:
    requester_email: str
    title: str
    description: str
    location: str | None
    scenario: Scenario
    room: tuple[str, str] | None = None  # (facultad, aula) si se registró desde el QR


J, K, S1 = "solicitante.fcf@traza.test", "solicitante2.fcf@traza.test", "solicitante1@traza.test"
S = Scenario

SECOND_UNIT_TICKETS: tuple[UnitTicket, ...] = (
    UnitTicket(
        J,
        "Osciloscopio no conecta a la PC",
        "El osciloscopio del laboratorio de óptica no conecta con la PC por USB.",
        None,
        S.CERRADO,
        (SECOND_UNIT_CODE, "LAB-OPT"),
    ),
    UnitTicket(
        K,
        "Proyector del aula 105 sin imagen",
        "El proyector del aula 105 enciende pero no muestra imagen.",
        None,
        S.EN_PROCESO,
        (SECOND_UNIT_CODE, "AULA-105"),
    ),
    UnitTicket(
        J,
        "Licencia de software de simulación vencida",
        "La licencia del software de simulación de la sala de tesistas venció ayer.",
        "Sala de tesistas",
        S.PENDIENTE_CONFIRMACION,
    ),
    UnitTicket(
        K,
        "PC de secretaría se reinicia sola",
        "La PC de la secretaría de la escuela se reinicia sola varias veces al día.",
        "Secretaría de la escuela",
        S.REABIERTO,
    ),
    UnitTicket(
        J,
        "Instalar controlador de cámara",
        "Necesito el controlador de la cámara del laboratorio para el curso de óptica.",
        None,
        S.ASIGNADO,
        (SECOND_UNIT_CODE, "LAB-OPT"),
    ),
    UnitTicket(
        K,
        "Correo no sincroniza en el celular",
        "Mi correo institucional dejó de sincronizar en el celular desde el lunes.",
        None,
        S.SIN_CLASIFICAR,
    ),
    # Un alumno de la FISI que lleva un curso en la FCF reporta desde el QR del aula: el
    # ticket es de la FCF, la facultad que debe atenderlo (D-96).
    UnitTicket(
        S1,
        "Parlantes del laboratorio de óptica sin sonido",
        "Los parlantes del laboratorio de óptica no suenan durante la práctica.",
        None,
        S.ASIGNADO,
        (SECOND_UNIT_CODE, "LAB-OPT"),
    ),
)


def is_loaded(db: Session) -> bool:
    return unit_repository.get_by_code(db, SECOND_UNIT_CODE) is not None


def seed_units(db: Session, password: str) -> Counter[str] | None:
    """Carga aulas y la segunda facultad sobre el seed base. None si ya estaba cargada."""
    if is_loaded(db):
        return None
    unit = unit_repository.add(db, Unit(code=SECOND_UNIT_CODE, name=SECOND_UNIT_NAME))
    password_hash = hash_password(password)
    users: dict[str, User] = {}
    for data in SECOND_UNIT_USERS:
        users[data.email] = user_repository.add(
            db,
            User(
                full_name=data.full_name,
                email=data.email,
                password_hash=password_hash,
                role=data.role,
                unit_id=unit.id,
            ),
        )
    _add_rooms(db)
    db.commit()

    fisi_requester = user_repository.get_by_email(db, S1)
    if fisi_requester is None:
        raise RuntimeError(f"Falta el usuario del seed {S1}")
    users[S1] = fisi_requester
    admin = users["admin.fcf@traza.test"]
    technicians = [users["tecnico.fcf@traza.test"]]
    context = seed_demo.DemoContext(users=users, admin=admin, technicians=technicians)
    for spec in SECOND_UNIT_TICKETS:
        _create_and_advance(db, context, spec)
    return Counter(spec.scenario.value for spec in SECOND_UNIT_TICKETS)


def _add_rooms(db: Session) -> None:
    units = {unit.code: unit for unit in unit_repository.list_all(db)}
    for unit_code, code, name in ROOMS:
        unit = units[unit_code]
        if room_repository.get_by_code(db, unit.id, code) is None:
            room_repository.add(db, Room(unit_id=unit.id, code=code, name=name))


def _create_and_advance(db: Session, context: seed_demo.DemoContext, spec: UnitTicket) -> Ticket:
    room = room_repository.find_for_qr(db, *spec.room) if spec.room else None
    ticket = ticket_service.create_ticket(
        db,
        context.users[spec.requester_email],
        TicketCreate(title=spec.title, description=spec.description, location=spec.location),
        room=room,
    )
    if spec.scenario == Scenario.SIN_CLASIFICAR:
        return ticket
    seed_demo.classify_and_assign(db, ticket)
    for step in seed_demo.steps_for(spec.scenario):
        step(db, context, ticket)
    return ticket
