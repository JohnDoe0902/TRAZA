from pydantic import BaseModel, Field, field_validator


class RoomName(BaseModel):
    name: str = Field(min_length=3, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class RoomCreate(RoomName):
    """Un aula nueva (A-10). El código va en el QR, por eso solo letras, números y guiones."""

    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Z0-9-]+$")

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value
