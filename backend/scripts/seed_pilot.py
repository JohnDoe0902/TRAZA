"""Cuentas de solicitante para el piloto (13 y 14/12).

Uso: python -m backend.scripts.seed_pilot [--usuarios 8]

Crea piloto1@traza.test en adelante y pregunta la contraseña que usarán. Tiene que ser distinta de
SEED_PASSWORD, porque esa abre también la cuenta del administrador. No toca las que ya existen.
"""

import argparse
import getpass
import sys

from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.db import SessionLocal
from backend.core.security import MIN_PASSWORD_LENGTH, hash_password
from backend.models import User
from backend.models.enums import Role
from backend.repositories import unit_repository, user_repository

MIN_PASSWORD = MIN_PASSWORD_LENGTH


def password_problem(password: str, seed_password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Usa al menos {MIN_PASSWORD} caracteres."
    if password == seed_password:
        return "No uses SEED_PASSWORD: los participantes podrían entrar como administrador."
    return None


def create_accounts(db: Session, count: int, password: str) -> list[str]:
    """Devuelve los correos que se crearon ahora."""
    password_hash = hash_password(password)
    unit = unit_repository.get_default(db)
    created = []
    for number in range(1, count + 1):
        email = f"piloto{number}@traza.test"
        if user_repository.get_by_email(db, email):
            continue
        user_repository.add(
            db,
            User(
                full_name=f"Piloto {number}",
                email=email,
                password_hash=password_hash,
                role=Role.REQUESTER,
                unit_id=unit.id,
            ),
        )
        created.append(email)
    db.commit()
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Cuentas del piloto de TRAZA")
    parser.add_argument("--usuarios", type=int, default=8)
    args = parser.parse_args()

    seed = get_settings().seed_password
    password = getpass.getpass("Contraseña para las cuentas del piloto: ")
    problem = password_problem(password, seed.get_secret_value() if seed else "")
    if problem:
        print(problem)
        return 1
    with SessionLocal() as db:
        created = create_accounts(db, args.usuarios, password)
    print(f"Cuentas creadas: {', '.join(created) if created else 'ninguna, ya existían'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
