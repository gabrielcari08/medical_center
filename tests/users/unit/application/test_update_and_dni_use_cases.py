"""Pruebas de los casos de uso de modificación y cambio de DNI."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from services.users.app.application.dtos.patient_dtos import UpdatePatientInput
from services.users.app.application.use_cases.patient.change_patient_dni_use_case import (
    ChangePatientDniUseCase,
)
from services.users.app.application.use_cases.patient.update_patient_use_case import (
    UpdatePatientUseCase,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    DuplicateDniException,
    InvalidPatientDataException,
    PatientInactiveException,
    PatientNotFoundException,
)
from tests.users.conftest import (
    FakeAccountDirectory,
    FixedClock,
    InMemoryPatientRepository,
)

FIXED_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _patient(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": "1000001",
        "date_of_birth": date(1990, 1, 15),
        "phone": "5551234567",
        "email": "ana@example.com",
        "address": "Calle Falsa 123",
    }
    values.update(overrides)
    return Patient(**values)  # type: ignore[arg-type]


def test_update_patient_one_field_retains_others_and_refreshes_timestamp(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            last_name="Apellido",
            email="original@example.com",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    updated_at = FIXED_NOW + timedelta(hours=2)
    clock.advance(timedelta(hours=2))
    use_case = UpdatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )
    data = UpdatePatientInput.model_validate({"firstName": "  Nueva  "})

    output = use_case.execute(1, data)

    assert output.id == 1
    assert output.first_name == "Nueva"
    assert output.last_name == "Apellido"
    assert output.dni == "1000001"
    assert output.date_of_birth == date(1990, 1, 15)
    assert output.phone == "5551234567"
    assert output.email == "original@example.com"
    assert output.address == "Calle Falsa 123"
    assert output.status is PatientStatus.ACTIVE
    assert output.linked_account_ref == "existing-ref"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == updated_at
    assert output.deactivated_at is None
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.first_name == "Nueva"
    assert saved.dni == "1000001"
    assert saved.linked_account_id == 101
    assert saved.linked_account_ref == "existing-ref"
    assert saved.status is PatientStatus.ACTIVE
    assert saved.updated_at == updated_at
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert serialized["linkedAccountRef"] == "existing-ref"


def test_update_patient_multiple_fields_normalizes_and_changes_only_supplied(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            last_name="Apellido",
            date_of_birth=date(1980, 5, 20),
            phone="5550000000",
            email="original@example.com",
            address="Vieja Calle 1",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    updated_at = FIXED_NOW + timedelta(days=1)
    clock.advance(timedelta(days=1))
    use_case = UpdatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )
    data = UpdatePatientInput.model_validate(
        {
            "lastName": "  Lopez  ",
            "dateOfBirth": "1991-02-03",
            "phone": " 5550001111 ",
            "email": " NUEVO@EXAMPLE.COM ",
            "address": "  Nueva Casa 456 ",
        }
    )

    output = use_case.execute(1, data)

    assert output.first_name == "Original"
    assert output.last_name == "Lopez"
    assert output.date_of_birth == date(1991, 2, 3)
    assert output.phone == "5550001111"
    assert output.email == "nuevo@example.com"
    assert output.address == "Nueva Casa 456"
    assert output.dni == "1000001"
    assert output.status is PatientStatus.ACTIVE
    assert output.linked_account_ref == "existing-ref"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == updated_at
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.first_name == "Original"
    assert saved.dni == "1000001"
    assert saved.linked_account_id == 101
    assert saved.linked_account_ref == "existing-ref"
    assert saved.updated_at == updated_at


def test_update_patient_missing_raises_not_found_without_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    use_case = UpdatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )
    data = UpdatePatientInput.model_validate({"firstName": "Nueva"})

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999, data)

    assert patient_repository.get_by_id_for_update_calls == [999]
    assert patient_repository.save_calls == []


def test_update_patient_inactive_raises_without_writes_or_changes(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    deactivated_at = FIXED_NOW - timedelta(days=1)
    patient_repository.seed(
        _patient(
            first_name="Original",
            status=PatientStatus.INACTIVE,
            deactivated_at=deactivated_at,
        )
    )
    clock.advance(timedelta(hours=1))
    use_case = UpdatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )
    data = UpdatePatientInput.model_validate({"firstName": "Nueva"})

    with pytest.raises(PatientInactiveException):
        use_case.execute(1, data)

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.first_name == "Original"
    assert stored.status is PatientStatus.INACTIVE
    assert stored.deactivated_at == deactivated_at
    assert stored.updated_at == deactivated_at


def test_update_patient_invalid_entity_value_leaves_data_unchanged(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(_patient(phone="5551234567"))
    clock.advance(timedelta(hours=1))
    use_case = UpdatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )
    data = UpdatePatientInput.model_validate({"firstName": "Nueva"})
    data.phone = "123"

    with pytest.raises(InvalidPatientDataException):
        use_case.execute(1, data)

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.first_name == "Ana"
    assert stored.phone == "5551234567"
    assert stored.updated_at == FIXED_NOW


@pytest.mark.parametrize(
    "payload",
    [
        {"dni": "7654321"},
        {"status": "inactive"},
        {"linkedAccountId": 101},
    ],
)
def test_update_patient_input_rejects_dni_and_management_fields(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        UpdatePatientInput.model_validate(payload)


def test_change_patient_dni_active_success_preserves_other_fields(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Ana",
            last_name="Garcia",
            dni="1000001",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    updated_at = FIXED_NOW + timedelta(hours=4)
    clock.advance(timedelta(hours=4))
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1, "7654321")

    assert output.id == 1
    assert output.dni == "7654321"
    assert output.first_name == "Ana"
    assert output.last_name == "Garcia"
    assert output.date_of_birth == date(1990, 1, 15)
    assert output.phone == "5551234567"
    assert output.email == "ana@example.com"
    assert output.address == "Calle Falsa 123"
    assert output.status is PatientStatus.ACTIVE
    assert output.linked_account_ref == "existing-ref"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == updated_at
    assert output.deactivated_at is None
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_dni_calls == ["7654321"]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.dni == "7654321"
    assert saved.first_name == "Ana"
    assert saved.status is PatientStatus.ACTIVE
    assert saved.linked_account_id == 101
    assert saved.linked_account_ref == "existing-ref"
    assert saved.updated_at == updated_at
    assert account_directory.lookup_calls == []
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized


def test_change_patient_dni_inactive_success_preserves_status_and_deactivation(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Ana",
            last_name="Garcia",
            dni="1000001",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    updated_at = FIXED_NOW + timedelta(days=2)
    clock.advance(timedelta(days=2))
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1, "7654321")

    assert output.dni == "7654321"
    assert output.status is PatientStatus.INACTIVE
    assert output.deactivated_at == FIXED_NOW
    assert output.linked_account_ref == "existing-ref"
    assert output.first_name == "Ana"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == updated_at
    assert patient_repository.get_by_dni_calls == ["7654321"]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.status is PatientStatus.INACTIVE
    assert saved.deactivated_at == FIXED_NOW
    assert saved.linked_account_id == 101
    assert saved.updated_at == updated_at


def test_change_patient_dni_same_value_is_noop_without_lookup_or_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            dni="1000001",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    clock.advance(timedelta(hours=1))
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1, "1000001")

    assert output.dni == "1000001"
    assert output.updated_at == FIXED_NOW
    assert output.created_at == FIXED_NOW
    assert output.linked_account_ref == "existing-ref"
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_dni_calls == []
    assert patient_repository.save_calls == []


def test_change_patient_dni_rejects_duplicate_across_statuses_without_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(_patient(first_name="Target", dni="1000001"))
    patient_repository.seed(
        _patient(
            first_name="Existing",
            dni="2000002",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    clock.advance(timedelta(hours=1))
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(DuplicateDniException):
        use_case.execute(1, "2000002")

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_dni_calls == ["2000002"]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.dni == "1000001"
    assert stored.first_name == "Target"
    assert stored.updated_at == FIXED_NOW


def test_change_patient_dni_propagates_repository_duplicate_race(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(_patient(first_name="Target", dni="1000001"))
    patient_repository.duplicate_dni_on_save = True
    clock.advance(timedelta(hours=1))
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(DuplicateDniException):
        use_case.execute(1, "7654321")

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_dni_calls == ["7654321"]
    assert len(patient_repository.save_calls) == 1
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.dni == "1000001"
    assert stored.updated_at == FIXED_NOW


def test_change_patient_dni_missing_raises_not_found_without_lookup_or_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999, "7654321")

    assert patient_repository.get_by_id_for_update_calls == [999]
    assert patient_repository.get_by_dni_calls == []
    assert patient_repository.save_calls == []


def test_change_patient_dni_invalid_format_propagates_without_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(first_name="Target", dni="1000001", linked_account_id=101,
                 linked_account_ref="existing-ref")
    )
    clock.advance(timedelta(hours=1))
    use_case = ChangePatientDniUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(InvalidPatientDataException):
        use_case.execute(1, "123")

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_dni_calls == ["123"]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.dni == "1000001"
    assert stored.linked_account_id == 101
    assert stored.linked_account_ref == "existing-ref"
    assert stored.updated_at == FIXED_NOW
