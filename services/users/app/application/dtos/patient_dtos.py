"""DTOs de pacientes para registro, consulta, modificación y listados."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from services.users.app.domain.entities.patient import PatientStatus

_EMAIL_PATTERN = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_DNI_PATTERN = re.compile(r"^[0-9]{7}$")
_PHONE_PATTERN = re.compile(r"^[0-9]{10}$")
_MAX_TEXT_LENGTH = 255


def _normalize_required_text(value: str, field_name: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} must not be empty")
    if len(normalized) > _MAX_TEXT_LENGTH:
        raise ValueError(f"{field_name} must be at most {_MAX_TEXT_LENGTH} characters")
    return normalized


def _normalize_dni(value: str) -> str:
    normalized = value.strip()
    if len(normalized) > _MAX_TEXT_LENGTH:
        raise ValueError(f"dni must be at most {_MAX_TEXT_LENGTH} characters")
    if _DNI_PATTERN.fullmatch(normalized) is None:
        raise ValueError("dni must contain exactly 7 digits")
    return normalized


def _normalize_phone(value: str) -> str:
    normalized = value.strip()
    if len(normalized) > _MAX_TEXT_LENGTH:
        raise ValueError(f"phone must be at most {_MAX_TEXT_LENGTH} characters")
    if _PHONE_PATTERN.fullmatch(normalized) is None:
        raise ValueError("phone must contain exactly 10 digits")
    return normalized


def _normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    if not normalized:
        raise ValueError("email must not be empty")
    if len(normalized) > _MAX_TEXT_LENGTH:
        raise ValueError(f"email must be at most {_MAX_TEXT_LENGTH} characters")
    if any(character.isspace() for character in normalized):
        raise ValueError("email must not contain whitespace")
    if _EMAIL_PATTERN.fullmatch(normalized) is None:
        raise ValueError("email must have a valid format")
    return normalized


def _validate_date_of_birth(value: date) -> date:
    if value > datetime.now(UTC).date():
        raise ValueError("date_of_birth must not be in the future")
    return value


class RegisterPatientInput(BaseModel):
    """Datos de entrada para registrar un paciente."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    first_name: str = Field(alias="firstName")
    last_name: str = Field(alias="lastName")
    dni: str
    date_of_birth: date = Field(alias="dateOfBirth")
    phone: str
    email: str
    address: str
    linked_account_id: StrictInt | None = Field(
        default=None,
        alias="linkedAccountId",
        gt=0,
    )

    @field_validator("first_name")
    @classmethod
    def normalize_first_name(cls, value: str) -> str:
        return _normalize_required_text(value, "first_name")

    @field_validator("last_name")
    @classmethod
    def normalize_last_name(cls, value: str) -> str:
        return _normalize_required_text(value, "last_name")

    @field_validator("address")
    @classmethod
    def normalize_address(cls, value: str) -> str:
        return _normalize_required_text(value, "address")

    @field_validator("dni")
    @classmethod
    def normalize_dni(cls, value: str) -> str:
        return _normalize_dni(value)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return _normalize_phone(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value: date) -> date:
        return _validate_date_of_birth(value)


class UpdatePatientInput(BaseModel):
    """Datos de entrada para una modificación parcial de paciente."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    first_name: str | None = Field(default=None, alias="firstName")
    last_name: str | None = Field(default=None, alias="lastName")
    date_of_birth: date | None = Field(default=None, alias="dateOfBirth")
    phone: str | None = None
    email: str | None = None
    address: str | None = None

    @field_validator("first_name")
    @classmethod
    def normalize_first_name(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("first_name must not be null")
        return _normalize_required_text(value, "first_name")

    @field_validator("last_name")
    @classmethod
    def normalize_last_name(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("last_name must not be null")
        return _normalize_required_text(value, "last_name")

    @field_validator("date_of_birth")
    @classmethod
    def validate_date_of_birth(cls, value: date | None) -> date:
        if value is None:
            raise ValueError("date_of_birth must not be null")
        return _validate_date_of_birth(value)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("phone must not be null")
        return _normalize_phone(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("email must not be null")
        return _normalize_email(value)

    @field_validator("address")
    @classmethod
    def normalize_address(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("address must not be null")
        return _normalize_required_text(value, "address")

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> UpdatePatientInput:
        if not self.model_fields_set:
            raise ValueError("at least one field must be supplied")
        return self


class ChangePatientDniInput(BaseModel):
    """Datos de entrada para el cambio administrativo de DNI."""

    model_config = ConfigDict(extra="forbid")

    dni: str

    @field_validator("dni")
    @classmethod
    def normalize_dni(cls, value: str) -> str:
        return _normalize_dni(value)


class LinkAccountInput(BaseModel):
    """Datos de entrada para vincular una cuenta a un paciente."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    account_id: StrictInt = Field(alias="accountId", gt=0)


class SearchPatientsQuery(BaseModel):
    """Criterios opcionales de búsqueda de pacientes activos."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    dni: str | None = None
    first_name: str | None = Field(default=None, alias="firstName")
    last_name: str | None = Field(default=None, alias="lastName")

    @field_validator("dni")
    @classmethod
    def normalize_dni_query(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("first_name")
    @classmethod
    def normalize_first_name_query(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if len(normalized) > _MAX_TEXT_LENGTH:
            raise ValueError(f"first_name must be at most {_MAX_TEXT_LENGTH} characters")
        return normalized

    @field_validator("last_name")
    @classmethod
    def normalize_last_name_query(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if len(normalized) > _MAX_TEXT_LENGTH:
            raise ValueError(f"last_name must be at most {_MAX_TEXT_LENGTH} characters")
        return normalized


class ListPatientsQuery(BaseModel):
    """Opciones del listado de pacientes."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    include_inactive: bool = Field(default=False, alias="includeInactive")


class PatientOutput(BaseModel):
    """Representación pública de un paciente."""

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int
    first_name: str = Field(alias="firstName")
    last_name: str = Field(alias="lastName")
    dni: str
    date_of_birth: date = Field(alias="dateOfBirth")
    phone: str
    email: str
    address: str
    status: PatientStatus
    linked_account_ref: str | None = Field(default=None, alias="linkedAccountRef")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    deactivated_at: datetime | None = Field(default=None, alias="deactivatedAt")

    @field_validator("created_at", "updated_at", "deactivated_at")
    @classmethod
    def normalize_utc_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value.astimezone(UTC)
