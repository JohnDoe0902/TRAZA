"""Crea un superadministrador (A-8). Pensado para el servidor, donde no se corre el seed.

Uso: python -m backend.scripts.create_superadmin --correo persona@unmsm.edu.pe --nombre "Nombre"

La contraseña se pide sin mostrarla en pantalla y nunca va en la línea de comandos.
"""

import argparse
import getpass
import re
import sys

from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.db import SessionLocal
from backend.core.security import MIN_PASSWORD_LENGTH, hash_password
from backend.models import User
from backend.models.enums import Role
from backend.repositories import user_repository
from backend.schemas.unit import EMAIL_PATTERN


def password_problem(password: str, seed_password: str) -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Usa al menos {MIN_PASSWORD_LENGTH} caracteres."
    if seed_password and password == seed_password:
        return "No uses SEED_PASSWORD: es la contraseña común de los usuarios de prueba."
    return None


def create_superadmin(db: Session, full_name: str, email: str, password: str) -> User:
    """Crea el superadmin sin facultad. Falla si el correo ya existe."""
    email = email.strip().lower()
    if user_repository.get_by_email(db, email) is not None:
        raise ValueError("Ya existe un usuario con ese correo.")
    user = user_repository.add(
        db,
        User(
            full_name=full_name.strip(),
            email=email,
            password_hash=hash_password(password),
            role=Role.SUPERADMIN,
            unit_id=None,
        ),
    )
    db.commit()
    return user


def main() -> int:
    parser = argparse.ArgumentParser(description="Crea un superadministrador de TRAZA")
    parser.add_argument("--correo", required=True)
    parser.add_argument("--nombre", required=True)
    args = parser.parse_args()

    if not re.fullmatch(EMAIL_PATTERN, args.correo.strip()):
        print("El correo no es válido.")
        return 1
    seed = get_settings().seed_password
    password = getpass.getpass("Contraseña del superadministrador: ")
    problem = password_problem(password, seed.get_secret_value() if seed else "")
    if problem:
        print(problem)
        return 1
    if getpass.getpass("Repítela: ") != password:
        print("Las contraseñas no coinciden.")
        return 1
    with SessionLocal() as db:
        try:
            create_superadmin(db, args.nombre, args.correo, password)
        except ValueError as exc:
            print(exc)
            return 1
    print("Superadministrador creado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
