"""Autenticación de usuarios: contraseña (RF-01) y cuenta de Google @unmsm.edu.pe (A-9)."""

import logging
import secrets

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.errors import NotAuthenticated
from backend.core.security import DUMMY_PASSWORD_HASH, NO_LOCAL_PASSWORD, verify_password
from backend.integrations.base import GoogleIdentity, GoogleLogin, LoginProviderError
from backend.models import User
from backend.models.enums import Role
from backend.repositories import unit_repository, user_repository
from backend.services.uow import atomic

logger = logging.getLogger(__name__)

INVALID_CREDENTIALS = "Correo o contraseña incorrectos."
GOOGLE_FAILED = "No se pudo iniciar sesión con Google. Inténtalo de nuevo."
GOOGLE_WRONG_DOMAIN = "Solo se puede entrar con una cuenta @{domain}."
GOOGLE_INACTIVE = "Tu cuenta de TRAZA está desactivada. Consulta con el administrador."


def authenticate(db: Session, email: str, password: str) -> User:
    """Devuelve el usuario si las credenciales son válidas y está activo.

    El mensaje de error es el mismo en todos los casos para no revelar qué cuentas existen.
    """
    user = user_repository.get_by_email(db, email)
    if user is None:
        verify_password(DUMMY_PASSWORD_HASH, password)
        raise NotAuthenticated(INVALID_CREDENTIALS)
    if not verify_password(user.password_hash, password) or not user.is_active:
        raise NotAuthenticated(INVALID_CREDENTIALS)
    return user


def get_active_user(db: Session, user_id: int) -> User | None:
    user = user_repository.get_by_id(db, user_id)
    if user is None or not user.is_active:
        return None
    return user


def login_with_google(
    db: Session,
    provider: GoogleLogin,
    *,
    code: str,
    redirect_uri: str,
    expected_nonce: str,
    allowed_domain: str,
) -> User:
    """Usuario de la cuenta de Google con la que se volvió (D-97).

    Solo entran correos verificados de la cuenta institucional (`hd` igual al dominio). Si el
    correo ya está en TRAZA entra con su rol y su facultad; si no, se crea como solicitante de
    la facultad predeterminada, sin contraseña local. Nunca se crea un técnico ni un admin.
    """
    try:
        identity = provider.fetch_identity(code=code, redirect_uri=redirect_uri)
    except LoginProviderError as exc:
        logger.warning("El login con Google falló: %s", exc)
        raise NotAuthenticated(GOOGLE_FAILED) from exc
    if not identity.nonce or not secrets.compare_digest(
        identity.nonce.encode(), expected_nonce.encode()
    ):
        # Un id_token de otro inicio de sesión: posible repetición
        logger.warning("El login con Google volvió con un nonce que no corresponde")
        raise NotAuthenticated(GOOGLE_FAILED)
    email = identity.email.strip().lower()
    if not _institutional(identity, email, allowed_domain):
        # Sin el correo en el log: solo su dominio
        logger.info("Login con Google rechazado para el dominio %s", email.rpartition("@")[2])
        raise NotAuthenticated(GOOGLE_WRONG_DOMAIN.format(domain=allowed_domain))
    user = user_repository.get_by_email(db, email) or _create_requester(db, email, identity.name)
    if not user.is_active:
        raise NotAuthenticated(GOOGLE_INACTIVE)
    return user


def _institutional(identity: GoogleIdentity, email: str, domain: str) -> bool:
    """El correo y la cuenta son de la universidad, no solo terminan parecido."""
    local, at, email_domain = email.rpartition("@")
    return (
        identity.email_verified
        and (identity.hosted_domain or "").lower() == domain
        and bool(local)
        and at == "@"
        and "@" not in local
        and email_domain == domain
    )


def _create_requester(db: Session, email: str, name: str | None) -> User:
    full_name = (name or "").strip()[:120] or email.partition("@")[0]
    try:
        with atomic(db):
            user = user_repository.add(
                db,
                User(
                    full_name=full_name,
                    email=email,
                    password_hash=NO_LOCAL_PASSWORD,
                    role=Role.REQUESTER,
                    unit_id=unit_repository.get_default(db).id,
                ),
            )
    except IntegrityError:
        # La misma persona volvió dos veces a la vez: la cuenta ya la creó la otra
        existing = user_repository.get_by_email(db, email)
        if existing is None:
            raise
        return existing
    logger.info("Se creó el solicitante %s al entrar con Google por primera vez", user.id)
    return user
