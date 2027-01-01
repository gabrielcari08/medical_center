"""Pruebas unitarias de la entidad de paciente."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from services.users.app.domain.entities.patient import Patient, PatientStatus, Role
from services.users.app.domain.exceptions.patient_exceptions import (
    InvalidPatientDataException,
    PatientAlreadyActiveException,
    PatientAlreadyInactiveException,
    PatientInactiveException,
)

CREATED_AT = datetime(2026, 1, 10, 10, 0, tzinfo=UTC)
UPDATED_AT = datetime(2026, 1, 10, 10, 5, tzinfo=UTC)
DEACTIVATED_AT = datetime(2026, 1, 10, 10, 10, tzinfo=UTC)
LATER = datetime(2026, 1, 11, 8, 0, tzinfo=UTC)
VALID_DNI = "1234567"
VALID_PHONE = "5551234567"
VALID_EMAIL = "patient@example.com"
VALID_DOB = date(1990, 1, 1)


def make_patient(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": VALID_DNI,
        "date_of_birth": VALID_DOB,
        "phone": VALID_PHONE,
        "email": VALID_EMAIL,
        "address": "Calle Falsa 123",
        "status": PatientStatus.ACTIVE,
        "linked_account_id": None,
        "linked_account_ref": None,
        "id": None,
        "created_at": None,
        "updated_at": None,
        "deactivated_at": None,
    }
    values.update(overrides)
    return Patient(**values)


def make_persisted_patient(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "id": 1,
        "created_at": CREATED_AT,
        "updated_at": UPDATED_AT,
    }
    values.update(overrides)
    return make_patient(**values)


def test_enums_expose_expected_values() -> None:
    assert {role.value for role in Role} == {"admin", "receptionist", "patient", "doctor"}
    assert {status.value for status in PatientStatus} == {"active", "inactive"}


def test_valid_unsaved_active_unlinked_patient() -> None:
    patient = make_patient()

    assert patient.id is None
    assert patient.created_at is None
    assert patient.updated_at is None
    assert patient.deactivated_at is None
    assert patient.status is PatientStatus.ACTIVE
    assert patient.linked_account_id is None
    assert patient.linked_account_ref is None


def test_valid_unsaved_linked_patient() -> None:
    patient = make_patient(linked_account_id=42, linked_account_ref="opaque-reference")

    assert patient.linked_account_id == 42
    assert patient.linked_account_ref == "opaque-reference"


def test_valid_unsaved_inactive_patient_with_deactivation_timestamp() -> None:
    patient = make_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
    )

    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == DEACTIVATED_AT


def test_valid_persisted_active_patient() -> None:
    patient = make_persisted_patient()

    assert patient.id == 1
    assert patient.created_at == CREATED_AT
    assert patient.updated_at == UPDATED_AT


def test_valid_persisted_inactive_linked_patient() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        linked_account_id=7,
        linked_account_ref="reference",
        updated_at=DEACTIVATED_AT,
    )

    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == DEACTIVATED_AT
    assert patient.linked_account_id == 7


def test_text_fields_are_normalized_in_place() -> None:
    patient = make_patient(
        first_name="  Ana Maria  ",
        last_name="  Garcia Lopez  ",
        dni=f"  {VALID_DNI}  ",
        phone=f"  {VALID_PHONE}  ",
        email="  Patient@Example.COM  ",
        address="  Calle Falsa 123  ",
    )

    assert patient.first_name == "Ana Maria"
    assert patient.last_name == "Garcia Lopez"
    assert patient.dni == VALID_DNI
    assert patient.phone == VALID_PHONE
    assert patient.email == "patient@example.com"
    assert patient.address == "Calle Falsa 123"


@pytest.mark.parametrize(
    "field_name",
    ["first_name", "last_name", "dni", "phone", "email", "address"],
)
def test_non_string_text_field_is_rejected(field_name: str) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(**{field_name: 123})


@pytest.mark.parametrize("field_name", ["first_name", "last_name", "address"])
@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_empty_required_text_field_is_rejected(field_name: str, value: str) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(**{field_name: value})


@pytest.mark.parametrize("field_name", ["first_name", "last_name", "address"])
def test_text_field_max_length_boundary(field_name: str) -> None:
    accepted = make_patient(**{field_name: "a" * 255})
    assert len(getattr(accepted, field_name)) == 255

    with pytest.raises(InvalidPatientDataException):
        make_patient(**{field_name: "a" * 256})


def test_email_max_length_boundary() -> None:
    accepted_email = f"{'a' * 243}@example.com"
    assert len(accepted_email) == 255
    patient = make_patient(email=accepted_email)

    assert patient.email == accepted_email

    rejected_email = f"{'a' * 244}@example.com"
    assert len(rejected_email) == 256
    with pytest.raises(InvalidPatientDataException):
        make_patient(email=rejected_email)


@pytest.mark.parametrize(
    "dni",
    ["", "123456", "12345678", "12345a7", "123 4567", "abcdefg"],
)
def test_invalid_dni_is_rejected(dni: str) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(dni=dni)


def test_dni_accepts_leading_zeros() -> None:
    patient = make_patient(dni="0000123")

    assert patient.dni == "0000123"


@pytest.mark.parametrize(
    "phone",
    ["", "555123456", "55512345678", "555123456a", "555 123 456"],
)
def test_invalid_phone_is_rejected(phone: str) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(phone=phone)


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
def test_invalid_email_is_rejected(email: str) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(email=email)


def test_future_date_of_birth_is_rejected() -> None:
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)

    with pytest.raises(InvalidPatientDataException):
        make_patient(date_of_birth=tomorrow)


def test_today_date_of_birth_is_accepted() -> None:
    today = datetime.now(UTC).date()
    patient = make_patient(date_of_birth=today)

    assert patient.date_of_birth == today


@pytest.mark.parametrize("date_of_birth", ["1990-01-01", datetime(1990, 1, 1, tzinfo=UTC)])
def test_invalid_date_of_birth_type_is_rejected(date_of_birth: object) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(date_of_birth=date_of_birth)


@pytest.mark.parametrize("status", ["active", "inactive", "unknown", 1, None])
def test_invalid_status_is_rejected(status: object) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(status=status)


@pytest.mark.parametrize(
    "link_values",
    [
        {"linked_account_id": 1, "linked_account_ref": None},
        {"linked_account_id": None, "linked_account_ref": "reference"},
    ],
)
def test_partial_account_link_is_rejected(link_values: dict[str, object]) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(**link_values)


@pytest.mark.parametrize("account_id", [0, -1, True, "1", 1.5])
def test_invalid_linked_account_id_is_rejected(account_id: object) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(linked_account_id=account_id, linked_account_ref="reference")


@pytest.mark.parametrize("reference", ["", "   ", "a" * 65, 123, None])
def test_invalid_linked_account_ref_is_rejected(reference: object) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(linked_account_id=1, linked_account_ref=reference)


def test_linked_account_ref_max_length_is_accepted() -> None:
    patient = make_patient(linked_account_id=1, linked_account_ref="a" * 64)

    assert len(patient.linked_account_ref or "") == 64


@pytest.mark.parametrize(
    "identity_values",
    [
        {"id": 1, "created_at": None, "updated_at": None},
        {"id": None, "created_at": CREATED_AT, "updated_at": UPDATED_AT},
        {"id": 1, "created_at": CREATED_AT, "updated_at": None},
        {"id": 1, "created_at": None, "updated_at": UPDATED_AT},
    ],
)
def test_inconsistent_persistence_state_is_rejected(
    identity_values: dict[str, object],
) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(**identity_values)


@pytest.mark.parametrize("patient_id", [0, -5, True, "1", 1.0])
def test_invalid_patient_id_is_rejected(patient_id: object) -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(id=patient_id, created_at=CREATED_AT, updated_at=UPDATED_AT)


def test_naive_timestamps_are_rejected() -> None:
    naive = datetime(2026, 1, 10, 10, 0)
    with pytest.raises(InvalidPatientDataException):
        make_patient(id=1, created_at=naive, updated_at=UPDATED_AT)

    with pytest.raises(InvalidPatientDataException):
        make_patient(id=1, created_at=CREATED_AT, updated_at=naive)

    with pytest.raises(InvalidPatientDataException):
        make_patient(
            status=PatientStatus.INACTIVE,
            deactivated_at=naive,
        )


def test_active_patient_with_deactivated_at_is_rejected() -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(status=PatientStatus.ACTIVE, deactivated_at=DEACTIVATED_AT)


def test_inactive_patient_without_deactivated_at_is_rejected() -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(status=PatientStatus.INACTIVE, deactivated_at=None)


def test_updated_at_before_created_at_is_rejected() -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(
            id=1,
            created_at=CREATED_AT,
            updated_at=CREATED_AT - timedelta(seconds=1),
        )


def test_deactivated_at_before_created_at_is_rejected() -> None:
    with pytest.raises(InvalidPatientDataException):
        make_patient(
            id=1,
            created_at=CREATED_AT,
            updated_at=UPDATED_AT,
            status=PatientStatus.INACTIVE,
            deactivated_at=CREATED_AT - timedelta(seconds=1),
        )


def test_equal_timestamps_are_accepted() -> None:
    patient = make_patient(
        id=1,
        created_at=CREATED_AT,
        updated_at=CREATED_AT,
        status=PatientStatus.INACTIVE,
        deactivated_at=CREATED_AT,
    )

    assert patient.updated_at == patient.created_at


def test_create_new_builds_unsaved_active_unlinked_patient() -> None:
    patient = Patient.create_new(
        first_name="Ana",
        last_name="Garcia",
        dni=VALID_DNI,
        date_of_birth=VALID_DOB,
        phone=VALID_PHONE,
        email=VALID_EMAIL,
        address="Calle Falsa 123",
    )

    assert patient.status is PatientStatus.ACTIVE
    assert patient.id is None
    assert patient.created_at is None
    assert patient.updated_at is None
    assert patient.deactivated_at is None
    assert patient.linked_account_id is None
    assert patient.linked_account_ref is None


def test_create_new_accepts_optional_link_data() -> None:
    patient = Patient.create_new(
        first_name="Ana",
        last_name="Garcia",
        dni=VALID_DNI,
        date_of_birth=VALID_DOB,
        phone=VALID_PHONE,
        email="  ANA@Example.COM ",
        address="Calle Falsa 123",
        linked_account_id=9,
        linked_account_ref="opaque-ref",
    )

    assert patient.linked_account_id == 9
    assert patient.linked_account_ref == "opaque-ref"
    assert patient.email == "ana@example.com"
    assert patient.status is PatientStatus.ACTIVE


def test_create_new_revalidates_domain_invariants() -> None:
    with pytest.raises(InvalidPatientDataException):
        Patient.create_new(
            first_name="Ana",
            last_name="Garcia",
            dni="123",
            date_of_birth=VALID_DOB,
            phone=VALID_PHONE,
            email=VALID_EMAIL,
            address="Calle Falsa 123",
        )


def test_update_personal_info_updates_fields_and_timestamp_only() -> None:
    patient = make_persisted_patient(
        linked_account_id=4,
        linked_account_ref="ref",
    )
    original_created_at = patient.created_at
    original_status = patient.status

    patient.update_personal_info(
        first_name="  Maria  ",
        last_name="  Perez  ",
        date_of_birth=date(1985, 5, 20),
        phone="5559876543",
        email="  Maria@Example.COM ",
        address="  Nueva Direccion 456 ",
        now=LATER,
    )

    assert patient.first_name == "Maria"
    assert patient.last_name == "Perez"
    assert patient.date_of_birth == date(1985, 5, 20)
    assert patient.phone == "5559876543"
    assert patient.email == "maria@example.com"
    assert patient.address == "Nueva Direccion 456"
    assert patient.updated_at == LATER
    assert patient.created_at == original_created_at
    assert patient.id == 1
    assert patient.dni == VALID_DNI
    assert patient.status is original_status
    assert patient.linked_account_id == 4
    assert patient.linked_account_ref == "ref"


@pytest.mark.parametrize(
    "field_values",
    [
        {"phone": "123"},
        {"email": "invalid"},
        {"date_of_birth": date(2999, 1, 1)},
        {"first_name": "   "},
    ],
)
def test_update_personal_info_rejects_invalid_data_without_changes(
    field_values: dict[str, object],
) -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))
    arguments: dict[str, object] = {
        "first_name": patient.first_name,
        "last_name": patient.last_name,
        "date_of_birth": patient.date_of_birth,
        "phone": patient.phone,
        "email": patient.email,
        "address": patient.address,
    }
    arguments.update(field_values)

    with pytest.raises(InvalidPatientDataException):
        patient.update_personal_info(**arguments, now=LATER)

    assert vars(patient) == snapshot


def test_update_personal_info_rejects_inactive_patient() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
    )
    snapshot = dict(vars(patient))

    with pytest.raises(PatientInactiveException):
        patient.update_personal_info(
            first_name="Maria",
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            phone=patient.phone,
            email=patient.email,
            address=patient.address,
            now=LATER,
        )

    assert vars(patient) == snapshot


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 1, 10, 9, 0), datetime(2026, 1, 10, 9, 0, tzinfo=UTC)],
)
def test_update_personal_info_rejects_invalid_now_without_changes(now: datetime) -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.update_personal_info(
            first_name="Maria",
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            phone=patient.phone,
            email=patient.email,
            address=patient.address,
            now=now,
        )

    assert vars(patient) == snapshot


def test_change_dni_updates_only_dni_and_timestamp_for_active_patient() -> None:
    patient = make_persisted_patient(linked_account_id=3, linked_account_ref="ref")
    original_created_at = patient.created_at

    patient.change_dni("  7654321  ", LATER)

    assert patient.dni == "7654321"
    assert patient.updated_at == LATER
    assert patient.created_at == original_created_at
    assert patient.first_name == "Ana"
    assert patient.status is PatientStatus.ACTIVE
    assert patient.linked_account_id == 3
    assert patient.linked_account_ref == "ref"


def test_change_dni_is_allowed_for_inactive_patient() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
    )

    patient.change_dni("7654321", LATER)

    assert patient.dni == "7654321"
    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == DEACTIVATED_AT
    assert patient.updated_at == LATER


def test_change_dni_with_same_value_is_a_no_op() -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    patient.change_dni(VALID_DNI, LATER)

    assert vars(patient) == snapshot
    assert patient.updated_at == UPDATED_AT


@pytest.mark.parametrize("new_dni", ["", "123", "12345678", "abcdefg"])
def test_change_dni_rejects_invalid_format_without_changes(new_dni: str) -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.change_dni(new_dni, LATER)

    assert vars(patient) == snapshot


def test_change_dni_rejects_invalid_now_without_changes() -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.change_dni("7654321", datetime(2026, 1, 10, 9, 0, tzinfo=UTC))

    assert vars(patient) == snapshot


def test_deactivate_sets_status_timestamp_and_preserves_other_fields() -> None:
    patient = make_persisted_patient(linked_account_id=8, linked_account_ref="ref")

    patient.deactivate(LATER)

    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == LATER
    assert patient.updated_at == LATER
    assert patient.created_at == CREATED_AT
    assert patient.first_name == "Ana"
    assert patient.dni == VALID_DNI
    assert patient.email == VALID_EMAIL
    assert patient.linked_account_id == 8
    assert patient.linked_account_ref == "ref"


def test_deactivate_rejects_already_inactive_patient() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
    )
    snapshot = dict(vars(patient))

    with pytest.raises(PatientAlreadyInactiveException):
        patient.deactivate(LATER)

    assert vars(patient) == snapshot


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 1, 10, 9, 0), datetime(2026, 1, 10, 9, 0, tzinfo=UTC)],
)
def test_deactivate_rejects_invalid_now_without_changes(now: datetime) -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.deactivate(now)

    assert vars(patient) == snapshot


def test_reactivate_restores_active_status_and_preserves_other_fields() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
        linked_account_id=8,
        linked_account_ref="ref",
    )

    patient.reactivate(LATER)

    assert patient.status is PatientStatus.ACTIVE
    assert patient.deactivated_at is None
    assert patient.updated_at == LATER
    assert patient.created_at == CREATED_AT
    assert patient.first_name == "Ana"
    assert patient.linked_account_id == 8
    assert patient.linked_account_ref == "ref"


def test_reactivate_rejects_already_active_patient() -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(PatientAlreadyActiveException):
        patient.reactivate(LATER)

    assert vars(patient) == snapshot


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 1, 10, 9, 0), datetime(2026, 1, 10, 9, 0, tzinfo=UTC)],
)
def test_reactivate_rejects_invalid_now_without_changes(now: datetime) -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
    )
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.reactivate(now)

    assert vars(patient) == snapshot


def test_link_account_sets_identifier_reference_and_timestamp() -> None:
    patient = make_persisted_patient()

    patient.link_account(15, "opaque-reference", LATER)

    assert patient.linked_account_id == 15
    assert patient.linked_account_ref == "opaque-reference"
    assert patient.updated_at == LATER
    assert patient.created_at == CREATED_AT
    assert patient.status is PatientStatus.ACTIVE
    assert patient.first_name == "Ana"
    assert patient.dni == VALID_DNI


def test_link_account_replaces_existing_association() -> None:
    patient = make_persisted_patient(linked_account_id=4, linked_account_ref="old-ref")

    patient.link_account(12, "new-ref", LATER)

    assert patient.linked_account_id == 12
    assert patient.linked_account_ref == "new-ref"
    assert patient.updated_at == LATER


def test_link_account_is_allowed_for_inactive_patient() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
    )

    patient.link_account(12, "new-ref", LATER)

    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == DEACTIVATED_AT
    assert patient.linked_account_id == 12
    assert patient.linked_account_ref == "new-ref"
    assert patient.updated_at == LATER


@pytest.mark.parametrize(
    ("account_id", "reference"),
    [
        (0, "valid-ref"),
        (-1, "valid-ref"),
        (True, "valid-ref"),
        (5, ""),
        (5, "   "),
        (5, "a" * 65),
    ],
)
def test_link_account_rejects_invalid_data_without_changes(
    account_id: object,
    reference: str,
) -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.link_account(account_id, reference, LATER)  # type: ignore[arg-type]

    assert vars(patient) == snapshot


def test_link_account_rejects_invalid_now_without_changes() -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.link_account(5, "valid-ref", datetime(2026, 1, 10, 9, 0, tzinfo=UTC))

    assert vars(patient) == snapshot


def test_unlink_account_clears_association_and_refreshes_timestamp() -> None:
    patient = make_persisted_patient(linked_account_id=4, linked_account_ref="ref")

    patient.unlink_account(LATER)

    assert patient.linked_account_id is None
    assert patient.linked_account_ref is None
    assert patient.updated_at == LATER
    assert patient.created_at == CREATED_AT
    assert patient.first_name == "Ana"
    assert patient.status is PatientStatus.ACTIVE


def test_unlink_account_is_allowed_for_inactive_linked_patient() -> None:
    patient = make_persisted_patient(
        status=PatientStatus.INACTIVE,
        deactivated_at=DEACTIVATED_AT,
        updated_at=DEACTIVATED_AT,
        linked_account_id=4,
        linked_account_ref="ref",
    )

    patient.unlink_account(LATER)

    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == DEACTIVATED_AT
    assert patient.linked_account_id is None
    assert patient.linked_account_ref is None
    assert patient.updated_at == LATER


def test_unlink_account_without_link_is_a_no_op() -> None:
    patient = make_persisted_patient()
    snapshot = dict(vars(patient))

    patient.unlink_account(LATER)

    assert vars(patient) == snapshot
    assert patient.updated_at == UPDATED_AT


def test_unlink_account_rejects_invalid_now_without_changes() -> None:
    patient = make_persisted_patient(linked_account_id=4, linked_account_ref="ref")
    snapshot = dict(vars(patient))

    with pytest.raises(InvalidPatientDataException):
        patient.unlink_account(datetime(2026, 1, 10, 9, 0, tzinfo=UTC))

    assert vars(patient) == snapshot
