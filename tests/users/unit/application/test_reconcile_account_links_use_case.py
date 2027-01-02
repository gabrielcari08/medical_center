"""Pruebas del caso de uso de reconciliación de vínculos de cuenta."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from services.users.app.application.use_cases.patient.reconcile_account_links_use_case import (
    ReconcileAccountLinksUseCase,
    ReconcileResult,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.repositories.patient_repository import (
    AccountLinkBinding,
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


def _use_case(
    repository: InMemoryPatientRepository,
    directory: FakeAccountDirectory,
    clock: FixedClock,
    batch_size: int = 10,
) -> ReconcileAccountLinksUseCase:
    return ReconcileAccountLinksUseCase(
        patient_repository=repository,
        account_directory=directory,
        clock=clock,
        batch_size=batch_size,
    )


def test_reconcile_revokes_non_patient_and_missing_accounts_and_preserves_data(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Keep",
            last_name="Linked",
            dni="1000001",
            linked_account_id=101,
            linked_account_ref="ref-101",
        )
    )
    patient_repository.seed(
        _patient(
            first_name="NoRole",
            last_name="Patient",
            dni="1000002",
            phone="5550000002",
            email="norole@example.com",
            address="Calle Dos 2",
            linked_account_id=102,
            linked_account_ref="ref-102",
        )
    )
    patient_repository.seed(
        _patient(
            first_name="Missing",
            last_name="Account",
            dni="1000003",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
            linked_account_id=999,
            linked_account_ref="ref-999",
        )
    )
    timestamp = FIXED_NOW + timedelta(hours=2)
    clock.advance(timedelta(hours=2))
    use_case = _use_case(patient_repository, account_directory, clock)

    result = use_case.execute()

    assert result == ReconcileResult(
        checked=3,
        revoked=2,
        dependency_failed=False,
    )
    assert set(vars(result)) == {"checked", "revoked", "dependency_failed"}
    assert all(isinstance(value, (int, bool)) for value in vars(result).values())
    assert "Keep" not in repr(result)
    assert "NoRole" not in repr(result)
    assert patient_repository.list_linked_accounts_calls == 1
    assert account_directory.lookup_calls == [[101, 102, 999]]
    assert clock.calls == 1
    assert patient_repository.revoke_link_if_matches_calls == [
        (2, 102, timestamp),
        (3, 999, timestamp),
    ]
    assert patient_repository.save_calls == []

    kept = patient_repository.get_by_id(1)
    assert kept is not None
    assert kept.first_name == "Keep"
    assert kept.linked_account_id == 101
    assert kept.linked_account_ref == "ref-101"
    assert kept.updated_at == FIXED_NOW

    unlinked = patient_repository.get_by_id(2)
    assert unlinked is not None
    assert unlinked.first_name == "NoRole"
    assert unlinked.last_name == "Patient"
    assert unlinked.dni == "1000002"
    assert unlinked.phone == "5550000002"
    assert unlinked.email == "norole@example.com"
    assert unlinked.address == "Calle Dos 2"
    assert unlinked.status is PatientStatus.ACTIVE
    assert unlinked.deactivated_at is None
    assert unlinked.linked_account_id is None
    assert unlinked.linked_account_ref is None
    assert unlinked.updated_at == timestamp

    unlinked_inactive = patient_repository.get_by_id(3)
    assert unlinked_inactive is not None
    assert unlinked_inactive.first_name == "Missing"
    assert unlinked_inactive.dni == "1000003"
    assert unlinked_inactive.status is PatientStatus.INACTIVE
    assert unlinked_inactive.deactivated_at == FIXED_NOW
    assert unlinked_inactive.linked_account_id is None
    assert unlinked_inactive.linked_account_ref is None
    assert unlinked_inactive.updated_at == timestamp


def test_reconcile_empty_bindings_returns_zero_without_lookups_or_revocations(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    patient_repository.seed(_patient(first_name="Unlinked"))
    use_case = _use_case(patient_repository, account_directory, clock)

    result = use_case.execute()

    assert result == ReconcileResult(
        checked=0,
        revoked=0,
        dependency_failed=False,
    )
    assert patient_repository.list_linked_accounts_calls == 1
    assert account_directory.lookup_calls == []
    assert clock.calls == 1
    assert patient_repository.revoke_link_if_matches_calls == []
    assert patient_repository.save_calls == []


def test_reconcile_chunks_unique_account_ids_by_batch_size(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
) -> None:
    for account_id in range(201, 206):
        account_directory.set_account(account_id, True)
        patient_repository.seed(
            _patient(
                first_name=f"Patient{account_id}",
                dni=f"{1000000 + account_id}",
                linked_account_id=account_id,
                linked_account_ref=f"ref-{account_id}",
            )
        )
    use_case = _use_case(
        patient_repository,
        account_directory,
        clock,
        batch_size=2,
    )

    result = use_case.execute()

    assert result == ReconcileResult(
        checked=5,
        revoked=0,
        dependency_failed=False,
    )
    assert account_directory.lookup_calls == [
        [201, 202],
        [203, 204],
        [205],
    ]
    assert clock.calls == 1
    assert patient_repository.revoke_link_if_matches_calls == []
    assert patient_repository.save_calls == []
    for patient_id in range(1, 6):
        stored = patient_repository.get_by_id(patient_id)
        assert stored is not None
        assert stored.linked_account_id == 200 + patient_id
        assert stored.linked_account_ref == f"ref-{200 + patient_id}"
        assert stored.updated_at == FIXED_NOW


def test_reconcile_duplicate_bindings_dedupes_lookup_and_counts_actual_clears(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=102, linked_account_ref="ref-102")
    )
    binding = AccountLinkBinding(patient_id=1, account_id=102)

    def duplicate_bindings() -> list[AccountLinkBinding]:
        return [binding, binding]

    monkeypatch.setattr(
        patient_repository,
        "list_linked_accounts",
        duplicate_bindings,
    )
    timestamp = FIXED_NOW + timedelta(minutes=30)
    clock.advance(timedelta(minutes=30))
    use_case = _use_case(patient_repository, account_directory, clock)

    result = use_case.execute()

    assert result == ReconcileResult(
        checked=2,
        revoked=1,
        dependency_failed=False,
    )
    assert account_directory.lookup_calls == [[102]]
    assert clock.calls == 1
    assert patient_repository.revoke_link_if_matches_calls == [
        (1, 102, timestamp),
        (1, 102, timestamp),
    ]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id is None
    assert stored.linked_account_ref is None
    assert stored.updated_at == timestamp


def test_reconcile_stale_replacement_is_conditional_noop(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Stale",
            linked_account_id=101,
            linked_account_ref="new-ref",
        )
    )

    def stale_bindings() -> list[AccountLinkBinding]:
        return [AccountLinkBinding(patient_id=1, account_id=102)]

    monkeypatch.setattr(
        patient_repository,
        "list_linked_accounts",
        stale_bindings,
    )
    timestamp = FIXED_NOW + timedelta(hours=1)
    clock.advance(timedelta(hours=1))
    use_case = _use_case(patient_repository, account_directory, clock)

    result = use_case.execute()

    assert result == ReconcileResult(
        checked=1,
        revoked=0,
        dependency_failed=False,
    )
    assert account_directory.lookup_calls == [[102]]
    assert patient_repository.revoke_link_if_matches_calls == [
        (1, 102, timestamp)
    ]
    assert patient_repository.save_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.first_name == "Stale"
    assert stored.linked_account_id == 101
    assert stored.linked_account_ref == "new-ref"
    assert stored.updated_at == FIXED_NOW


def test_reconcile_later_chunk_outage_propagates_before_any_revocation(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patient_repository.seed(
        _patient(dni="1000001", linked_account_id=101, linked_account_ref="ref-1")
    )
    patient_repository.seed(
        _patient(dni="1000002", linked_account_id=102, linked_account_ref="ref-2")
    )
    patient_repository.seed(
        _patient(dni="1000003", linked_account_id=103, linked_account_ref="ref-3")
    )
    original_lookup = account_directory.lookup
    attempts: list[list[int]] = []

    def flaky_lookup(account_ids: list[int]) -> dict[int, object]:
        requested = list(account_ids)
        attempts.append(requested)
        if len(attempts) == 2:
            raise AccountDirectoryUnavailableException("auth down")
        return original_lookup(requested)

    monkeypatch.setattr(account_directory, "lookup", flaky_lookup)
    use_case = _use_case(
        patient_repository,
        account_directory,
        clock,
        batch_size=2,
    )

    with pytest.raises(AccountDirectoryUnavailableException, match="auth down"):
        use_case.execute()

    assert attempts == [[101, 102], [103]]
    assert account_directory.lookup_calls == [[101, 102]]
    assert clock.calls == 0
    assert patient_repository.revoke_link_if_matches_calls == []
    assert patient_repository.save_calls == []
    for patient_id, account_id in [(1, 101), (2, 102), (3, 103)]:
        stored = patient_repository.get_by_id(patient_id)
        assert stored is not None
        assert stored.linked_account_id == account_id
        assert stored.linked_account_ref == f"ref-{patient_id}"
        assert stored.updated_at == FIXED_NOW
