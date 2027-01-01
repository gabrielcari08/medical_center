"""Pruebas de los casos de uso de consulta de citas."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from services.users.app.application.use_cases.patient.get_own_appointments_use_case import (
    GetOwnAppointmentsUseCase,
)
from services.users.app.application.use_cases.patient.get_patient_appointments_use_case import (
    GetPatientAppointmentsUseCase,
)
from services.users.app.application.use_cases.patient.get_patient_eligibility_use_case import (
    GetPatientEligibilityUseCase,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
    AppointmentsDirectoryUnavailableException,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientAccessRevokedException,
    PatientNotFoundException,
    PatientNotLinkedException,
)
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentSummary,
)
from tests.users.conftest import (
    FakeAccountDirectory,
    FakeAppointmentsDirectory,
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


def _appointment(
    appointment_id: int,
    scheduled_at: datetime,
    *,
    status: str = "scheduled",
    doctor_id: int = 7,
    doctor_full_name: str = "Ana Torres",
    specialty_name: str = "Cardiology",
    patient_id: int = 1,
) -> AppointmentSummary:
    return AppointmentSummary(
        appointment_id=appointment_id,
        scheduled_at=scheduled_at,
        status=status,
        doctor_id=doctor_id,
        doctor_full_name=doctor_full_name,
        specialty_name=specialty_name,
        patient_id=patient_id,
    )


def _staff_use_case(
    repository: InMemoryPatientRepository,
    directory: FakeAppointmentsDirectory,
) -> GetPatientAppointmentsUseCase:
    return GetPatientAppointmentsUseCase(
        patient_repository=repository,
        appointments_directory=directory,
    )


def _own_use_case(
    repository: InMemoryPatientRepository,
    accounts: FakeAccountDirectory,
    directory: FakeAppointmentsDirectory,
) -> GetOwnAppointmentsUseCase:
    return GetOwnAppointmentsUseCase(
        patient_repository=repository,
        account_directory=accounts,
        appointments_directory=directory,
    )


@pytest.mark.parametrize(
    ("status", "deactivated_at"),
    [(PatientStatus.ACTIVE, None), (PatientStatus.INACTIVE, FIXED_NOW)],
)
def test_get_patient_appointments_staff_active_and_inactive_success(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
    status: PatientStatus,
    deactivated_at: datetime | None,
) -> None:
    patient_repository.seed(
        _patient(
            status=status,
            deactivated_at=deactivated_at,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    appointment = _appointment(
        501,
        datetime(2026, 3, 15, 14, 0, tzinfo=UTC),
        doctor_id=9,
        doctor_full_name="Luis Perez",
        specialty_name="Dermatology",
    )
    appointments_directory.set_for_patient(1, [appointment])
    use_case = _staff_use_case(patient_repository, appointments_directory)

    results = use_case.execute(1, AppointmentOrder.DESC)

    assert len(results) == 1
    result = results[0]
    assert result.appointment_id == 501
    assert result.scheduled_at == datetime(2026, 3, 15, 14, 0, tzinfo=UTC)
    assert result.status == "scheduled"
    assert result.doctor_id == 9
    assert result.doctor_full_name == "Luis Perez"
    assert result.specialty_name == "Dermatology"
    assert result.patient_id == 1
    serialized = result.model_dump(by_alias=True)
    assert serialized["appointmentId"] == 501
    assert serialized["doctorFullName"] == "Luis Perez"
    assert patient_repository.get_by_id_calls == [1]
    assert appointments_directory.list_calls == [(1, AppointmentOrder.DESC)]
    assert account_directory.lookup_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_get_patient_appointments_missing_patient_does_not_call_source(
    patient_repository: InMemoryPatientRepository,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    use_case = _staff_use_case(patient_repository, appointments_directory)

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999, AppointmentOrder.DESC)

    assert patient_repository.get_by_id_calls == [999]
    assert appointments_directory.list_calls == []


def test_get_patient_appointments_empty_success_returns_empty_list(
    patient_repository: InMemoryPatientRepository,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    patient_repository.seed(_patient())
    appointments_directory.set_for_patient(1, [])
    use_case = _staff_use_case(patient_repository, appointments_directory)

    results = use_case.execute(1, AppointmentOrder.ASC)

    assert results == []
    assert appointments_directory.list_calls == [(1, AppointmentOrder.ASC)]


def test_get_patient_appointments_propagates_source_outage(
    patient_repository: InMemoryPatientRepository,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    patient_repository.seed(_patient())
    appointments_directory.error = AppointmentsDirectoryUnavailableException(
        "appointments down"
    )
    use_case = _staff_use_case(patient_repository, appointments_directory)

    with pytest.raises(AppointmentsDirectoryUnavailableException, match="appointments down"):
        use_case.execute(1, AppointmentOrder.DESC)

    assert patient_repository.get_by_id_calls == [1]
    assert appointments_directory.list_calls == [(1, AppointmentOrder.DESC)]
    assert patient_repository.save_calls == []


@pytest.mark.parametrize(
    ("order", "expected_ids"),
    [
        (AppointmentOrder.ASC, [50, 20, 30, 40, 10]),
        (AppointmentOrder.DESC, [10, 40, 30, 20, 50]),
    ],
)
def test_get_patient_appointments_orders_with_tiebreak_and_retains_all_statuses(
    patient_repository: InMemoryPatientRepository,
    appointments_directory: FakeAppointmentsDirectory,
    order: AppointmentOrder,
    expected_ids: list[int],
) -> None:
    patient_repository.seed(_patient())
    tie_time = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
    appointments = [
        _appointment(40, tie_time, status="completed"),
        _appointment(
            10,
            datetime(2030, 1, 1, 8, 0, tzinfo=UTC),
            status="scheduled",
        ),
        _appointment(
            30,
            tie_time,
            status="cancelled",
        ),
        _appointment(
            50,
            datetime(2020, 1, 1, 8, 0, tzinfo=UTC),
            status="no-show",
        ),
        _appointment(
            20,
            tie_time,
            status="confirmed",
        ),
    ]
    appointments_directory.set_for_patient(1, appointments)
    use_case = _staff_use_case(patient_repository, appointments_directory)

    results = use_case.execute(1, order)

    assert [result.appointment_id for result in results] == expected_ids
    assert [result.status for result in results] == [
        appointment.status
        for appointment in sorted(
            appointments,
            key=lambda item: (item.scheduled_at, item.appointment_id),
            reverse=order == AppointmentOrder.DESC,
        )
    ]
    assert appointments_directory.list_calls == [(1, order)]
    assert datetime(2020, 1, 1, 8, 0, tzinfo=UTC) in [
        result.scheduled_at for result in results
    ]
    assert datetime(2030, 1, 1, 8, 0, tzinfo=UTC) in [
        result.scheduled_at for result in results
    ]


@pytest.mark.parametrize(
    ("status", "deactivated_at"),
    [(PatientStatus.ACTIVE, None), (PatientStatus.INACTIVE, FIXED_NOW)],
)
def test_get_own_appointments_active_and_inactive_success(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
    status: PatientStatus,
    deactivated_at: datetime | None,
) -> None:
    patient_repository.seed(
        _patient(
            status=status,
            deactivated_at=deactivated_at,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    appointments_directory.set_for_patient(
        1,
        [
            _appointment(
                700,
                datetime(2026, 4, 1, 10, 0, tzinfo=UTC),
                status="completed",
            )
        ],
    )
    use_case = _own_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )

    results = use_case.execute(101, AppointmentOrder.ASC)

    assert len(results) == 1
    assert results[0].appointment_id == 700
    assert results[0].patient_id == 1
    assert results[0].status == "completed"
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert appointments_directory.list_calls == [(1, AppointmentOrder.ASC)]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_get_own_appointments_no_link_denies_without_auth_or_source_call(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    patient_repository.seed(_patient())
    use_case = _own_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )

    with pytest.raises(PatientNotLinkedException):
        use_case.execute(101, AppointmentOrder.DESC)

    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == []
    assert appointments_directory.list_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


@pytest.mark.parametrize("linked_account_id", [102, 999])
def test_get_own_appointments_revoked_role_denies_without_source_call(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
    linked_account_id: int,
) -> None:
    patient_repository.seed(
        _patient(
            linked_account_id=linked_account_id,
            linked_account_ref="existing-ref",
        )
    )
    use_case = _own_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )

    with pytest.raises(PatientAccessRevokedException):
        use_case.execute(linked_account_id, AppointmentOrder.DESC)

    assert patient_repository.get_by_linked_account_id_calls == [linked_account_id]
    assert account_directory.lookup_calls == [[linked_account_id]]
    assert appointments_directory.list_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    stored = patient_repository.get_by_id(1)
    assert stored is not None
    assert stored.linked_account_id == linked_account_id
    assert stored.linked_account_ref == "existing-ref"


def test_get_own_appointments_auth_outage_propagates_without_source_call(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=101, linked_account_ref="existing-ref")
    )
    account_directory.error = AccountDirectoryUnavailableException("auth down")
    use_case = _own_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )

    with pytest.raises(AccountDirectoryUnavailableException, match="auth down"):
        use_case.execute(101, AppointmentOrder.DESC)

    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert appointments_directory.list_calls == []
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_get_own_appointments_source_outage_propagates(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=101, linked_account_ref="existing-ref")
    )
    appointments_directory.error = AppointmentsDirectoryUnavailableException(
        "appointments down"
    )
    use_case = _own_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )

    with pytest.raises(AppointmentsDirectoryUnavailableException, match="appointments down"):
        use_case.execute(101, AppointmentOrder.ASC)

    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert appointments_directory.list_calls == [(1, AppointmentOrder.ASC)]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []


def test_get_own_appointments_empty_success_returns_empty_list(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    patient_repository.seed(
        _patient(linked_account_id=101, linked_account_ref="existing-ref")
    )
    appointments_directory.set_for_patient(1, [])
    use_case = _own_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )

    results = use_case.execute(101, AppointmentOrder.DESC)

    assert results == []
    assert patient_repository.get_by_linked_account_id_calls == [101]
    assert account_directory.lookup_calls == [[101]]
    assert appointments_directory.list_calls == [(1, AppointmentOrder.DESC)]
    assert patient_repository.save_calls == []


@pytest.mark.parametrize(
    ("status", "deactivated_at", "expected_active"),
    [
        (PatientStatus.ACTIVE, None, True),
        (PatientStatus.INACTIVE, FIXED_NOW, False),
    ],
)
def test_get_patient_eligibility_returns_only_id_and_active_flag(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
    status: PatientStatus,
    deactivated_at: datetime | None,
    expected_active: bool,
) -> None:
    patient_repository.seed(
        _patient(
            first_name="Ana",
            last_name="Garcia",
            status=status,
            deactivated_at=deactivated_at,
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    use_case = GetPatientEligibilityUseCase(patient_repository=patient_repository)

    output = use_case.execute(1)

    assert output.patient_id == 1
    assert output.is_active is expected_active
    assert output.model_dump(by_alias=True) == {
        "patientId": 1,
        "isActive": expected_active,
    }
    assert set(output.model_fields) == {"patient_id", "is_active"}
    assert patient_repository.get_by_id_calls == [1]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    assert account_directory.lookup_calls == []
    assert appointments_directory.list_calls == []


def test_get_patient_eligibility_missing_raises_not_found(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    appointments_directory: FakeAppointmentsDirectory,
) -> None:
    use_case = GetPatientEligibilityUseCase(patient_repository=patient_repository)

    with pytest.raises(PatientNotFoundException):
        use_case.execute(999)

    assert patient_repository.get_by_id_calls == [999]
    assert patient_repository.save_calls == []
    assert patient_repository.revoke_link_if_matches_calls == []
    assert account_directory.lookup_calls == []
    assert appointments_directory.list_calls == []
