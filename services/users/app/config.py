"""Configuración del servicio de usuarios."""

from __future__ import annotations

from urllib.parse import quote, urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

USERS_DATABASE_NAME = "users_db"
JWT_ALGORITHM = "HS256"
_PLACEHOLDER_PREFIX = "change_me"


def _reject_placeholder(field_name: str, raw_value: str) -> None:
    if raw_value.startswith(_PLACEHOLDER_PREFIX):
        raise ValueError(f"{field_name} must not be a change_me placeholder")


def _validate_http_url(field_name: str, raw_value: str) -> str:
    normalized = raw_value.strip().rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http(s) URL")
    return normalized


class Settings(BaseSettings):
    """Configuración de ejecución del servicio de usuarios."""

    model_config = SettingsConfigDict(
        env_prefix="USERS_",
        extra="ignore",
        populate_by_name=True,
    )

    db_user: str = Field(min_length=1)
    db_password: SecretStr = Field(repr=False)
    db_host: str = Field(default="postgres", min_length=1)
    db_port: int = Field(default=5432, ge=1, le=65535)

    jwt_secret: SecretStr = Field(alias="AUTH_JWT_SECRET", repr=False)
    internal_service_token: SecretStr = Field(
        alias="INTERNAL_SERVICE_TOKEN",
        repr=False,
    )

    auth_base_url: str = Field(default="http://auth:8001")
    appointments_base_url: str | None = None
    auth_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    appointments_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    reconciliation_enabled: bool = True
    reconciliation_interval_seconds: int = Field(default=60, ge=5, le=3600)
    reconciliation_batch_size: int = Field(default=200, ge=1, le=500)

    @field_validator("db_user", "db_host")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be empty")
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

    @field_validator("auth_base_url")
    @classmethod
    def validate_auth_base_url(cls, value: str) -> str:
        return _validate_http_url("auth_base_url", value)

    @field_validator("appointments_base_url")
    @classmethod
    def validate_appointments_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_http_url("appointments_base_url", value)

    @property
    def database_url(self) -> str:
        """Construye la URL SQLAlchemy de conexión a users_db."""
        user = quote(self.db_user, safe="")
        password = quote(self.db_password.get_secret_value(), safe="")
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.db_host}:{self.db_port}/{USERS_DATABASE_NAME}"
        )
