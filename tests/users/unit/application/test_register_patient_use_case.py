"""Pruebas del caso de uso de registro de pacientes."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from services.users.app.application.dtos.patient_dtos import RegisterPatientInput
from services.users.app.application.use_cases.patient.register_patient_use_case import (
    RegisterPatientUseCase,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    AccountNotEligibleException,
    DuplicateDniException,
    InvalidPatientDataException,
)
from tests.users.conftest import (
    FakeAccountDirectory,
    FakeOpaqueReferenceGenerator,
    InMemoryPatientRepository,
)

FIXED_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _input(**overrides: object) -> RegisterPatientInput:
    values: dict[str, object] = {
        "firstName": " Ana ",
        "lastName": " Garcia ",
        "dni": " 1234567 ",
        "dateOfBirth": date(1990, 1, 15),
        "phone": " 5551234567 ",
        "email": "  ANA@EXAMPLE.COM  ",
        "address": " Calle Falsa 123 ",
    }
    values.update(overrides)
    return RegisterPatientInput.model_validate(values)


def _patient(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "first_name": "Existing",
        "last_name": "Patient",
        "dni": "7654321",
        "date_of_birth": date(1980, 5, 20),
        "phone": "5559876543",
        "email": "existing@example.com",
        "address": "Avenida Uno 456",
    }
    values.update(overrides)
    return Patient.create_new(**values)  # type: ignore[arg-type]


def _use_case(
    repository: InMemoryPatientRepository,
    directory: FakeAccountDirectory,
    generator: FakeOpaqueReferenceGenerator,
) -> RegisterPatientUseCase:
    return RegisterPatientUseCase(
        patient_repository=repository,
        account_directory=directory,
        reference_generator=generator,
    )


def test_register_unlinked_patient_normalizes_and_persists_successfully(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    output = use_case.execute(_input())

    assert output.id == 1
    assert output.first_name == "Ana"
    assert output.last_name == "Garcia"
    assert output.dni == "1234567"
    assert output.date_of_birth == date(1990, 1, 15)
    assert output.phone == "5551234567"
    assert output.email == "ana@example.com"
    assert output.address == "Calle Falsa 123"
    assert output.status is PatientStatus.ACTIVE
    assert output.linked_account_ref is None
    assert output.created_at == FIXED_NOW
    assert output.updated_at == FIXED_NOW
    assert output.deactivated_at is None

    assert patient_repository.get_by_dni_calls == ["1234567"]
    assert len(patient_repository.add_calls) == 1
    added = patient_repository.add_calls[0]
    assert added.id is None
    assert added.first_name == "Ana"
    assert added.linked_account_id is None
    assert added.linked_account_ref is None
    assert patient_repository.save_calls == []
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0

    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.email == "ana@example.com"
    assert stored.status is PatientStatus.ACTIVE
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert serialized["linkedAccountRef"] is None
    assert "linked_account_id" not in output.model_dump()


def test_register_allows_patients_to_share_email_and_phone(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Ana",
            last_name="Garcia",
            dni="1000001",
            email="ana@example.com",
            phone="5551234567",
        )
    )
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    output = use_case.execute(
        _input(
            dni="1000002",
            email="ana@example.com",
            phone="5551234567",
        )
    )

    assert output.id == 2
    assert output.dni == "1000002"
    assert output.email == "ana@example.com"
    assert output.phone == "5551234567"


def test_register_linked_patient_verifies_account_and_stores_reference(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    output = use_case.execute(_input(linkedAccountId=101))

    assert output.linked_account_ref == "opaque-ref-1"
    assert patient_repository.get_by_dni_calls == ["1234567"]
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 1
    assert reference_generator.generated == ["opaque-ref-1"]
    assert len(patient_repository.add_calls) == 1
    added = patient_repository.add_calls[0]
    assert added.linked_account_id == 101
    assert added.linked_account_ref == "opaque-ref-1"
    assert patient_repository.save_calls == []

    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id == 101
    assert stored.linked_account_ref == "opaque-ref-1"
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert serialized["linkedAccountRef"] == "opaque-ref-1"


def test_register_duplicate_dni_fails_before_directory_lookup_or_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    patient_repository.seed(_patient(dni="1234567"))
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(DuplicateDniException):
        use_case.execute(_input(linkedAccountId=101))

    assert patient_repository.get_by_dni_calls == ["1234567"]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0
    assert patient_repository.add_calls == []
    assert patient_repository.save_calls == []


def test_register_account_already_linked_fails_without_directory_lookup_or_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    patient_repository.seed(
        _patient(
            dni="1000001",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(AccountAlreadyLinkedException):
        use_case.execute(
            _input(dni="1234567", linkedAccountId=101)
        )

    assert patient_repository.get_by_dni_calls == ["1234567"]
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0
    assert patient_repository.add_calls == []
    assert patient_repository.save_calls == []


@pytest.mark.parametrize("linked_account_id", [999, 102])
def test_register_missing_or_non_patient_account_fails_without_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    linked_account_id: int,
) -> None:
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(AccountNotEligibleException):
        use_case.execute(_input(linkedAccountId=linked_account_id))

    assert patient_repository.get_by_linked_account_id_calls == [linked_account_id]
    assert account_directory.lookup_calls == [[linked_account_id]]
    assert reference_generator.calls == 0
    assert patient_repository.add_calls == []
    assert patient_repository.save_calls == []


def test_register_directory_outage_propagates_without_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    account_directory.error = AccountDirectoryUnavailableException("auth down")
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(AccountDirectoryUnavailableException, match="auth down"):
        use_case.execute(_input(linkedAccountId=101))

    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 0
    assert patient_repository.add_calls == []
    assert patient_repository.save_calls == []


def test_register_propagates_repository_duplicate_dni_race(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    patient_repository.duplicate_dni_on_add = True
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(DuplicateDniException):
        use_case.execute(_input())

    assert len(patient_repository.add_calls) == 1
    assert patient_repository.save_calls == []
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0


def test_register_propagates_repository_duplicate_link_race(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    patient_repository.duplicate_linked_account_on_add = True
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(AccountAlreadyLinkedException):
        use_case.execute(_input(linkedAccountId=101))

    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 1
    assert len(patient_repository.add_calls) == 1
    assert patient_repository.save_calls == []


def test_register_propagates_invalid_entity_without_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    data = _input()
    data.address = "   "
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    with pytest.raises(InvalidPatientDataException):
        use_case.execute(data)

    assert patient_repository.add_calls == []
    assert patient_repository.save_calls == []
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0


def test_register_accepts_maximum_length_fields(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
) -> None:
    max_first_name = "a" * 255
    max_last_name = "b" * 255
    max_email = f"{'c' * 243}@example.com"
    max_address = "d" * 255
    assert len(max_email) == 255
    use_case = _use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )

    output = use_case.execute(
        _input(
            firstName=max_first_name,
            lastName=max_last_name,
            email=max_email,
            address=max_address,
        )
    )

    assert output.first_name == max_first_name
    assert output.last_name == max_last_name
    assert output.email == max_email
    assert output.address == max_address
    assert len(patient_repository.add_calls) == 1
