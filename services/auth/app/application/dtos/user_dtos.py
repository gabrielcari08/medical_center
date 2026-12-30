"""DTOs de usuario para registro, perfil y administración de roles."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.domain.entities.user import Role


class RegisterUserInput(BaseModel):
    """Datos de entrada para el registro público de una cuenta."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("password")
    @classmethod
    def validate_password_policy(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("password must be at least 8 characters long")
        if not any(character.isalpha() for character in value):
            raise ValueError("password must contain at least one letter")
        if not any(character.isdigit() for character in value):
            raise ValueError("password must contain at least one number")
        return value


class UserProfileOutput(BaseModel):
    """Perfil básico de una cuenta autenticada."""

    model_config = ConfigDict(populate_by_name=True)

    id: int
    email: str
    role: Role
    created_at: datetime = Field(alias="createdAt")


class RegisterUserOutput(UserProfileOutput):
    """Respuesta pública del registro de usuario."""


class UserSummaryOutput(BaseModel):
    """Resumen de usuario expuesto en operaciones administrativas."""

    model_config = ConfigDict(populate_by_name=True)

    id: int
    email: str
    role: Role


class AssignRoleInput(BaseModel):
    """Datos de entrada para asignar un rol a un usuario."""

    model_config = ConfigDict(extra="forbid")

    role: Role
