"""Pruebas unitarias de los DTOs de pacientes."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from services.users.app.application.dtos.appointment_dtos import (
    AppointmentListQuery,
    AppointmentSummaryOutput,
    PatientEligibilityOutput,
)
from services.users.app.application.dtos.patient_dtos import (
    ChangePatientDniInput,
    LinkAccountInput,
    ListPatientsQuery,
    PatientOutput,
    RegisterPatientInput,
    SearchPatientsQuery,
    UpdatePatientInput,
)
from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentSummary,
)

VALID_PAYLOAD = {
    "firstName": "Ana",
    "lastName": "Garcia",
    "dni": "1234567",
    "dateOfBirth": "1990-01-01",
    "phone": "5551234567",
    "email": "patient@example.com",
    "address": "Calle Falsa 123",
}


def make_register_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = dict(VALID_PAYLOAD)
    payload.update(overrides)
    return payload


def test_register_patient_normalizes_valid_input() -> None:
    data = RegisterPatientInput(
        firstName="  Ana Maria  ",
        lastName="  Garcia  ",
        dni="  1234567  ",
        dateOfBirth="1990-01-01",
        phone="  5551234567  ",
        email="  Patient@Example.COM  ",
        address="  Calle Falsa 123  ",
        linkedAccountId=7,
    )

    assert data.first_name == "Ana Maria"
    assert data.last_name == "Garcia"
    assert data.dni == "1234567"
    assert data.date_of_birth == date(1990, 1, 1)
    assert data.phone == "5551234567"
    assert data.email == "patient@example.com"
    assert data.address == "Calle Falsa 123"
    assert data.linked_account_id == 7


def test_register_patient_accepts_snake_case_field_names() -> None:
    data = RegisterPatientInput(
        first_name="Ana",
        last_name="Garcia",
        dni="1234567",
        date_of_birth=date(1990, 1, 1),
        phone="5551234567",
        email="ana@example.com",
        address="Calle 1",
        linked_account_id=3,
    )

    assert data.linked_account_id == 3


def test_register_patient_linked_account_is_optional() -> None:
    data = RegisterPatientInput(**VALID_PAYLOAD)

    assert data.linked_account_id is None


def test_register_patient_accepts_leading_zero_dni() -> None:
    data = RegisterPatientInput(**make_register_payload(dni="0000123"))

    assert data.dni == "0000123"


@pytest.mark.parametrize("missing_field", list(VALID_PAYLOAD))
def test_register_patient_rejects_missing_required_field(missing_field: str) -> None:
    payload = make_register_payload()
    payload.pop(missing_field)

    with pytest.raises(ValidationError):
        RegisterPatientInput(**payload)


@pytest.mark.parametrize("field_name", ["firstName", "lastName", "address"])
@pytest.mark.parametrize("value", ["", "   ", "\t"])
def test_register_patient_rejects_empty_required_text(field_name: str, value: str) -> None:
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(**{field_name: value}))


@pytest.mark.parametrize("field_name", ["firstName", "lastName", "address"])
def test_register_patient_text_max_length_boundary(field_name: str) -> None:
    accepted = RegisterPatientInput(**make_register_payload(**{field_name: "a" * 255}))
    assert len(getattr(accepted, _field_name(field_name))) == 255

    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(**{field_name: "a" * 256}))


def _field_name(alias: str) -> str:
    return {
        "firstName": "first_name",
        "lastName": "last_name",
        "address": "address",
    }[alias]


def test_register_patient_email_max_length_boundary() -> None:
    accepted_email = f"{'a' * 243}@example.com"
    assert len(accepted_email) == 255
    accepted = RegisterPatientInput(**make_register_payload(email=accepted_email))
    assert accepted.email == accepted_email

    rejected_email = f"{'a' * 244}@example.com"
    assert len(rejected_email) == 256
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(email=rejected_email))


@pytest.mark.parametrize("dni", ["", "123456", "12345678", "12345a7", "123 4567", "abcdefg"])
def test_register_patient_rejects_invalid_dni(dni: str) -> None:
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(dni=dni))


@pytest.mark.parametrize(
    "phone",
    ["", "555123456", "55512345678", "555123456a", "555 123 456"],
)
def test_register_patient_rejects_invalid_phone(phone: str) -> None:
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(phone=phone))


@pytest.mark.parametrize(
    "email",
    [
        "",
        "   ",
        "not-an-email",
        "user@",
        "@example.com",
        "user@example",
        "user name@example.com",
        "user@example..com",
    ],
)
def test_register_patient_rejects_invalid_email(email: str) -> None:
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(email=email))


def test_register_patient_rejects_future_date_of_birth() -> None:
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()

    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(dateOfBirth=tomorrow))


def test_register_patient_accepts_today_date_of_birth() -> None:
    today = datetime.now(UTC).date()
    data = RegisterPatientInput(**make_register_payload(dateOfBirth=today.isoformat()))

    assert data.date_of_birth == today


@pytest.mark.parametrize("value", ["not-a-date", "2026-02-30", "", "1990-1-1"])
def test_register_patient_rejects_invalid_date_of_birth(value: str) -> None:
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(dateOfBirth=value))


@pytest.mark.parametrize("value", [0, -1, True, False, "7", 1.5])
def test_register_patient_rejects_invalid_linked_account_id(value: object) -> None:
    with pytest.raises(ValidationError):
        RegisterPatientInput(**make_register_payload(linkedAccountId=value))


def test_register_patient_accepts_null_linked_account_id() -> None:
    data = RegisterPatientInput(**make_register_payload(linkedAccountId=None))

    assert data.linked_account_id is None


def test_register_patient_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError) as error_info:
        RegisterPatientInput(**make_register_payload(role="admin"))

    assert any(error["type"] == "extra_forbidden" for error in error_info.value.errors())


def test_update_patient_accepts_single_field_and_tracks_fields_set() -> None:
    data = UpdatePatientInput(firstName="  Maria  ")

    assert data.first_name == "Maria"
    assert data.last_name is None
    assert data.model_fields_set == {"first_name"}
    assert data.model_dump(exclude_unset=True, by_alias=True) == {"firstName": "Maria"}


@pytest.mark.parametrize(
    ("field_alias", "value", "attribute_name", "expected"),
    [
        ("firstName", "  Maria  ", "first_name", "Maria"),
        ("lastName", "  Perez  ", "last_name", "Perez"),
        ("dateOfBirth", "1985-05-20", "date_of_birth", date(1985, 5, 20)),
        ("phone", " 5559876543 ", "phone", "5559876543"),
        ("email", " Maria@Example.COM ", "email", "maria@example.com"),
        ("address", " Calle 456 ", "address", "Calle 456"),
    ],
)
def test_update_patient_normalizes_each_supported_field(
    field_alias: str,
    value: object,
    attribute_name: str,
    expected: object,
) -> None:
    data = UpdatePatientInput(**{field_alias: value})

    assert getattr(data, attribute_name) == expected
    assert data.model_fields_set == {attribute_name}


def test_update_patient_rejects_empty_payload() -> None:
    with pytest.raises(ValidationError):
        UpdatePatientInput()


@pytest.mark.parametrize(
    "field_alias",
    ["firstName", "lastName", "dateOfBirth", "phone", "email", "address"],
)
def test_update_patient_rejects_supplied_null(field_alias: str) -> None:
    with pytest.raises(ValidationError):
        UpdatePatientInput(**{field_alias: None})


@pytest.mark.parametrize(
    ("field_alias", "value"),
    [
        ("firstName", "   "),
        ("lastName", ""),
        ("phone", "123"),
        ("phone", ""),
        ("email", "invalid"),
        ("email", "   "),
        ("address", "  "),
        ("dateOfBirth", "not-a-date"),
        ("dateOfBirth", (datetime.now(UTC).date() + timedelta(days=1)).isoformat()),
    ],
)
def test_update_patient_rejects_invalid_supplied_values(field_alias: str, value: str) -> None:
    with pytest.raises(ValidationError):
        UpdatePatientInput(**{field_alias: value})


@pytest.mark.parametrize("value", ["1234567", "7654321"])
def test_update_patient_rejects_dni_field_even_if_same(value: str) -> None:
    with pytest.raises(ValidationError) as error_info:
        UpdatePatientInput(dni=value)

    errors = error_info.value.errors()
    assert any(error["type"] == "extra_forbidden" for error in errors)


def test_update_patient_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        UpdatePatientInput(firstName="Maria", status="inactive")


@pytest.mark.parametrize("field_alias", ["firstName", "lastName", "address"])
def test_update_patient_text_max_length_boundary(field_alias: str) -> None:
    accepted = UpdatePatientInput(**{field_alias: "a" * 255})
    assert len(getattr(accepted, _field_name(field_alias))) == 255

    with pytest.raises(ValidationError):
        UpdatePatientInput(**{field_alias: "a" * 256})


def test_change_patient_dni_normalizes_valid_value() -> None:
    data = ChangePatientDniInput(dni="  0000123  ")

    assert data.dni == "0000123"


@pytest.mark.parametrize("dni", ["", "   ", "123456", "12345678", "12345a7"])
def test_change_patient_dni_rejects_invalid_values(dni: str) -> None:
    with pytest.raises(ValidationError):
        ChangePatientDniInput(dni=dni)


def test_change_patient_dni_rejects_missing_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ChangePatientDniInput()
    with pytest.raises(ValidationError):
        ChangePatientDniInput(dni="1234567", reason="typo")


@pytest.mark.parametrize("account_id", [1, 42, 500])
def test_link_account_input_accepts_positive_integers(account_id: int) -> None:
    by_alias = LinkAccountInput(accountId=account_id)
    by_name = LinkAccountInput(account_id=account_id)

    assert by_alias.account_id == account_id
    assert by_name.account_id == account_id


@pytest.mark.parametrize("account_id", [0, -1, True, False, "5", 1.5, None])
def test_link_account_input_rejects_invalid_values(account_id: object) -> None:
    with pytest.raises(ValidationError):
        LinkAccountInput(accountId=account_id)


def test_link_account_input_rejects_missing_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        LinkAccountInput()
    with pytest.raises(ValidationError):
        LinkAccountInput(accountId=1, patientId=2)


def test_search_patients_query_defaults_to_all_absent() -> None:
    query = SearchPatientsQuery()

    assert query.dni is None
    assert query.first_name is None
    assert query.last_name is None


def test_search_patients_query_trims_and_treats_blank_as_absent() -> None:
    query = SearchPatientsQuery(
        dni="  1234567  ",
        firstName="   ",
        lastName="  %_  ",
    )

    assert query.dni == "1234567"
    assert query.first_name is None
    assert query.last_name == "%_"


def test_search_patients_query_accepts_snake_case_and_wildcards() -> None:
    query = SearchPatientsQuery(first_name="  %An_  ", last_name="Ga_ia", dni="%")

    assert query.first_name == "%An_"
    assert query.last_name == "Ga_ia"
    assert query.dni == "%"


@pytest.mark.parametrize("field_alias", ["firstName", "lastName"])
def test_search_patients_query_name_max_length_boundary(field_alias: str) -> None:
    accepted = SearchPatientsQuery(**{field_alias: "a" * 255})
    assert len(getattr(accepted, _field_name(field_alias))) == 255

    with pytest.raises(ValidationError):
        SearchPatientsQuery(**{field_alias: "a" * 256})


def test_search_patients_query_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        SearchPatientsQuery(firstName="Ana", page=2)


def test_list_patients_query_defaults_to_active_only() -> None:
    query = ListPatientsQuery()

    assert query.include_inactive is False


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"includeInactive": True}, True),
        ({"includeInactive": False}, False),
        ({"include_inactive": True}, True),
    ],
)
def test_list_patients_query_parses_include_inactive(
    payload: dict[str, object],
    expected: bool,
) -> None:
    assert ListPatientsQuery(**payload).include_inactive is expected


def test_list_patients_query_rejects_invalid_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ListPatientsQuery(includeInactive="not-a-bool")
    with pytest.raises(ValidationError):
        ListPatientsQuery(includeInactive=True, page=1)


def make_patient_output(**overrides: object) -> PatientOutput:
    values: dict[str, object] = {
        "id": 10,
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": "1234567",
        "date_of_birth": date(1990, 1, 1),
        "phone": "5551234567",
        "email": "ana@example.com",
        "address": "Calle Falsa 123",
        "status": PatientStatus.ACTIVE,
        "linked_account_ref": "opaque-ref",
        "created_at": datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        "updated_at": datetime(2026, 1, 3, 3, 4, 5, tzinfo=UTC),
        "deactivated_at": None,
    }
    values.update(overrides)
    return PatientOutput(**values)


def test_patient_output_serializes_camel_case_and_excludes_internal_fields() -> None:
    output = make_patient_output()
    dumped = output.model_dump(by_alias=True)

    assert set(dumped) == {
        "id",
        "firstName",
        "lastName",
        "dni",
        "dateOfBirth",
        "phone",
        "email",
        "address",
        "status",
        "linkedAccountRef",
        "createdAt",
        "updatedAt",
        "deactivatedAt",
    }
    assert "linkedAccountId" not in dumped
    assert "linked_account_id" not in dumped
    assert "password" not in dumped
    assert "passwordHash" not in dumped
    assert dumped["firstName"] == "Ana"
    assert dumped["linkedAccountRef"] == "opaque-ref"
    assert dumped["status"] is PatientStatus.ACTIVE


def test_patient_output_model_fields_exclude_internal_account_id() -> None:
    assert "linked_account_id" not in PatientOutput.model_fields
    assert "linkedAccountId" not in PatientOutput.model_fields


def test_patient_output_serializes_dates_and_utc_timestamps_as_iso_in_json() -> None:
    output = make_patient_output(
        created_at=datetime(2026, 1, 2, 5, 4, 5, tzinfo=timezone(timedelta(hours=2))),
        deactivated_at=datetime(2026, 1, 4, 3, 4, 5, tzinfo=UTC),
    )
    json_output = output.model_dump_json(by_alias=True)

    assert '"dateOfBirth":"1990-01-01"' in json_output
    assert '"createdAt":"2026-01-02T03:04:05Z"' in json_output
    assert '"updatedAt":"2026-01-03T03:04:05Z"' in json_output
    assert '"deactivatedAt":"2026-01-04T03:04:05Z"' in json_output


def test_patient_output_accepts_camel_case_aliases() -> None:
    output = PatientOutput(
        id=1,
        firstName="Ana",
        lastName="Garcia",
        dni="1234567",
        dateOfBirth="1990-01-01",
        phone="5551234567",
        email="ana@example.com",
        address="Calle 1",
        status="inactive",
        linkedAccountRef=None,
        createdAt="2026-01-02T03:04:05Z",
        updatedAt="2026-01-03T03:04:05Z",
        deactivatedAt="2026-01-04T03:04:05Z",
    )

    assert output.status is PatientStatus.INACTIVE
    assert output.linked_account_ref is None
    assert output.created_at.tzinfo is not None


def test_patient_output_rejects_naive_timestamps() -> None:
    with pytest.raises(ValidationError):
        make_patient_output(created_at=datetime(2026, 1, 2, 3, 4, 5))

    with pytest.raises(ValidationError):
        make_patient_output(deactivated_at=datetime(2026, 1, 2, 3, 4, 5))


def test_patient_output_can_be_built_from_patient_entity() -> None:
    patient = Patient(
        first_name="Ana",
        last_name="Garcia",
        dni="1234567",
        date_of_birth=date(1990, 1, 1),
        phone="5551234567",
        email="ana@example.com",
        address="Calle 1",
        status=PatientStatus.INACTIVE,
        linked_account_id=8,
        linked_account_ref="opaque-ref",
        id=4,
        created_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        updated_at=datetime(2026, 1, 3, 3, 4, 5, tzinfo=UTC),
        deactivated_at=datetime(2026, 1, 4, 3, 4, 5, tzinfo=UTC),
    )

    output = PatientOutput.model_validate(patient)
    dumped = output.model_dump(by_alias=True)

    assert dumped["id"] == 4
    assert dumped["linkedAccountRef"] == "opaque-ref"
    assert "linkedAccountId" not in dumped
    assert dumped["status"] is PatientStatus.INACTIVE


def make_appointment_output(**overrides: object) -> AppointmentSummaryOutput:
    payload: dict[str, object] = {
        "appointmentId": 11,
        "scheduledAt": "2026-02-03T10:00:00Z",
        "status": "scheduled",
        "doctorId": 4,
        "doctorFullName": "Dra. Laura Perez",
        "specialtyName": "Cardiologia",
        "patientId": 8,
    }
    payload.update(overrides)
    return AppointmentSummaryOutput(**payload)


def test_appointment_summary_output_declares_all_required_fields() -> None:
    assert set(AppointmentSummaryOutput.model_fields) == {
        "appointment_id",
        "scheduled_at",
        "status",
        "doctor_id",
        "doctor_full_name",
        "specialty_name",
        "patient_id",
    }
    for field_name in AppointmentSummaryOutput.model_fields:
        assert AppointmentSummaryOutput.model_fields[field_name].is_required()


def test_appointment_summary_output_serializes_camel_case_and_utc() -> None:
    output = make_appointment_output(
        scheduledAt=datetime(2026, 2, 3, 12, 0, 0, tzinfo=timezone(timedelta(hours=2))),
    )
    dumped = output.model_dump(by_alias=True)
    json_output = output.model_dump_json(by_alias=True)

    assert set(dumped) == {
        "appointmentId",
        "scheduledAt",
        "status",
        "doctorId",
        "doctorFullName",
        "specialtyName",
        "patientId",
    }
    assert dumped["scheduledAt"] == datetime(2026, 2, 3, 10, 0, 0, tzinfo=UTC)
    assert '"scheduledAt":"2026-02-03T10:00:00Z"' in json_output


def test_appointment_summary_output_accepts_snake_case_and_arbitrary_status() -> None:
    output = AppointmentSummaryOutput(
        appointment_id=11,
        scheduled_at=datetime(2026, 2, 3, 10, 0, 0, tzinfo=UTC),
        status="CANCELADA_POR_PACIENTE (legacy)",
        doctor_id=4,
        doctor_full_name="Dra. Laura Perez",
        specialty_name="Cardiologia",
        patient_id=8,
    )

    assert output.status == "CANCELADA_POR_PACIENTE (legacy)"


def test_appointment_summary_output_can_be_built_from_domain_summary() -> None:
    summary = AppointmentSummary(
        appointment_id=11,
        scheduled_at=datetime(2026, 2, 3, 10, 0, 0, tzinfo=UTC),
        status="completed",
        doctor_id=4,
        doctor_full_name="Dra. Laura Perez",
        specialty_name="Cardiologia",
        patient_id=8,
    )

    output = AppointmentSummaryOutput.model_validate(summary)

    assert output.appointment_id == 11
    assert output.status == "completed"


def test_appointment_summary_output_rejects_naive_scheduled_at() -> None:
    with pytest.raises(ValidationError):
        make_appointment_output(scheduledAt=datetime(2026, 2, 3, 10, 0, 0))


@pytest.mark.parametrize(
    "field",
    ["status", "doctorFullName", "specialtyName"],
)
def test_appointment_summary_output_rejects_blank_text_fields(field: str) -> None:
    for blank in ("", "   "):
        with pytest.raises(ValidationError):
            make_appointment_output(**{field: blank})


@pytest.mark.parametrize(
    "missing",
    [
        "appointmentId",
        "scheduledAt",
        "status",
        "doctorId",
        "doctorFullName",
        "specialtyName",
        "patientId",
    ],
)
def test_appointment_summary_output_rejects_missing_required_fields(missing: str) -> None:
    payload: dict[str, object] = {
        "appointmentId": 11,
        "scheduledAt": "2026-02-03T10:00:00Z",
        "status": "scheduled",
        "doctorId": 4,
        "doctorFullName": "Dra. Laura Perez",
        "specialtyName": "Cardiologia",
        "patientId": 8,
    }
    payload.pop(missing)

    with pytest.raises(ValidationError):
        AppointmentSummaryOutput(**payload)


def test_appointment_summary_output_ignores_extra_fields() -> None:
    output = make_appointment_output(patientEmail="ana@example.com")

    assert "patientEmail" not in output.model_dump(by_alias=True)


def test_appointment_list_query_uses_domain_order_enum() -> None:
    assert AppointmentListQuery.model_fields["order"].annotation is AppointmentOrder
    assert AppointmentListQuery.model_fields["order"].default is AppointmentOrder.DESC


def test_appointment_list_query_accepts_only_domain_order_values() -> None:
    assert AppointmentListQuery().order is AppointmentOrder.DESC
    assert AppointmentListQuery(order="desc").order is AppointmentOrder.DESC
    assert AppointmentListQuery(order="asc").order is AppointmentOrder.ASC
    assert AppointmentListQuery(order=AppointmentOrder.ASC).order is AppointmentOrder.ASC

    for invalid in ("ASC", "DESC", "ascending", "", " asc ", 1):
        with pytest.raises(ValidationError):
            AppointmentListQuery(order=invalid)


def test_appointment_list_query_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        AppointmentListQuery(order="asc", patientId=8)


def test_patient_eligibility_output_serializes_aliases() -> None:
    output = PatientEligibilityOutput(patientId=8, isActive=True)

    assert output.model_dump(by_alias=True) == {"patientId": 8, "isActive": True}
    assert PatientEligibilityOutput(patient_id=8, is_active=False).model_dump(
        by_alias=True
    ) == {"patientId": 8, "isActive": False}


def test_patient_eligibility_output_requires_both_fields() -> None:
    with pytest.raises(ValidationError):
        PatientEligibilityOutput(patientId=8)
    with pytest.raises(ValidationError):
        PatientEligibilityOutput(isActive=False)


def test_patient_eligibility_output_ignores_extra_fields() -> None:
    output = PatientEligibilityOutput(patientId=8, isActive=False, email="ana@example.com")

    assert "email" not in output.model_dump(by_alias=True)
