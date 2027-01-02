"""Configuración del servicio de autenticación."""

from __future__ import annotations

from urllib.parse import quote

from pydantic import EmailStr, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.entities.user import Role

AUTH_DATABASE_NAME = "auth_db"
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TTL_MINUTES = 60
DEFAULT_USER_ROLE = Role.PATIENT

_PLACEHOLDER_PREFIX = "change_me"


def _reject_placeholder(field_name: str, raw_value: str) -> None:
    if raw_value.startswith(_PLACEHOLDER_PREFIX):
        raise ValueError(f"{field_name} must not be a change_me placeholder")


def _validate_password_policy(raw_value: str) -> None:
    if len(raw_value) < 8:
        raise ValueError("password must be at least 8 characters long")
    if not any(character.isalpha() for character in raw_value):
        raise ValueError("password must contain at least one letter")
    if not any(character.isdigit() for character in raw_value):
        raise ValueError("password must contain at least one number")


class Settings(BaseSettings):
    """Configuración de ejecución del servicio de autenticación."""

    model_config = SettingsConfigDict(
        env_prefix="AUTH_",
        extra="ignore",
        populate_by_name=True,
    )

    db_user: str = Field(min_length=1)
    db_password: SecretStr = Field(repr=False)
    db_host: str = Field(default="postgres", min_length=1)
    db_port: int = Field(default=5432, ge=1, le=65535)
    jwt_secret: SecretStr = Field(repr=False)
    internal_service_token: SecretStr = Field(
        alias="INTERNAL_SERVICE_TOKEN",
        repr=False,
    )

    @field_validator("db_user")
    @classmethod
    def validate_db_user(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("db_user must not be empty")
        return value

    @field_validator("db_host")
    @classmethod
    def validate_db_host(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("db_host must not be empty")
        return value

    @field_validator("db_password")
    @classmethod
    def validate_db_password(cls, value: SecretStr) -> SecretStr:
        raw_value = value.get_secret_value()
        if not raw_value:
            raise ValueError("db_password must not be empty")
        _reject_placeholder("db_password", raw_value)
        return value

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: SecretStr) -> SecretStr:
        raw_value = value.get_secret_value()
        _reject_placeholder("jwt_secret", raw_value)
        if len(raw_value) < 32:
            raise ValueError("jwt_secret must be at least 32 characters long")
        return value

    @field_validator("internal_service_token")
    @classmethod
    def validate_internal_service_token(cls, value: SecretStr) -> SecretStr:
        raw_value = value.get_secret_value()
        _reject_placeholder("internal_service_token", raw_value)
        if len(raw_value) < 32:
            raise ValueError("internal_service_token must be at least 32 characters long")
        return value

    @property
    def database_url(self) -> str:
        """Construye la URL SQLAlchemy de conexión a auth_db."""
        user = quote(self.db_user, safe="")
        password = quote(self.db_password.get_secret_value(), safe="")
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.db_host}:{self.db_port}/{AUTH_DATABASE_NAME}"
        )


class BootstrapAdminSettings(BaseSettings):
    """Credenciales del administrador inicial, usadas solo por la CLI."""

    model_config = SettingsConfigDict(env_prefix="AUTH_", extra="ignore")

    bootstrap_admin_email: EmailStr
    bootstrap_admin_password: SecretStr = Field(repr=False)

    @field_validator("bootstrap_admin_email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("bootstrap_admin_password")
    @classmethod
    def validate_bootstrap_admin_password(cls, value: SecretStr) -> SecretStr:
        raw_value = value.get_secret_value()
        _reject_placeholder("bootstrap_admin_password", raw_value)
        _validate_password_policy(raw_value)
        return value
