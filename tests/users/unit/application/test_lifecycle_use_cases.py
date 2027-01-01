"""Pruebas de los casos de uso de desactivación y reactivación."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from services.users.app.application.use_cases.patient.deactivate_patient_use_case import (
    DeactivatePatientUseCase,
)
from services.users.app.application.use_cases.patient.reactivate_patient_use_case import (
    ReactivatePatientUseCase,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    LinkedAccountConflictException,
    PatientAlreadyActiveException,
    PatientAlreadyInactiveException,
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


def test_deactivate_patient_success_preserves_personal_and_link_data(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            last_name="Apellido",
            dni="1000001",
            phone="5550001111",
            email="original@example.com",
            address="Calle Original 123",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=3)
    clock.advance(timedelta(hours=3))
    use_case = DeactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1)

    assert output.id == 1
    assert output.first_name == "Original"
    assert output.last_name == "Apellido"
    assert output.dni == "1000001"
    assert output.date_of_birth == date(1990, 1, 15)
    assert output.phone == "5550001111"
    assert output.email == "original@example.com"
    assert output.address == "Calle Original 123"
    assert output.status is PatientStatus.INACTIVE
    assert output.linked_account_ref == "existing-ref"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == timestamp
    assert output.deactivated_at == timestamp
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.status is PatientStatus.INACTIVE
    assert saved.deactivated_at == timestamp
    assert saved.updated_at == timestamp
    assert saved.linked_account_id == 101
    assert saved.linked_account_ref == "existing-ref"
    assert account_directory.lookup_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized


def test_deactivate_patient_missing_raises_not_found_without_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    use_case = DeactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999)

    assert patient_repository.get_by_id_for_update_calls == [999]
    assert patient_repository.save_calls == []


def test_deactivate_patient_already_inactive_raises_without_save_or_changes(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    clock.advance(timedelta(hours=1))
    use_case = DeactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(PatientAlreadyInactiveException):
        use_case.execute(1)

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.status is PatientStatus.INACTIVE
    assert stored.deactivated_at == FIXED_NOW
    assert stored.updated_at == FIXED_NOW
    assert stored.first_name == "Original"


def test_reactivate_patient_success_clears_deactivation_and_preserves_data(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            last_name="Apellido",
            dni="1000001",
            phone="5550001111",
            email="original@example.com",
            address="Calle Original 123",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=5)
    clock.advance(timedelta(hours=5))
    use_case = ReactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1)

    assert output.id == 1
    assert output.first_name == "Original"
    assert output.last_name == "Apellido"
    assert output.dni == "1000001"
    assert output.date_of_birth == date(1990, 1, 15)
    assert output.phone == "5550001111"
    assert output.email == "original@example.com"
    assert output.address == "Calle Original 123"
    assert output.status is PatientStatus.ACTIVE
    assert output.linked_account_ref == "existing-ref"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == timestamp
    assert output.deactivated_at is None
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.status is PatientStatus.ACTIVE
    assert saved.deactivated_at is None
    assert saved.updated_at == timestamp
    assert saved.linked_account_id == 101
    assert saved.linked_account_ref == "existing-ref"
    assert account_directory.lookup_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_reactivate_unlinked_patient_skips_link_owner_lookup(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=1)
    clock.advance(timedelta(hours=1))
    use_case = ReactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1)

    assert output.status is PatientStatus.ACTIVE
    assert output.deactivated_at is None
    assert output.updated_at == timestamp
    assert patient_repository.get_by_linked_account_id_calls == []
    assert len(patient_repository.save_calls) == 1


def test_reactivate_patient_missing_raises_not_found_without_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    use_case = ReactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999)

    assert patient_repository.get_by_id_for_update_calls == [999]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert patient_repository.save_calls == []


def test_reactivate_patient_already_active_raises_without_save_or_changes(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            status=PatientStatus.ACTIVE,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    clock.advance(timedelta(hours=1))
    use_case = ReactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(PatientAlreadyActiveException):
        use_case.execute(1)

    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.status is PatientStatus.ACTIVE
    assert stored.updated_at == FIXED_NOW
    assert stored.linked_account_id == 101


def test_reactivate_patient_link_conflict_leaves_patient_inactive(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Owner",
            dni="2000002",
            linked_account_id=101,
            linked_account_ref="owner-ref",
        )
    )
    patient_repository.seed(
        _patient(
            first_name="Target",
            dni="1000001",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
            linked_account_id=101,
            linked_account_ref="target-ref",
        )
    )
    clock.advance(timedelta(hours=1))
    use_case = ReactivatePatientUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(LinkedAccountConflictException):
        use_case.execute(2)

    assert patient_repository.get_by_id_for_update_calls == [2]
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert patient_repository.save_calls == []
    assert account_directory.lookup_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    stored = patient_repository.get_by_id(2)
    assert stored is not None
    assert stored.status is PatientStatus.INACTIVE
    assert stored.deactivated_at == FIXED_NOW
    assert stored.updated_at == FIXED_NOW
    assert stored.linked_account_id == 101
    assert stored.linked_account_ref == "target-ref"
    assert stored.first_name == "Target"
