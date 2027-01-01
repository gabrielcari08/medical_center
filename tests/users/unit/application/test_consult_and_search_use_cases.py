"""Pruebas de los casos de uso de consulta y búsqueda de pacientes."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from services.users.app.application.dtos.patient_dtos import SearchPatientsQuery
from services.users.app.application.use_cases.patient.get_own_patient_use_case import (
    GetOwnPatientUseCase,
)
from services.users.app.application.use_cases.patient.get_patient_use_case import (
    GetPatientUseCase,
)
from services.users.app.application.use_cases.patient.list_patients_use_case import (
    ListPatientsUseCase,
)
from services.users.app.application.use_cases.patient.search_patients_use_case import (
    SearchPatientsUseCase,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientAccessRevokedException,
    PatientNotFoundException,
    PatientNotLinkedException,
)
from tests.users.conftest import FakeAccountDirectory, InMemoryPatientRepository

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


def test_get_patient_returns_active_patient(
    patient_repository: InMemoryPatientRepository,
) -> None:
    patient_repository.seed(_patient(dni="1000001"))
    use_case = GetPatientUseCase(patient_repository=patient_repository)

    output = use_case.execute(1)

    assert output.id == 1
    assert output.first_name == "Ana"
    assert output.status is PatientStatus.ACTIVE
    assert output.created_at == FIXED_NOW
    assert output.updated_at == FIXED_NOW
    assert patient_repository.get_by_id_calls == [1]
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert "linked_account_id" not in output.model_dump()


def test_get_patient_returns_inactive_patient(
    patient_repository: InMemoryPatientRepository,
) -> None:
    patient_repository.seed(
        _patient(
            dni="1000002",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    use_case = GetPatientUseCase(patient_repository=patient_repository)

    output = use_case.execute(1)

    assert output.id == 1
    assert output.status is PatientStatus.INACTIVE
    assert output.deactivated_at == FIXED_NOW
    assert patient_repository.get_by_id_calls == [1]


def test_get_patient_missing_raises_not_found(
    patient_repository: InMemoryPatientRepository,
) -> None:
    use_case = GetPatientUseCase(patient_repository=patient_repository)

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999)

    assert patient_repository.get_by_id_calls == [999]


def test_get_own_patient_returns_linked_active_patient(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=101, linked_account_ref="existing-ref")
    )
    use_case = GetOwnPatientUseCase(
        patient_repository=patient_repository,
        account_directory=account_directory,
    )

    output = use_case.execute(101)

    assert output.id == 1
    assert output.status is PatientStatus.ACTIVE
    assert output.linked_account_ref == "existing-ref"
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert patient_repository.get_by_id_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    serialized = output.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert serialized["linkedAccountRef"] == "existing-ref"


def test_get_own_patient_returns_linked_inactive_patient(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
) -> None:
    patient_repository.seed(
        _patient(
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    use_case = GetOwnPatientUseCase(
        patient_repository=patient_repository,
        account_directory=account_directory,
    )

    output = use_case.execute(101)

    assert output.id == 1
    assert output.status is PatientStatus.INACTIVE
    assert output.deactivated_at == FIXED_NOW
    assert output.linked_account_ref == "existing-ref"
    assert account_directory.lookup_calls == [[101]]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_get_own_patient_without_link_fails_before_directory_lookup(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
) -> None:
    patient_repository.seed(_patient())
    use_case = GetOwnPatientUseCase(
        patient_repository=patient_repository,
        account_directory=account_directory,
    )

    with pytest.raises(PatientNotLinkedException):
        use_case.execute(101)

    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


@pytest.mark.parametrize("linked_account_id", [102, 999])
def test_get_own_patient_denies_when_live_patient_role_is_lost(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    linked_account_id: int,
) -> None:
    patient_repository.seed(
        _patient(
            linked_account_id=linked_account_id,
            linked_account_ref="existing-ref",
        )
    )
    use_case = GetOwnPatientUseCase(
        patient_repository=patient_repository,
        account_directory=account_directory,
    )

    with pytest.raises(PatientAccessRevokedException):
        use_case.execute(linked_account_id)

    assert patient_repository.get_by_linked_account_id_calls == [linked_account_id]
    assert account_directory.lookup_calls == [[linked_account_id]]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id == linked_account_id
    assert stored.linked_account_ref == "existing-ref"


def test_get_own_patient_propagates_directory_outage_without_mutation(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=101, linked_account_ref="existing-ref")
    )
    account_directory.error = AccountDirectoryUnavailableException("auth down")
    use_case = GetOwnPatientUseCase(
        patient_repository=patient_repository,
        account_directory=account_directory,
    )

    with pytest.raises(AccountDirectoryUnavailableException, match="auth down"):
        use_case.execute(101)

    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert patient_repository.get_by_id_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id == 101
    assert stored.linked_account_ref == "existing-ref"
    assert stored.status is PatientStatus.ACTIVE


def test_search_normalizes_absent_criteria_and_returns_active_patients(
    patient_repository: InMemoryPatientRepository,
) -> None:
    patient_repository.seed(_patient(dni="1000001", last_name="Zeta"))
    patient_repository.seed(
        _patient(
            dni="1000002",
            last_name="Alpha",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    use_case = SearchPatientsUseCase(patient_repository=patient_repository)
    query = SearchPatientsQuery.model_construct(
        dni="   ",
        first_name="",
        last_name="\t",
    )

    results = use_case.execute(query)

    assert [result.id for result in results] == [1]
    assert results[0].status is PatientStatus.ACTIVE
    assert patient_repository.search_calls == [(None, None, None)]
    assert patient_repository.save_calls == []
    assert patient_repository.add_calls == []


@pytest.mark.parametrize(
    ("payload", "expected_terms"),
    [
        ({"dni": " 1000001 "}, ("1000001", None, None)),
        ({"firstName": " Ana "}, (None, "Ana", None)),
        ({"lastName": " Gar "}, (None, None, "Gar")),
        (
            {"dni": "1000001", "firstName": " Ana ", "lastName": " Gar "},
            ("1000001", "Ana", "Gar"),
        ),
        ({"firstName": " %_ "}, (None, "%_", None)),
        ({}, (None, None, None)),
    ],
)
def test_search_hands_normalized_criteria_to_repository(
    patient_repository: InMemoryPatientRepository,
    payload: dict[str, str],
    expected_terms: tuple[str | None, str | None, str | None],
) -> None:
    use_case = SearchPatientsUseCase(patient_repository=patient_repository)
    query = SearchPatientsQuery.model_validate(payload)

    results = use_case.execute(query)

    assert results == []
    assert patient_repository.search_calls == [expected_terms]


def test_search_with_no_matches_returns_empty_list(
    patient_repository: InMemoryPatientRepository,
) -> None:
    patient_repository.seed(_patient(first_name="Ana", last_name="Garcia"))
    use_case = SearchPatientsUseCase(patient_repository=patient_repository)

    results = use_case.execute(SearchPatientsQuery(firstName="Missing"))

    assert results == []
    assert patient_repository.search_calls == [(None, "Missing", None)]


def test_search_maps_complete_patient_outputs(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
) -> None:
    patient_repository.seed(_patient(dni="1000001", last_name="Zeta"))
    patient_repository.seed(
        _patient(
            dni="1000002",
            last_name="Alpha",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    patient_repository.seed(
        _patient(
            first_name="Luis",
            last_name="Alpha",
            dni="1000003",
            phone="5550000000",
            email="luis@example.com",
            address="Otra Calle 789",
            linked_account_id=101,
            linked_account_ref="search-ref",
        )
    )
    use_case = SearchPatientsUseCase(patient_repository=patient_repository)

    results = use_case.execute(SearchPatientsQuery())

    assert [result.id for result in results] == [3, 1]
    linked = results[0]
    assert linked.first_name == "Luis"
    assert linked.last_name == "Alpha"
    assert linked.dni == "1000003"
    assert linked.date_of_birth == date(1990, 1, 15)
    assert linked.phone == "5550000000"
    assert linked.email == "luis@example.com"
    assert linked.address == "Otra Calle 789"
    assert linked.status is PatientStatus.ACTIVE
    assert linked.linked_account_ref == "search-ref"
    assert linked.created_at == FIXED_NOW
    assert linked.updated_at == FIXED_NOW
    assert linked.deactivated_at is None
    serialized = linked.model_dump(by_alias=True)
    assert "linkedAccountId" not in serialized
    assert results[1].linked_account_ref is None
    assert patient_repository.search_calls == [(None, None, None)]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    assert account_directory.lookup_calls == []


def test_search_does_not_filter_or_sort_repository_results(
    patient_repository: InMemoryPatientRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = patient_repository.seed(
        _patient(dni="1000001", last_name="Alpha")
    )
    second = patient_repository.seed(
        _patient(dni="1000002", last_name="Zeta")
    )
    calls: list[tuple[str | None, str | None, str | None]] = []

    def unordered_search(
        dni: str | None,
        first_name: str | None,
        last_name: str | None,
    ) -> list[Patient]:
        calls.append((dni, first_name, last_name))
        return [second, first]

    monkeypatch.setattr(patient_repository, "search", unordered_search)
    use_case = SearchPatientsUseCase(patient_repository=patient_repository)

    results = use_case.execute(
        SearchPatientsQuery(firstName=" Ana ", lastName=" Garcia ")
    )

    assert [result.id for result in results] == [second.id, first.id]
    assert calls == [(None, "Ana", "Garcia")]


@pytest.mark.parametrize(
    ("include_inactive", "expected_ids"),
    [(False, [1]), (True, [2, 1])],
)
def test_list_forwards_include_inactive_flag_and_maps_results(
    patient_repository: InMemoryPatientRepository,
    include_inactive: bool,
    expected_ids: list[int],
) -> None:
    patient_repository.seed(_patient(dni="1000001", last_name="Zeta"))
    patient_repository.seed(
        _patient(
            first_name="Luis",
            last_name="Alpha",
            dni="1000002",
            phone="5550000000",
            email="luis@example.com",
            address="Otra Calle 789",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    use_case = ListPatientsUseCase(patient_repository=patient_repository)

    results = use_case.execute(include_inactive)

    assert patient_repository.list_all_calls == [include_inactive]
    assert [result.id for result in results] == expected_ids
    if include_inactive:
        inactive = results[0]
        assert inactive.status is PatientStatus.INACTIVE
        assert inactive.deactivated_at == FIXED_NOW
        assert inactive.first_name == "Luis"
        assert inactive.last_name == "Alpha"
        assert inactive.dni == "1000002"
        assert inactive.phone == "5550000000"
        assert inactive.email == "luis@example.com"
        assert inactive.address == "Otra Calle 789"
        assert inactive.linked_account_ref is None
        assert results[1].status is PatientStatus.ACTIVE
    else:
        active = results[0]
        assert active.status is PatientStatus.ACTIVE
        assert active.deactivated_at is None
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_list_does_not_filter_or_sort_repository_results(
    patient_repository: InMemoryPatientRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = patient_repository.seed(_patient(dni="1000001", last_name="Zeta"))
    second = patient_repository.seed(
        _patient(
            dni="1000002",
            last_name="Alpha",
            status=PatientStatus.INACTIVE,
            deactivated_at=FIXED_NOW,
        )
    )
    calls: list[bool] = []

    def unsorted_list(include_inactive: bool) -> list[Patient]:
        calls.append(include_inactive)
        return [first, second]

    monkeypatch.setattr(patient_repository, "list_all", unsorted_list)
    use_case = ListPatientsUseCase(patient_repository=patient_repository)

    results = use_case.execute(False)

    assert calls == [False]
    assert [result.id for result in results] == [first.id, second.id]
    assert results[1].status is PatientStatus.INACTIVE
