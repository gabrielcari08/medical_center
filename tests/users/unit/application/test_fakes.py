"""Pruebas de los fakes y fixtures compartidos para el servicio de usuarios."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from services.users.app.domain.entities.patient import Patient, PatientStatus, Role
from services.users.app.domain.exceptions.access_exceptions import (
    InvalidTokenException,
    TokenExpiredException,
)
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
    AppointmentsDirectoryUnavailableException,
)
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

FIXED_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _patient(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": "1234567",
        "date_of_birth": date(1990, 1, 15),
        "phone": "5551234567",
        "email": "ana@example.com",
        "address": "Calle Falsa 123",
    }
    values.update(overrides)
    return Patient(**values)  # type: ignore[arg-type]


def _new_patient(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": "1234567",
        "date_of_birth": date(1990, 1, 15),
        "phone": "5551234567",
        "email": "ana@example.com",
        "address": "Calle Falsa 123",
    }
    values.update(overrides)
    return Patient.create_new(**values)  # type: ignore[arg-type]


def test_fakes_implement_abstract_interfaces(
    patient_repository: PatientRepository,
    account_directory: AccountDirectory,
    appointments_directory: AppointmentsDirectory,
    reference_generator: OpaqueReferenceGenerator,
    clock: Clock,
    token_verifier: TokenVerifier,
) -> None:
    assert isinstance(patient_repository, PatientRepository)
    assert isinstance(account_directory, AccountDirectory)
    assert isinstance(appointments_directory, AppointmentsDirectory)
    assert isinstance(reference_generator, OpaqueReferenceGenerator)
    assert isinstance(clock, Clock)
    assert isinstance(token_verifier, TokenVerifier)


def test_patient_repository_seed_reads_list_search_and_recordings(
    patient_repository: PatientRepository,
) -> None:
    repository = patient_repository
    assert isinstance(repository, type(patient_repository))

    first = repository.seed(
        _patient(
            first_name="Zoe",
            last_name="Alvarez",
            dni="1000001",
            email="zoe@example.com",
            linked_account_id=20,
            linked_account_ref="ref-20",
        )
    )
    second = repository.seed(
        _patient(
            first_name="Ana",
            last_name="Alvarez",
            dni="1000002",
            email="ana2@example.com",
        )
    )
    inactive = repository.seed(
        _patient(
            first_name="Beto",
            last_name="Bravo",
            dni="1000003",
            email="beto@example.com",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
            linked_account_id=10,
            linked_account_ref="ref-10",
        )
    )

    assert first.id == 1
    assert second.id == 2
    assert inactive.id == 3
    assert first.created_at == FIXED_NOW
    assert first.updated_at == FIXED_NOW
    assert inactive.created_at == FIXED_NOW
    assert inactive.updated_at == FIXED_NOW

    first_copy = repository.get_by_id(1)
    assert first_copy is not None
    assert first_copy == first
    first_copy.first_name = "Mutated"
    reloaded = repository.get_by_id(1)
    assert reloaded is not None
    assert reloaded.first_name == "Zoe"
    assert repository.get_by_id(999) is None

    locked = repository.get_by_id_for_update(1)
    assert locked is not None
    assert locked.id == 1
    assert repository.get_by_id_for_update(999) is None
    assert repository.get_by_id_for_update_calls == [1, 999]
    assert repository.locked_patient_ids == [1]

    assert repository.get_by_dni("1000003") == inactive
    assert repository.get_by_dni("9999999") is None
    assert repository.get_by_linked_account_id(10) == inactive
    assert repository.get_by_linked_account_id(999) is None

    active_list = repository.list_all(False)
    assert [patient.id for patient in active_list] == [2, 1]
    all_list = repository.list_all(True)
    assert [patient.id for patient in all_list] == [2, 1, 3]
    assert repository.list_all_calls == [False, True]

    assert [patient.id for patient in repository.search(None, None, None)] == [2, 1]
    assert [patient.id for patient in repository.search(None, "AN", "alv")] == [2]
    assert repository.search("1000001", None, None)[0].id == 1
    assert repository.search("1000003", None, None) == []
    assert repository.search(None, "zzz", None) == []

    assert repository.list_linked_accounts() == [
        AccountLinkBinding(patient_id=1, account_id=20),
        AccountLinkBinding(patient_id=3, account_id=10),
    ]
    assert repository.list_linked_accounts_calls == 1

    assert repository.get_by_id_calls == [1, 1, 999]
    assert repository.get_by_dni_calls == ["1000003", "9999999"]
    assert repository.get_by_linked_account_id_calls == [10, 999]
    assert repository.search_calls == [
        (None, None, None),
        (None, "AN", "alv"),
        ("1000001", None, None),
        ("1000003", None, None),
        (None, "zzz", None),
    ]
    assert "get_by_id_for_update:1" in repository.call_order
    assert "list_linked_accounts" in repository.call_order


def test_patient_repository_add_save_duplicates_and_missing(
    patient_repository: PatientRepository,
) -> None:
    repository = patient_repository
    assert isinstance(repository, type(patient_repository))

    created = repository.add(
        _new_patient(linked_account_id=501, linked_account_ref="ref-501")
    )
    assert created.id == 1
    assert created.created_at == FIXED_NOW
    assert created.updated_at == FIXED_NOW
    assert len(repository.add_calls) == 1
    assert repository.add_calls[0].id is None
    created.first_name = "Mutated"
    persisted = repository.get_by_id(1)
    assert persisted is not None
    assert persisted.first_name == "Ana"

    with pytest.raises(ValueError):
        repository.add(persisted)

    with pytest.raises(DuplicateDniException):
        repository.add(
            _new_patient(dni="1234567", email="other@example.com")
        )
    with pytest.raises(AccountAlreadyLinkedException):
        repository.add(
            _new_patient(
                dni="7654321",
                email="third@example.com",
                linked_account_id=501,
                linked_account_ref="ref-501-new",
            )
        )

    repository.duplicate_dni_on_add = True
    with pytest.raises(DuplicateDniException):
        repository.add(_new_patient(dni="1111111", email="fourth@example.com"))
    repository.duplicate_dni_on_add = False
    repository.duplicate_linked_account_on_add = True
    with pytest.raises(AccountAlreadyLinkedException):
        repository.add(
            _new_patient(
                dni="2222222",
                email="fifth@example.com",
                linked_account_id=777,
                linked_account_ref="ref-777",
            )
        )
    repository.duplicate_linked_account_on_add = False

    saved = repository.save(
        replace(
            created,
            first_name="Ana Maria",
            updated_at=FIXED_NOW + timedelta(hours=1),
        )
    )
    assert saved.first_name == "Ana Maria"
    assert len(repository.save_calls) == 1
    assert repository.save_calls[0].first_name == "Ana Maria"

    other = repository.add(
        _new_patient(
            first_name="Luis",
            last_name="Lopez",
            dni="3333333",
            email="luis@example.com",
            linked_account_id=601,
            linked_account_ref="ref-601",
        )
    )
    assert other.id == 2
    conflict = replace(
        other,
        dni="1234567",
        updated_at=FIXED_NOW + timedelta(hours=1),
    )
    with pytest.raises(DuplicateDniException):
        repository.save(conflict)
    link_conflict = replace(
        other,
        linked_account_id=501,
        linked_account_ref="ref-501-other",
        updated_at=FIXED_NOW + timedelta(hours=1),
    )
    with pytest.raises(AccountAlreadyLinkedException):
        repository.save(link_conflict)

    repository.duplicate_dni_on_save = True
    with pytest.raises(DuplicateDniException):
        repository.save(other)
    repository.duplicate_dni_on_save = False
    repository.duplicate_linked_account_on_save = True
    with pytest.raises(AccountAlreadyLinkedException):
        repository.save(other)
    repository.duplicate_linked_account_on_save = False

    repository.not_found_on_save = True
    with pytest.raises(PatientNotFoundException):
        repository.save(other)
    repository.not_found_on_save = False

    missing = _patient(
        id=999,
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
    )
    with pytest.raises(PatientNotFoundException):
        repository.save(missing)
    with pytest.raises(PatientNotFoundException):
        repository.save(_new_patient())

    repository.missing_patient_ids.add(2)
    assert repository.get_by_id(2) is None
    with pytest.raises(PatientNotFoundException):
        repository.save(other)
    repository.missing_patient_ids.remove(2)
    assert repository.get_by_id(2) == other

    error = RuntimeError("add failed")
    repository.add_error = error
    with pytest.raises(RuntimeError, match="add failed"):
        repository.add(_new_patient(dni="4444444", email="sixth@example.com"))
    repository.add_error = None
    error = RuntimeError("save failed")
    repository.save_error = error
    with pytest.raises(RuntimeError, match="save failed"):
        repository.save(other)
    repository.save_error = None


def test_patient_repository_conditional_revoke_and_no_delete(
    patient_repository: PatientRepository,
) -> None:
    repository = patient_repository
    assert isinstance(repository, type(patient_repository))
    seeded = repository.seed(
        _patient(
            linked_account_id=800,
            linked_account_ref="ref-800",
        )
    )
    assert seeded.id is not None
    later = FIXED_NOW + timedelta(hours=1)

    assert repository.revoke_link_if_matches(seeded.id, 999, later) is False
    unchanged = repository.get_by_id(seeded.id)
    assert unchanged is not None
    assert unchanged.linked_account_id == 800
    assert unchanged.linked_account_ref == "ref-800"
    assert unchanged.updated_at == FIXED_NOW

    assert repository.revoke_link_if_matches(seeded.id, 800, later) is True
    cleared = repository.get_by_id(seeded.id)
    assert cleared is not None
    assert cleared.linked_account_id is None
    assert cleared.linked_account_ref is None
    assert cleared.updated_at == later
    assert cleared.first_name == "Ana"
    assert cleared.status is PatientStatus.ACTIVE

    assert repository.revoke_link_if_matches(seeded.id, 800, later) is False
    assert repository.revoke_link_if_matches(999, 800, later) is False
    assert repository.revoke_link_if_matches_calls == [
        (seeded.id, 999, later),
        (seeded.id, 800, later),
        (seeded.id, 800, later),
        (999, 800, later),
    ]
    assert not hasattr(repository, "delete")
    assert not hasattr(repository, "delete_by_id")


def test_fake_account_directory_lookup_errors_and_recordings(
    account_directory: AccountDirectory,
    account_descriptors: dict[int, AccountDescriptor],
) -> None:
    assert isinstance(account_directory, AccountDirectory)
    assert account_descriptors == {
        101: AccountDescriptor(account_id=101, has_patient_role=True),
        102: AccountDescriptor(account_id=102, has_patient_role=False),
    }
    assert account_directory.lookup([101, 102, 999]) == {
        101: account_descriptors[101],
        102: account_descriptors[102],
    }
    assert account_directory.lookup_calls == [[101, 102, 999]]

    account_directory.set_account(103, False)
    assert account_directory.lookup([103]) == {
        103: AccountDescriptor(account_id=103, has_patient_role=False)
    }
    error = AccountDirectoryUnavailableException("down")
    account_directory.error = error
    assert account_directory.lookup_error is error
    with pytest.raises(AccountDirectoryUnavailableException, match="down"):
        account_directory.lookup([101])
    account_directory.error = None
    assert account_directory.lookup([101]) == {101: account_descriptors[101]}


def test_fake_appointments_directory_configured_lists_and_errors(
    appointments_directory: AppointmentsDirectory,
    appointment_summaries: list[AppointmentSummary],
) -> None:
    assert isinstance(appointments_directory, AppointmentsDirectory)
    result = appointments_directory.list_for_patient(42, AppointmentOrder.ASC)
    assert result == appointment_summaries
    result.pop()
    assert appointments_directory.list_for_patient(42, AppointmentOrder.DESC) == (
        appointment_summaries
    )
    assert appointments_directory.list_for_patient(99, AppointmentOrder.ASC) == []
    assert appointments_directory.list_calls[:3] == [
        (42, AppointmentOrder.ASC),
        (42, AppointmentOrder.DESC),
        (99, AppointmentOrder.ASC),
    ]

    appointments_directory.set_for_patient(7, appointment_summaries[:1])
    assert appointments_directory.list_for_patient(7, AppointmentOrder.ASC) == (
        appointment_summaries[:1]
    )
    default_directory = type(appointments_directory)(appointment_summaries)
    assert default_directory.list_for_patient(999, AppointmentOrder.ASC) == (
        appointment_summaries
    )
    error = AppointmentsDirectoryUnavailableException("down")
    appointments_directory.error = error
    assert appointments_directory.lookup_error is error
    with pytest.raises(AppointmentsDirectoryUnavailableException, match="down"):
        appointments_directory.list_for_patient(42, AppointmentOrder.ASC)


def test_fake_reference_generator_sequence_and_fallback(
    reference_generator: OpaqueReferenceGenerator,
) -> None:
    assert isinstance(reference_generator, OpaqueReferenceGenerator)
    assert reference_generator.generate() == "opaque-ref-1"
    assert reference_generator.generate() == "opaque-ref-2"
    assert reference_generator.calls == 2
    assert reference_generator.generated == ["opaque-ref-1", "opaque-ref-2"]

    sequenced = type(reference_generator)(["first-ref", "second-ref"])
    assert sequenced.generate() == "first-ref"
    assert sequenced.generate() == "second-ref"
    assert sequenced.generate() == "opaque-ref-3"
    assert sequenced.generated == ["first-ref", "second-ref", "opaque-ref-3"]


def test_fixed_clock_returns_deterministic_aware_time(clock: Clock) -> None:
    assert isinstance(clock, Clock)
    assert clock.current == FIXED_NOW
    assert clock.now() == FIXED_NOW
    assert clock.calls == 1
    assert clock.now() == FIXED_NOW
    assert clock.calls == 2

    later = FIXED_NOW + timedelta(hours=2)
    clock.set(later)
    assert clock.now() == later
    clock.advance(timedelta(minutes=30))
    assert clock.now() == later + timedelta(minutes=30)

    with pytest.raises(ValueError):
        clock.set(datetime(2026, 1, 1, 12, 0))
    with pytest.raises(ValueError):
        type(clock)(datetime(2026, 1, 1, 12, 0))


def test_fake_token_verifier_payloads_errors_and_recordings(
    token_verifier: TokenVerifier,
    token_payload: TokenPayload,
) -> None:
    assert isinstance(token_verifier, TokenVerifier)
    assert token_payload == TokenPayload(
        account_id=42,
        role=Role.PATIENT,
        expires_at=FIXED_NOW + timedelta(hours=1),
    )
    assert token_verifier.verify("valid-token") == token_payload
    assert token_verifier.verify_calls == ["valid-token"]

    doctor_payload = replace(token_payload, account_id=7, role=Role.DOCTOR)
    token_verifier.register("doctor-token", doctor_payload)
    assert token_verifier.verify("doctor-token") == doctor_payload

    token_verifier.register_error("expired-token", TokenExpiredException())
    with pytest.raises(TokenExpiredException):
        token_verifier.verify("expired-token")
    with pytest.raises(InvalidTokenException):
        token_verifier.verify("unknown-token")

    default_verifier = type(token_verifier)(default_payload=token_payload)
    assert default_verifier.verify("anything") == token_payload
    assert default_verifier.verify_calls == ["anything"]
    assert token_verifier.verify_calls == [
        "valid-token",
        "doctor-token",
        "expired-token",
        "unknown-token",
    ]
