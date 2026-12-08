from pydantic import BaseModel, Field, field_validator

from backend.core.security import MIN_PASSWORD_LENGTH

# Comprobación simple: algo@dominio.ext, sin espacios. La de verdad es que el correo llegue
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UnitWithAdminCreate(BaseModel):
    """Una facultad nueva y su primer administrador (página /superadmin, A-8).

    Se quitan los espacios de los extremos de todo salvo la contraseña, que se guarda tal
    cual la escribió el superadmin.
    """

    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9-]+$")
    name: str = Field(min_length=3, max_length=120)
    admin_full_name: str = Field(min_length=3, max_length=120)
    admin_email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    admin_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("name", "admin_full_name", "admin_email", mode="before")
    @classmethod
    def strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("admin_email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()
