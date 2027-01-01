"""Fakes y fixtures compartidos para las pruebas del servicio de usuarios."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from services.users.app.domain.entities.patient import Patient, PatientStatus, Role
from services.users.app.domain.exceptions.access_exceptions import InvalidTokenException
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    DuplicateDniException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import (
    AccountLinkBinding,
    PatientRepository,
)
from services.users.app.domain.services.account_directory import (
    AccountDescriptor,
    AccountDirectory,
)
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentsDirectory,
    AppointmentSummary,
)
from services.users.app.domain.services.clock import Clock
from services.users.app.domain.services.reference_generator import OpaqueReferenceGenerator
from services.users.app.domain.services.token_verifier import TokenPayload, TokenVerifier

DEFAULT_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _normalize_aware_datetime(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


class FixedClock(Clock):
    """Reloj congelado y configurable para pruebas deterministas."""

    def __init__(self, current: datetime = DEFAULT_NOW) -> None:
        self._current = _normalize_aware_datetime(current, "current")
        self.calls = 0

    @property
    def current(self) -> datetime:
        return self._current

    def now(self) -> datetime:
        self.calls += 1
        return self._current

    def set(self, value: datetime) -> None:
        self._current = _normalize_aware_datetime(value, "value")

    def advance(self, delta: timedelta) -> None:
        self._current = self._current + delta


class FakeOpaqueReferenceGenerator(OpaqueReferenceGenerator):
    """Generador determinista con secuencia opcional y registro de llamadas."""

    def __init__(self, references: Sequence[str] | None = None) -> None:
        self.references = list(references) if references is not None else []
        self.calls = 0
        self.generated: list[str] = []

    def generate(self) -> str:
        if self.calls < len(self.references):
            reference = self.references[self.calls]
        else:
            reference = f"opaque-ref-{self.calls + 1}"
        self.calls += 1
        self.generated.append(reference)
        return reference


FakeReferenceGenerator = FakeOpaqueReferenceGenerator


class FakeAccountDirectory(AccountDirectory):
    """Directorio de cuentas en memoria con resultados configurables."""

    def __init__(
        self,
        accounts: Mapping[int, AccountDescriptor] | None = None,
    ) -> None:
        self.accounts: dict[int, AccountDescriptor] = dict(accounts or {})
        self.lookup_error: Exception | None = None
        self.lookup_calls: list[list[int]] = []

    @property
    def error(self) -> Exception | None:
        return self.lookup_error

    @error.setter
    def error(self, value: Exception | None) -> None:
        self.lookup_error = value

    def set_account(self, account_id: int, has_patient_role: bool) -> None:
        self.accounts[account_id] = AccountDescriptor(
            account_id=account_id,
            has_patient_role=has_patient_role,
        )

    def lookup(self, account_ids: Sequence[int]) -> dict[int, AccountDescriptor]:
        requested_ids = list(account_ids)
        self.lookup_calls.append(requested_ids)
        if self.lookup_error is not None:
            raise self.lookup_error
        return {
            account_id: self.accounts[account_id]
            for account_id in requested_ids
            if account_id in self.accounts
        }


class FakeAppointmentsDirectory(AppointmentsDirectory):
    """Directorio de citas en memoria con resultados configurables."""

    def __init__(
        self,
        appointments: (
            Sequence[AppointmentSummary]
            | Mapping[int, Sequence[AppointmentSummary]]
            | None
        ) = None,
    ) -> None:
        self.appointments_by_patient: dict[int, list[AppointmentSummary]] = {}
        self.default_appointments: list[AppointmentSummary] = []
        if isinstance(appointments, Mapping):
            for patient_id, items in appointments.items():
                self.appointments_by_patient[patient_id] = list(items)
        elif appointments is not None:
            self.default_appointments = list(appointments)
        self.lookup_error: Exception | None = None
        self.list_calls: list[tuple[int, AppointmentOrder]] = []

    @property
    def error(self) -> Exception | None:
        return self.lookup_error

    @error.setter
    def error(self, value: Exception | None) -> None:
        self.lookup_error = value

    def set_for_patient(
        self,
        patient_id: int,
        appointments: Sequence[AppointmentSummary],
    ) -> None:
        self.appointments_by_patient[patient_id] = list(appointments)

    def list_for_patient(
        self,
        patient_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummary]:
        self.list_calls.append((patient_id, order))
        if self.lookup_error is not None:
            raise self.lookup_error
        items = self.appointments_by_patient.get(
            patient_id,
            self.default_appointments,
        )
        return list(items)


class FakeTokenVerifier(TokenVerifier):
    """Verificador de tokens determinista con respuestas configurables."""

    def __init__(
        self,
        tokens: Mapping[str, TokenPayload] | None = None,
        default_payload: TokenPayload | None = None,
    ) -> None:
        self.tokens: dict[str, TokenPayload | Exception] = dict(tokens or {})
        self.default_payload = default_payload
        self.verify_calls: list[str] = []

    def register(self, token: str, payload: TokenPayload) -> None:
        self.tokens[token] = payload

    def register_error(self, token: str, error: Exception) -> None:
        self.tokens[token] = error

    def verify(self, token: str) -> TokenPayload:
        self.verify_calls.append(token)
        if token in self.tokens:
            response = self.tokens[token]
            if isinstance(response, Exception):
                raise response
            return response
        if self.default_payload is not None:
            return self.default_payload
        raise InvalidTokenException


class InMemoryPatientRepository(PatientRepository):
    """Repositorio de pacientes en memoria con llamadas y errores configurables."""

    def __init__(self, now: datetime = DEFAULT_NOW) -> None:
        self._now = _normalize_aware_datetime(now, "now")
        self._patients: dict[int, Patient] = {}
        self._next_id = 1
        self.get_by_id_calls: list[int] = []
        self.get_by_id_for_update_calls: list[int] = []
        self.locked_patient_ids: list[int] = []
        self.get_by_dni_calls: list[str] = []
        self.get_by_linked_account_id_calls: list[int] = []
        self.list_all_calls: list[bool] = []
        self.search_calls: list[tuple[str | None, str | None, str | None]] = []
        self.list_linked_accounts_calls = 0
        self.add_calls: list[Patient] = []
        self.save_calls: list[Patient] = []
        self.revoke_link_if_matches_calls: list[tuple[int, int, datetime]] = []
        self.call_order: list[str] = []
        self.missing_patient_ids: set[int] = set()
        self.duplicate_dni_on_add = False
        self.duplicate_linked_account_on_add = False
        self.duplicate_dni_on_save = False
        self.duplicate_linked_account_on_save = False
        self.not_found_on_save = False
        self.add_error: Exception | None = None
        self.save_error: Exception | None = None

    @property
    def now(self) -> datetime:
        return self._now

    def set_now(self, value: datetime) -> None:
        self._now = _normalize_aware_datetime(value, "value")

    def seed(self, patient: Patient) -> Patient:
        if patient.id is None:
            patient_id = self._next_id
            created_at, updated_at = self._timestamps_for_new(patient)
            persisted = replace(
                patient,
                id=patient_id,
                created_at=created_at,
                updated_at=updated_at,
            )
        else:
            persisted = replace(patient)
        patient_id = persisted.id
        if patient_id is None:
            raise ValueError("seeded patient must have a generated id")
        self._patients[patient_id] = replace(persisted)
        self._next_id = max(self._next_id, patient_id + 1)
        return replace(persisted)

    def seed_patient(self, patient: Patient) -> Patient:
        return self.seed(patient)

    def _timestamps_for_new(self, patient: Patient) -> tuple[datetime, datetime]:
        timestamp = self._now
        if patient.deactivated_at is not None and patient.deactivated_at < timestamp:
            timestamp = patient.deactivated_at
        return timestamp, timestamp

    def _dni_exists(self, dni: str, exclude_id: int | None = None) -> bool:
        return any(
            patient.dni == dni and patient_id != exclude_id
            for patient_id, patient in self._patients.items()
        )

    def _linked_account_exists(
        self,
        account_id: int,
        exclude_id: int | None = None,
    ) -> bool:
        return any(
            patient.linked_account_id == account_id and patient_id != exclude_id
            for patient_id, patient in self._patients.items()
        )

    def _visible_patients(self) -> list[tuple[int, Patient]]:
        return [
            (patient_id, patient)
            for patient_id, patient in self._patients.items()
            if patient_id not in self.missing_patient_ids
        ]

    @staticmethod
    def _sort_key(item: tuple[int, Patient]) -> tuple[str, str, int]:
        patient_id, patient = item
        return (
            patient.last_name.lower(),
            patient.first_name.lower(),
            patient_id,
        )

    def get_by_id(self, patient_id: int) -> Patient | None:
        self.get_by_id_calls.append(patient_id)
        self.call_order.append(f"get_by_id:{patient_id}")
        if patient_id in self.missing_patient_ids:
            return None
        patient = self._patients.get(patient_id)
        return replace(patient) if patient is not None else None

    def get_by_id_for_update(self, patient_id: int) -> Patient | None:
        self.get_by_id_for_update_calls.append(patient_id)
        self.call_order.append(f"get_by_id_for_update:{patient_id}")
        if patient_id in self.missing_patient_ids:
            return None
        patient = self._patients.get(patient_id)
        if patient is None:
            return None
        self.locked_patient_ids.append(patient_id)
        return replace(patient)

    def get_by_dni(self, dni: str) -> Patient | None:
        self.get_by_dni_calls.append(dni)
        self.call_order.append(f"get_by_dni:{dni}")
        for _, patient in self._visible_patients():
            if patient.dni == dni:
                return replace(patient)
        return None

    def get_by_linked_account_id(self, account_id: int) -> Patient | None:
        self.get_by_linked_account_id_calls.append(account_id)
        self.call_order.append(f"get_by_linked_account_id:{account_id}")
        for _, patient in self._visible_patients():
            if patient.linked_account_id == account_id:
                return replace(patient)
        return None

    def list_all(self, include_inactive: bool) -> list[Patient]:
        self.list_all_calls.append(include_inactive)
        self.call_order.append(f"list_all:{include_inactive}")
        patients = [
            (patient_id, patient)
            for patient_id, patient in self._visible_patients()
            if include_inactive or patient.status is PatientStatus.ACTIVE
        ]
        return [replace(patient) for _, patient in sorted(patients, key=self._sort_key)]

    def search(
        self,
        dni: str | None,
        first_name: str | None,
        last_name: str | None,
    ) -> list[Patient]:
        self.search_calls.append((dni, first_name, last_name))
        self.call_order.append(f"search:{dni}:{first_name}:{last_name}")
        matches = []
        for patient_id, patient in self._visible_patients():
            if patient.status is not PatientStatus.ACTIVE:
                continue
            if dni is not None and patient.dni != dni:
                continue
            if (
                first_name is not None
                and first_name.lower() not in patient.first_name.lower()
            ):
                continue
            if (
                last_name is not None
                and last_name.lower() not in patient.last_name.lower()
            ):
                continue
            matches.append((patient_id, patient))
        return [replace(patient) for _, patient in sorted(matches, key=self._sort_key)]

    def list_linked_accounts(self) -> list[AccountLinkBinding]:
        self.list_linked_accounts_calls += 1
        self.call_order.append("list_linked_accounts")
        return [
            AccountLinkBinding(
                patient_id=patient_id,
                account_id=patient.linked_account_id,
            )
            for patient_id, patient in sorted(self._visible_patients())
            if patient.linked_account_id is not None
        ]

    def add(self, patient: Patient) -> Patient:
        self.add_calls.append(replace(patient))
        self.call_order.append(f"add:{patient.dni}")
        if self.add_error is not None:
            raise self.add_error
        if (
            patient.id is not None
            or patient.created_at is not None
            or patient.updated_at is not None
        ):
            raise ValueError("a new patient must not have id or timestamps")
        if self.duplicate_dni_on_add or self._dni_exists(patient.dni):
            raise DuplicateDniException
        if patient.linked_account_id is not None and (
            self.duplicate_linked_account_on_add
            or self._linked_account_exists(patient.linked_account_id)
        ):
            raise AccountAlreadyLinkedException

        patient_id = self._next_id
        created_at, updated_at = self._timestamps_for_new(patient)
        persisted = replace(
            patient,
            id=patient_id,
            created_at=created_at,
            updated_at=updated_at,
        )
        self._patients[patient_id] = replace(persisted)
        self._next_id += 1
        return replace(persisted)

    def save(self, patient: Patient) -> Patient:
        self.save_calls.append(replace(patient))
        self.call_order.append(f"save:{patient.id}")
        if self.save_error is not None:
            raise self.save_error
        if (
            self.not_found_on_save
            or patient.id is None
            or patient.id in self.missing_patient_ids
            or patient.id not in self._patients
        ):
            raise PatientNotFoundException
        if self.duplicate_dni_on_save or self._dni_exists(
            patient.dni,
            exclude_id=patient.id,
        ):
            raise DuplicateDniException
        if patient.linked_account_id is not None and (
            self.duplicate_linked_account_on_save
            or self._linked_account_exists(
                patient.linked_account_id,
                exclude_id=patient.id,
            )
        ):
            raise AccountAlreadyLinkedException
        self._patients[patient.id] = replace(patient)
        return replace(patient)

    def revoke_link_if_matches(
        self,
        patient_id: int,
        account_id: int,
        now: datetime,
    ) -> bool:
        self.revoke_link_if_matches_calls.append((patient_id, account_id, now))
        self.call_order.append(
            f"revoke_link_if_matches:{patient_id}:{account_id}"
        )
        if patient_id in self.missing_patient_ids:
            return False
        patient = self._patients.get(patient_id)
        if patient is None or patient.linked_account_id != account_id:
            return False
        persisted = replace(
            patient,
            linked_account_id=None,
            linked_account_ref=None,
            updated_at=now,
        )
        self._patients[patient_id] = replace(persisted)
        return True


@pytest.fixture
def patient_repository() -> InMemoryPatientRepository:
    """Repositorio de pacientes en memoria vacío."""
    return InMemoryPatientRepository()


@pytest.fixture
def account_descriptors() -> dict[int, AccountDescriptor]:
    """Descriptores de cuenta de ejemplo con y sin rol patient."""
    return {
        101: AccountDescriptor(account_id=101, has_patient_role=True),
        102: AccountDescriptor(account_id=102, has_patient_role=False),
    }


@pytest.fixture
def account_directory(
    account_descriptors: dict[int, AccountDescriptor],
) -> FakeAccountDirectory:
    """Directorio de cuentas en memoria con los descriptores de ejemplo."""
    return FakeAccountDirectory(account_descriptors)


@pytest.fixture
def appointment_summaries() -> list[AppointmentSummary]:
    """Lista de citas de ejemplo para el paciente 42."""
    return [
        AppointmentSummary(
            appointment_id=9001,
            scheduled_at=datetime(2026, 2, 20, 15, 30, tzinfo=UTC),
            status="scheduled",
            doctor_id=7,
            doctor_full_name="Ana Torres",
            specialty_name="Cardiology",
            patient_id=42,
        ),
        AppointmentSummary(
            appointment_id=9002,
            scheduled_at=datetime(2026, 2, 21, 10, 0, tzinfo=UTC),
            status="completed",
            doctor_id=8,
            doctor_full_name="Luis Perez",
            specialty_name="Dermatology",
            patient_id=42,
        ),
    ]


@pytest.fixture
def appointments_directory(
    appointment_summaries: list[AppointmentSummary],
) -> FakeAppointmentsDirectory:
    """Directorio de citas en memoria con la lista de ejemplo del paciente 42."""
    return FakeAppointmentsDirectory({42: appointment_summaries})


@pytest.fixture
def reference_generator() -> FakeOpaqueReferenceGenerator:
    """Generador de referencias opacas determinista."""
    return FakeOpaqueReferenceGenerator()


@pytest.fixture
def clock() -> FixedClock:
    """Reloj congelado en DEFAULT_NOW."""
    return FixedClock(DEFAULT_NOW)


@pytest.fixture
def token_payload() -> TokenPayload:
    """Payload de token de paciente válido de ejemplo."""
    return TokenPayload(
        account_id=42,
        role=Role.PATIENT,
        expires_at=DEFAULT_NOW + timedelta(hours=1),
    )


@pytest.fixture
def token_verifier(token_payload: TokenPayload) -> FakeTokenVerifier:
    """Verificador con el token 'valid-token' asociado al payload de ejemplo."""
    return FakeTokenVerifier({"valid-token": token_payload})
