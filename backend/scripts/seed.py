"""Datos de prueba de la sección 19.

Uso: python -m backend.scripts.seed          # usuarios y TRZ-0001 a TRZ-0005
     python -m backend.scripts.seed --demo   # además, 35 tickets de demostración, aulas con QR
                                             # y una segunda facultad (FCF) con 7 tickets

Todos los datos son sintéticos. Es idempotente: si ya hay usuarios, no hace nada.
"""

import argparse
import sys
from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.db import SessionLocal
from backend.core.security import hash_password
from backend.models import User
from backend.models.enums import Role
from backend.repositories import unit_repository, user_repository
from backend.schemas.ticket import TicketCreate
from backend.scripts import seed_demo, seed_units
from backend.services import ticket_service


@dataclass(frozen=True)
class SeedUser:
    full_name: str
    email: str
    role: Role
    phone_e164: str | None = None
    whatsapp_opt_in: bool = False
    is_active: bool = True


# Teléfonos ficticios. Los técnicos activos y el admin aceptan WhatsApp para ver en el simulador
# los avisos que les corresponden (por ejemplo A8, "el problema continúa").
SEED_USERS = (
    SeedUser("Ana Torres", "admin@traza.test", Role.ADMIN, "+51900000100", True),
    SeedUser("Bruno Salas", "tecnico1@traza.test", Role.TECHNICIAN, "+51900000011", True),
    SeedUser("Carla Ríos", "tecnico2@traza.test", Role.TECHNICIAN, "+51900000012", True),
    SeedUser("Diego Paredes", "tecnico3@traza.test", Role.TECHNICIAN, is_active=False),
    SeedUser("Elena Quispe", "solicitante1@traza.test", Role.REQUESTER, "+51900000001", True),
    SeedUser("Fernando Huamán", "solicitante2@traza.test", Role.REQUESTER, "+51900000002", True),
    SeedUser("Gabriela Lozano", "solicitante3@traza.test", Role.REQUESTER),
    # Sin facultad: ve todas y crea facultades nuevas (A-8)
    SeedUser("Sofía Medina", "superadmin@traza.test", Role.SUPERADMIN),
)

# (correo del solicitante, título, descripción, ubicación). Se registran en este orden para que
# reciban los códigos TRZ-0001 a TRZ-0005 de la tabla de la sección 19.
SEED_TICKETS = (
    (
        "solicitante1@traza.test",
        "Laboratorio 3 sin internet",
        "Laboratorio de cómputo 3 sin internet, tengo clase en una hora",
        "Laboratorio de cómputo 3",
    ),
    (
        "solicitante2@traza.test",
        "Impresora sin tinta",
        "Impresora personal sin tinta",
        "Oficina de coordinación académica",
    ),
    (
        "solicitante3@traza.test",
        "Sin acceso a la plataforma interna",
        "No puedo entrar a la plataforma interna",
        None,
    ),
    (
        "solicitante1@traza.test",
        "Sin acceso al sistema de trámites",
        "Tres compañeros sin acceso al sistema de trámites",
        "Oficina de trámite documentario",
    ),
    (
        "solicitante2@traza.test",
        "Correo sospechoso",
        "Posible exposición de credenciales por un correo sospechoso",
        None,
    ),
)


def seed(db: Session, password: str) -> bool:
    """Crea usuarios y tickets. Devuelve False si la base ya tenía usuarios."""
    if user_repository.count(db) > 0:
        return False

    password_hash = hash_password(password)
    unit = unit_repository.get_default(db)
    users: dict[str, User] = {}
    for data in SEED_USERS:
        users[data.email] = user_repository.add(
            db,
            User(
                full_name=data.full_name,
                email=data.email,
                password_hash=password_hash,
                phone_e164=data.phone_e164,
                role=data.role,
                whatsapp_opt_in=data.whatsapp_opt_in,
                is_active=data.is_active,
                unit_id=None if data.role == Role.SUPERADMIN else unit.id,
            ),
        )
    db.commit()

    for email, title, description, location in SEED_TICKETS:
        ticket_service.create_ticket(
            db,
            users[email],
            TicketCreate(title=title, description=description, location=location),
        )
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Datos de prueba de TRAZA")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="agrega tickets en estados variados, aulas y una segunda facultad para la demo",
    )
    args = parser.parse_args()

    settings = get_settings()
    if settings.seed_password is None or not settings.seed_password.get_secret_value():
        print("Falta SEED_PASSWORD en .env; es la contraseña común de los usuarios de prueba.")
        return 1
    if args.demo and not settings.is_development:
        print("Los datos de demostración solo se cargan con APP_ENV=development o test.")
        return 1
    with SessionLocal() as db:
        created = seed(db, settings.seed_password.get_secret_value())
        if created:
            print(f"Seed listo: {len(SEED_USERS)} usuarios y {len(SEED_TICKETS)} tickets.")
        else:
            print("La base ya tiene usuarios; no se crearon usuarios ni tickets base.")
        if args.demo:
            _load_demo(db)
            _load_units(db, settings.seed_password.get_secret_value())
    return 0


def _load_demo(db: Session) -> None:
    scenarios = seed_demo.seed_demo(db)
    if scenarios is None:
        print("La demo ya estaba cargada; no se creó nada.")
        return
    print(f"Demo lista: {sum(scenarios.values())} tickets nuevos.")
    for status, count in sorted(seed_demo.summary_by_status(db).items()):
        print(f"  {status.value:<24} {count}")
    print("Los avisos quedaron en la cola: corre el worker para enviarlos.")


def _load_units(db: Session, password: str) -> None:
    scenarios = seed_units.seed_units(db, password)
    if scenarios is None:
        print(f"La facultad {seed_units.SECOND_UNIT_CODE} ya existía; no se creó nada.")
        return
    print(
        f"Facultad {seed_units.SECOND_UNIT_CODE} lista: {len(seed_units.SECOND_UNIT_USERS)}"
        f" usuarios, {sum(scenarios.values())} tickets y {len(seed_units.ROOMS)} aulas en total."
    )


if __name__ == "__main__":
    sys.exit(main())
