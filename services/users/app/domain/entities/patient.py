"""Entidades y enumeraciones del dominio de usuarios."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import StrEnum

from services.users.app.domain.exceptions.patient_exceptions import (
    InvalidPatientDataException,
    PatientAlreadyActiveException,
    PatientAlreadyInactiveException,
    PatientInactiveException,
)

_EMAIL_PATTERN = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_DNI_PATTERN = re.compile(r"^[0-9]{7}$")
_PHONE_PATTERN = re.compile(r"^[0-9]{10}$")
_MAX_TEXT_LENGTH = 255
_MAX_REFERENCE_LENGTH = 64


class Role(StrEnum):
    """Roles soportados por el servicio de usuarios."""

    ADMIN = "admin"
    RECEPTIONIST = "receptionist"
    PATIENT = "patient"
    DOCTOR = "doctor"


class PatientStatus(StrEnum):
    """Estados posibles de un paciente."""

    ACTIVE = "active"
    INACTIVE = "inactive"


@dataclass
class Patient:
    """Registro de paciente con invariantes de dominio."""

    first_name: str
    last_name: str
    dni: str
    date_of_birth: date
    phone: str
    email: str
    address: str
    status: PatientStatus = PatientStatus.ACTIVE
    linked_account_id: int | None = None
    linked_account_ref: str | None = None
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deactivated_at: datetime | None = None

    def __post_init__(self) -> None:
        self._normalize_text_fields()
        self._validate_text_fields()
        self._validate_date_of_birth()
        self._validate_status()
        self._validate_link()
        self._validate_identity_and_timestamps()
        self._validate_deactivation_state()
        self._validate_timestamp_order()

    def _normalize_text_fields(self) -> None:
        for field_name in ("first_name", "last_name", "dni", "phone", "address"):
            raw_value = getattr(self, field_name)
            if not isinstance(raw_value, str):
                raise InvalidPatientDataException(f"{field_name} must be a string")
            setattr(self, field_name, raw_value.strip())
        if not isinstance(self.email, str):
            raise InvalidPatientDataException("email must be a string")
        self.email = self.email.strip().lower()

    def _validate_text_fields(self) -> None:
        for field_name in ("first_name", "last_name", "address"):
            raw_value = getattr(self, field_name)
            if not raw_value:
                raise InvalidPatientDataException(f"{field_name} must not be empty")
            if len(raw_value) > _MAX_TEXT_LENGTH:
                raise InvalidPatientDataException(
                    f"{field_name} must be at most {_MAX_TEXT_LENGTH} characters"
                )
        self._validate_bounded_format("dni", _DNI_PATTERN, "dni must contain exactly 7 digits")
        self._validate_bounded_format(
            "phone",
            _PHONE_PATTERN,
            "phone must contain exactly 10 digits",
        )
        if not self.email:
            raise InvalidPatientDataException("email must not be empty")
        if len(self.email) > _MAX_TEXT_LENGTH:
            raise InvalidPatientDataException(
                f"email must be at most {_MAX_TEXT_LENGTH} characters"
            )
        if any(character.isspace() for character in self.email):
            raise InvalidPatientDataException("email must not contain whitespace")
        if _EMAIL_PATTERN.fullmatch(self.email) is None:
            raise InvalidPatientDataException("email must have a valid format")

    def _validate_bounded_format(
        self,
        field_name: str,
        pattern: re.Pattern[str],
        message: str,
    ) -> None:
        raw_value = getattr(self, field_name)
        if len(raw_value) > _MAX_TEXT_LENGTH:
            raise InvalidPatientDataException(
                f"{field_name} must be at most {_MAX_TEXT_LENGTH} characters"
            )
        if pattern.fullmatch(raw_value) is None:
            raise InvalidPatientDataException(message)

    def _validate_date_of_birth(self) -> None:
        if not isinstance(self.date_of_birth, date) or isinstance(self.date_of_birth, datetime):
            raise InvalidPatientDataException("date_of_birth must be a date")
        if self.date_of_birth > datetime.now(UTC).date():
            raise InvalidPatientDataException("date_of_birth must not be in the future")

    def _validate_status(self) -> None:
        if not isinstance(self.status, PatientStatus):
            raise InvalidPatientDataException("status must be a valid PatientStatus")

    def _validate_link(self) -> None:
        has_id = self.linked_account_id is not None
        has_ref = self.linked_account_ref is not None
        if has_id != has_ref:
            raise InvalidPatientDataException(
                "linked_account_id and linked_account_ref must be set together"
            )
        if not has_id:
            return
        if (
            isinstance(self.linked_account_id, bool)
            or not isinstance(self.linked_account_id, int)
            or self.linked_account_id <= 0
        ):
            raise InvalidPatientDataException("linked_account_id must be a positive integer")
        if not isinstance(self.linked_account_ref, str) or not self.linked_account_ref.strip():
            raise InvalidPatientDataException("linked_account_ref must be a non-empty string")
        if len(self.linked_account_ref) > _MAX_REFERENCE_LENGTH:
            raise InvalidPatientDataException(
                f"linked_account_ref must be at most {_MAX_REFERENCE_LENGTH} characters"
            )

    def _validate_identity_and_timestamps(self) -> None:
        if self.id is not None:
            if isinstance(self.id, bool) or not isinstance(self.id, int):
                raise InvalidPatientDataException("id must be an integer")
            if self.id <= 0:
                raise InvalidPatientDataException("id must be positive")
        timestamps_are_unset = self.created_at is None and self.updated_at is None
        timestamps_are_set = self.created_at is not None and self.updated_at is not None
        if not timestamps_are_unset and not timestamps_are_set:
            raise InvalidPatientDataException("created_at and updated_at must be set together")
        if (self.id is None) != timestamps_are_unset:
            raise InvalidPatientDataException(
                "id, created_at, and updated_at must be all set or all unset"
            )
        for field_name in ("created_at", "updated_at", "deactivated_at"):
            value = getattr(self, field_name)
            if value is not None and not self._is_aware_datetime(value):
                raise InvalidPatientDataException(f"{field_name} must be timezone-aware")

    @staticmethod
    def _is_aware_datetime(value: object) -> bool:
        return (
            isinstance(value, datetime)
            and value.tzinfo is not None
            and value.utcoffset() is not None
        )

    def _validate_deactivation_state(self) -> None:
        if self.status is PatientStatus.ACTIVE and self.deactivated_at is not None:
            raise InvalidPatientDataException("active patients must not have deactivated_at")
        if self.status is PatientStatus.INACTIVE and self.deactivated_at is None:
            raise InvalidPatientDataException("inactive patients must have deactivated_at")

    def _validate_timestamp_order(self) -> None:
        if self.created_at is None or self.updated_at is None:
            return
        if self.updated_at < self.created_at:
            raise InvalidPatientDataException("updated_at must not be before created_at")
        if (
            self.status is PatientStatus.INACTIVE
            and self.deactivated_at is not None
            and self.deactivated_at < self.created_at
        ):
            raise InvalidPatientDataException("deactivated_at must not be before created_at")

    @classmethod
    def create_new(
        cls,
        *,
        first_name: str,
        last_name: str,
        dni: str,
        date_of_birth: date,
        phone: str,
        email: str,
        address: str,
        linked_account_id: int | None = None,
        linked_account_ref: str | None = None,
    ) -> Patient:
        """Crea un paciente activo sin persistir, con vínculo opcional."""
        return cls(
            first_name=first_name,
            last_name=last_name,
            dni=dni,
            date_of_birth=date_of_birth,
            phone=phone,
            email=email,
            address=address,
            status=PatientStatus.ACTIVE,
            linked_account_id=linked_account_id,
            linked_account_ref=linked_account_ref,
        )

    def update_personal_info(
        self,
        first_name: str,
        last_name: str,
        date_of_birth: date,
        phone: str,
        email: str,
        address: str,
        now: datetime,
    ) -> None:
        """Actualiza los datos personales de un paciente activo."""
        if self.status is PatientStatus.INACTIVE:
            raise PatientInactiveException("inactive patients cannot be modified")
        candidate = replace(
            self,
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            phone=phone,
            email=email,
            address=address,
            updated_at=now,
        )
        self.first_name = candidate.first_name
        self.last_name = candidate.last_name
        self.date_of_birth = candidate.date_of_birth
        self.phone = candidate.phone
        self.email = candidate.email
        self.address = candidate.address
        self.updated_at = candidate.updated_at

    def change_dni(self, new_dni: str, now: datetime) -> None:
        """Cambia el DNI validando su formato y refrescando updated_at."""
        if isinstance(new_dni, str) and new_dni.strip() == self.dni:
            return
        candidate = replace(self, dni=new_dni, updated_at=now)
        self.dni = candidate.dni
        self.updated_at = candidate.updated_at

    def deactivate(self, now: datetime) -> None:
        """Desactiva un paciente activo registrando el instante indicado."""
        if self.status is PatientStatus.INACTIVE:
            raise PatientAlreadyInactiveException("patient is already inactive")
        candidate = replace(
            self,
            status=PatientStatus.INACTIVE,
            deactivated_at=now,
            updated_at=now,
        )
        self.status = candidate.status
        self.deactivated_at = candidate.deactivated_at
        self.updated_at = candidate.updated_at

    def reactivate(self, now: datetime) -> None:
        """Reactiva un paciente inactivo limpiando deactivated_at."""
        if self.status is PatientStatus.ACTIVE:
            raise PatientAlreadyActiveException("patient is already active")
        candidate = replace(
            self,
            status=PatientStatus.ACTIVE,
            deactivated_at=None,
            updated_at=now,
        )
        self.status = candidate.status
        self.deactivated_at = candidate.deactivated_at
        self.updated_at = candidate.updated_at

    def link_account(
        self,
        account_id: int,
        reference: str,
        now: datetime,
    ) -> None:
        """Asocia o reemplaza la cuenta vinculada refrescando updated_at."""
        candidate = replace(
            self,
            linked_account_id=account_id,
            linked_account_ref=reference,
            updated_at=now,
        )
        self.linked_account_id = candidate.linked_account_id
        self.linked_account_ref = candidate.linked_account_ref
        self.updated_at = candidate.updated_at

    def unlink_account(self, now: datetime) -> None:
        """Elimina la asociación de cuenta únicamente cuando existe."""
        if self.linked_account_id is None:
            return
        candidate = replace(
            self,
            linked_account_id=None,
            linked_account_ref=None,
            updated_at=now,
        )
        self.linked_account_id = candidate.linked_account_id
        self.linked_account_ref = candidate.linked_account_ref
        self.updated_at = candidate.updated_at
