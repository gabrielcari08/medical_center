"""Pruebas de los casos de uso de vinculación y desvinculación de cuentas."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from services.users.app.application.use_cases.patient.link_account_use_case import (
    LinkAccountUseCase,
)
from services.users.app.application.use_cases.patient.unlink_account_use_case import (
    UnlinkAccountUseCase,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    AccountNotEligibleException,
    PatientNotFoundException,
)
from tests.users.conftest import (
    FakeAccountDirectory,
    FakeOpaqueReferenceGenerator,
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


def _link_use_case(
    repository: InMemoryPatientRepository,
    directory: FakeAccountDirectory,
    generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
) -> LinkAccountUseCase:
    return LinkAccountUseCase(
        patient_repository=repository,
        account_directory=directory,
        reference_generator=generator,
        clock=clock,
    )


@pytest.mark.parametrize(
    ("status", "deactivated_at"),
    [(PatientStatus.ACTIVE, None), (PatientStatus.INACTIVE, FIXED_NOW)],
)
def test_link_account_success_preserves_personal_data_and_status(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
    status: PatientStatus,
    deactivated_at: datetime | None,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            last_name="Apellido",
            dni="1000001",
            phone="5550001111",
            email="original@example.com",
            address="Calle Original 123",
            status=status,
            deactivated_at=deactivated_at,
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=2)
    clock.advance(timedelta(hours=2))
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    output = use_case.execute(1, 101)

    assert output.id == 1
    assert output.first_name == "Original"
    assert output.last_name == "Apellido"
    assert output.dni == "1000001"
    assert output.date_of_birth == date(1990, 1, 15)
    assert output.phone == "5550001111"
    assert output.email == "original@example.com"
    assert output.address == "Calle Original 123"
    assert output.status is status
    assert output.linked_account_ref == "opaque-ref-1"
    assert output.created_at == FIXED_NOW
    assert output.updated_at == timestamp
    assert output.deactivated_at == deactivated_at
    assert patient_repository.get_by_id_calls == [1]
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 1
    assert reference_generator.generated == ["opaque-ref-1"]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.linked_account_id == 101
    assert saved.linked_account_ref == "opaque-ref-1"
    assert saved.status is status
    assert saved.deactivated_at == deactivated_at
    assert saved.updated_at == timestamp
    assert saved.first_name == "Original"
    assert patient_repository.revoke_link_if_matches_calls == []
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert serialized["linkedAccountRef"] == "opaque-ref-1"


def test_link_account_replaces_existing_account_and_regenerates_reference(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
) -> None:
    account_directory.set_account(202, True)
    patient_repository.seed(
        _patient(
            first_name="Original",
            linked_account_id=101,
            linked_account_ref="old-ref",
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=1)
    clock.advance(timedelta(hours=1))
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    output = use_case.execute(1, 202)

    assert output.linked_account_ref == "opaque-ref-1"
    assert output.linked_account_ref != "old-ref"
    assert output.first_name == "Original"
    assert output.status is PatientStatus.ACTIVE
    assert output.created_at == FIXED_NOW
    assert output.updated_at == timestamp
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_linked_account_id_calls == [202]
    assert account_directory.lookup_calls == [[202]]
    assert reference_generator.generated == ["opaque-ref-1"]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.linked_account_id == 202
    assert saved.linked_account_ref == "opaque-ref-1"
    assert saved.updated_at == timestamp
    assert patient_repository.get_by_linked_account_id(101) is None


def test_link_account_same_eligible_account_is_idempotent_without_save(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=101, linked_account_ref="existing-ref")
    )
    clock.advance(timedelta(hours=1))
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    output = use_case.execute(1, 101)

    assert output.linked_account_ref == "existing-ref"
    assert output.updated_at == FIXED_NOW
    assert output.created_at == FIXED_NOW
    assert patient_repository.get_by_id_calls == [1]
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 0
    assert patient_repository.save_calls == []


@pytest.mark.parametrize("account_id", [999, 102])
def test_link_account_rejects_missing_or_non_patient_account_without_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
    account_id: int,
) -> None:
    patient_repository.seed(_patient(first_name="Original"))
    clock.advance(timedelta(hours=1))
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    with pytest.raises(AccountNotEligibleException):
        use_case.execute(1, account_id)

    assert patient_repository.get_by_id_calls == [1]
    assert patient_repository.get_by_id_for_update_calls == []
    assert account_directory.lookup_calls == [[account_id]]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert reference_generator.calls == 0
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id is None
    assert stored.updated_at == FIXED_NOW
    assert stored.first_name == "Original"


def test_link_account_directory_outage_propagates_without_writes(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
) -> None:
    patient_repository.seed(_patient(first_name="Original"))
    account_directory.error = AccountDirectoryUnavailableException("auth down")
    clock.advance(timedelta(hours=1))
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    with pytest.raises(AccountDirectoryUnavailableException, match="auth down"):
        use_case.execute(1, 101)

    assert patient_repository.get_by_id_calls == [1]
    assert patient_repository.get_by_id_for_update_calls == []
    assert account_directory.lookup_calls == [[101]]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert reference_generator.calls == 0
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id is None
    assert stored.updated_at == FIXED_NOW


def test_link_account_missing_patient_fails_before_directory_lookup(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
) -> None:
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999, 101)

    assert patient_repository.get_by_id_calls == [999]
    assert account_directory.lookup_calls == []
    assert patient_repository.get_by_id_for_update_calls == []
    assert reference_generator.calls == 0
    assert patient_repository.save_calls == []


def test_link_account_rechecks_existence_after_lock(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patient_repository.seed(_patient(first_name="Original"))
    lock_calls: list[int] = []

    def missing_lock(patient_id: int) -> Patient | None:
        lock_calls.append(patient_id)
        return None

    monkeypatch.setattr(patient_repository, "get_by_id_for_update", missing_lock)
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    with pytest.raises(PatientNotFoundException):
        use_case.execute(1, 101)

    assert patient_repository.get_by_id_calls == [1]
    assert account_directory.lookup_calls == [[101]]
    assert lock_calls == [1]
    assert patient_repository.get_by_linked_account_id_calls == []
    assert reference_generator.calls == 0
    assert patient_repository.save_calls == []


def test_link_account_rejects_account_owned_by_another_patient(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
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
        _patient(first_name="Target", dni="1000001")
    )
    clock.advance(timedelta(hours=1))
    use_case = _link_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )

    with pytest.raises(AccountAlreadyLinkedException):
        use_case.execute(2, 101)

    assert patient_repository.get_by_id_calls == [2]
    assert patient_repository.get_by_id_for_update_calls == [2]
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 0
    assert patient_repository.save_calls == []
    target = patient_repository.get_by_id(2)
    assert target is not None
    assert target.linked_account_id is None
    assert target.updated_at == FIXED_NOW
    owner = patient_repository.get_by_id(1)
    assert owner is not None
    assert owner.linked_account_id == 101
    assert owner.linked_account_ref == "owner-ref"


@pytest.mark.parametrize(
    ("status", "deactivated_at"),
    [(PatientStatus.ACTIVE, None), (PatientStatus.INACTIVE, FIXED_NOW)],
)
def test_unlink_account_success_preserves_personal_data_and_status(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
    status: PatientStatus,
    deactivated_at: datetime | None,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Original",
            last_name="Apellido",
            dni="1000001",
            phone="5550001111",
            email="original@example.com",
            address="Calle Original 123",
            status=status,
            deactivated_at=deactivated_at,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=3)
    clock.advance(timedelta(hours=3))
    use_case = UnlinkAccountUseCase(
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
    assert output.status is status
    assert output.linked_account_ref is None
    assert output.created_at == FIXED_NOW
    assert output.updated_at == timestamp
    assert output.deactivated_at == deactivated_at
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert len(patient_repository.save_calls) == 1
    saved = patient_repository.save_calls[0]
    assert saved.linked_account_id is None
    assert saved.linked_account_ref is None
    assert saved.updated_at == timestamp
    assert saved.status is status
    assert saved.first_name == "Original"
    assert account_directory.lookup_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert serialized["linkedAccountRef"] is None


def test_unlink_account_already_unlinked_is_noop_without_save(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(_patient(first_name="Original"))
    clock.advance(timedelta(hours=1))
    use_case = UnlinkAccountUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    output = use_case.execute(1)

    assert output.id == 1
    assert output.first_name == "Original"
    assert output.linked_account_ref is None
    assert output.updated_at == FIXED_NOW
    assert output.created_at == FIXED_NOW
    assert patient_repository.get_by_id_for_update_calls == [1]
    assert patient_repository.save_calls == []
    assert account_directory.lookup_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_unlink_account_missing_raises_not_found_without_save(
    patient_repository: InMemoryPatientRepository,
    clock: FixedClock,
) -> None:
    use_case = UnlinkAccountUseCase(
        patient_repository=patient_repository,
        clock=clock,
    )

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999)

    assert patient_repository.get_by_id_for_update_calls == [999]
    assert patient_repository.save_calls == []
