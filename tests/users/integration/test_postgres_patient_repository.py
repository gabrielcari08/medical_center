"""Pruebas de integración de lectura, búsqueda y listado en PostgresPatientRepository."""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    DuplicateDniException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import AccountLinkBinding
from services.users.app.infrastructure.db.models.patient_model import PatientModel
from services.users.app.infrastructure.repositories.postgres_patient_repository import (
    PostgresPatientRepository,
)

pytestmark = pytest.mark.integration

_DNI_SEQUENCE = itertools.count(1_000_001)


@pytest.fixture
def db_session(
    session_factory: sessionmaker[Session],
    run_migrations: None,
) -> Iterator[Session]:
    del run_migrations
    with session_factory() as session:
        yield session


def _seed_patient(session: Session, **overrides: object) -> PatientModel:
    sequence = next(_DNI_SEQUENCE)
    now = datetime.now(UTC)
    values: dict[str, object] = {
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": f"{sequence:07d}",
        "date_of_birth": date(1990, 1, 15),
        "phone": "5551234567",
        "email": f"patient{sequence}@example.com",
        "address": "Calle Falsa 123",
        "status": PatientStatus.ACTIVE.value,
        "linked_account_id": None,
        "linked_account_ref": None,
        "created_at": now,
        "updated_at": now,
        "deactivated_at": None,
    }
    values.update(overrides)
    if values["status"] == PatientStatus.INACTIVE.value and values["deactivated_at"] is None:
        values["deactivated_at"] = now
    model = PatientModel(**values)
    session.add(model)
    session.commit()
    session.refresh(model)
    return model


def test_get_by_id_lookup_returns_active_patient_with_all_fields(
    db_session: Session,
) -> None:
    seeded = _seed_patient(
        db_session,
        first_name="Ana Maria",
        last_name="Garcia",
        dni="0012345",
        phone="5559876543",
        email="ana.maria@example.com",
        address="Avenida Siempre Viva 742",
        linked_account_id=55,
        linked_account_ref="opaque-ref-55",
    )
    repository = PostgresPatientRepository(db_session)

    patient = repository.get_by_id(seeded.id)

    assert patient == Patient(
        id=seeded.id,
        first_name="Ana Maria",
        last_name="Garcia",
        dni="0012345",
        date_of_birth=date(1990, 1, 15),
        phone="5559876543",
        email="ana.maria@example.com",
        address="Avenida Siempre Viva 742",
        status=PatientStatus.ACTIVE,
        linked_account_id=55,
        linked_account_ref="opaque-ref-55",
        created_at=seeded.created_at,
        updated_at=seeded.updated_at,
        deactivated_at=None,
    )
    assert patient is not None
    assert patient.created_at is not None
    assert patient.created_at.tzinfo is not None
    assert patient.updated_at is not None
    assert patient.updated_at.tzinfo is not None


def test_get_by_id_lookup_returns_inactive_patient_with_deactivated_at(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    deactivated_at = created_at + timedelta(days=3)
    seeded = _seed_patient(
        db_session,
        status=PatientStatus.INACTIVE.value,
        created_at=created_at,
        updated_at=deactivated_at,
        deactivated_at=deactivated_at,
    )
    repository = PostgresPatientRepository(db_session)

    patient = repository.get_by_id(seeded.id)

    assert patient is not None
    assert patient.status is PatientStatus.INACTIVE
    assert patient.deactivated_at == deactivated_at


def test_get_by_id_lookup_returns_none_for_missing_patient(db_session: Session) -> None:
    repository = PostgresPatientRepository(db_session)

    assert repository.get_by_id(999_999) is None


def test_get_by_dni_lookup_returns_exact_patient_preserving_leading_zeros(
    db_session: Session,
) -> None:
    active = _seed_patient(db_session, dni="0012345", first_name="Ana")
    inactive = _seed_patient(
        db_session,
        dni="0099999",
        first_name="Ines",
        status=PatientStatus.INACTIVE.value,
    )
    repository = PostgresPatientRepository(db_session)

    active_patient = repository.get_by_dni("0012345")
    inactive_patient = repository.get_by_dni("0099999")

    assert active_patient is not None
    assert active_patient.id == active.id
    assert active_patient.dni == "0012345"
    assert inactive_patient is not None
    assert inactive_patient.id == inactive.id
    assert inactive_patient.status is PatientStatus.INACTIVE
    assert repository.get_by_dni("12345") is None
    assert repository.get_by_dni("0012346") is None
    assert repository.get_by_dni("0000000") is None


def test_get_by_linked_account_id_lookup_matches_active_and_inactive_records(
    db_session: Session,
) -> None:
    active = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
    )
    inactive = _seed_patient(
        db_session,
        linked_account_id=20,
        linked_account_ref="ref-20",
        status=PatientStatus.INACTIVE.value,
    )
    _seed_patient(db_session, linked_account_id=None, linked_account_ref=None)
    repository = PostgresPatientRepository(db_session)

    active_patient = repository.get_by_linked_account_id(10)
    inactive_patient = repository.get_by_linked_account_id(20)

    assert active_patient is not None
    assert active_patient.id == active.id
    assert active_patient.linked_account_ref == "ref-10"
    assert inactive_patient is not None
    assert inactive_patient.id == inactive.id
    assert inactive_patient.status is PatientStatus.INACTIVE
    assert repository.get_by_linked_account_id(999) is None
    assert repository.get_by_linked_account_id(0) is None


def test_list_all_reads_only_active_patients_by_default_with_case_insensitive_order(
    db_session: Session,
) -> None:
    first = _seed_patient(db_session, first_name="Zoe", last_name="Garcia")
    second = _seed_patient(db_session, first_name="ana", last_name="Garcia")
    third = _seed_patient(db_session, first_name="Ana", last_name="Lopez")
    fourth = _seed_patient(db_session, first_name="Ana", last_name="Garcia")
    inactive = _seed_patient(
        db_session,
        first_name="Aaa",
        last_name="Aaa",
        status=PatientStatus.INACTIVE.value,
    )
    repository = PostgresPatientRepository(db_session)

    patients = repository.list_all(include_inactive=False)

    assert [patient.id for patient in patients] == [
        second.id,
        fourth.id,
        first.id,
        third.id,
    ]
    assert all(patient.status is PatientStatus.ACTIVE for patient in patients)
    assert inactive.id not in {patient.id for patient in patients}


def test_list_all_reads_inactive_patients_when_requested_with_same_ordering(
    db_session: Session,
) -> None:
    zoe = _seed_patient(db_session, first_name="Zoe", last_name="Garcia")
    inactive = _seed_patient(
        db_session,
        first_name="Aaa",
        last_name="Aaa",
        status=PatientStatus.INACTIVE.value,
    )
    ana = _seed_patient(db_session, first_name="Ana", last_name="Lopez")
    repository = PostgresPatientRepository(db_session)

    patients = repository.list_all(include_inactive=True)

    assert [patient.id for patient in patients] == [inactive.id, zoe.id, ana.id]
    assert patients[0].status is PatientStatus.INACTIVE
    assert patients[0].deactivated_at is not None


def test_list_all_returns_complete_limited_ordered_result_set(
    db_session: Session,
) -> None:
    seeded = [
        _seed_patient(
            db_session,
            first_name=f"Nombre {index:02d}",
            last_name=f"Apellido {24 - index:02d}",
        )
        for index in range(25)
    ]
    repository = PostgresPatientRepository(db_session)

    patients = repository.list_all(include_inactive=False)

    assert len(patients) == 25
    expected_ids = [
        model.id
        for model in sorted(
            seeded,
            key=lambda model: (
                model.last_name.lower(),
                model.first_name.lower(),
                model.id,
            ),
        )
    ]
    assert [patient.id for patient in patients] == expected_ids


def test_list_all_reads_duplicate_phone_and_email_rows(db_session: Session) -> None:
    first = _seed_patient(
        db_session,
        first_name="Ana",
        last_name="Garcia",
        phone="5551234567",
        email="shared@example.com",
    )
    second = _seed_patient(
        db_session,
        first_name="Luis",
        last_name="Perez",
        phone="5551234567",
        email="shared@example.com",
        dni="0099997",
    )
    repository = PostgresPatientRepository(db_session)

    patients = repository.list_all(include_inactive=False)

    assert [patient.id for patient in patients] == [first.id, second.id]
    assert all(patient.phone == "5551234567" for patient in patients)
    assert all(patient.email == "shared@example.com" for patient in patients)


def test_search_reads_only_active_patients_even_when_inactive_matches(
    db_session: Session,
) -> None:
    active = _seed_patient(db_session, first_name="Ana", last_name="Garcia")
    _seed_patient(
        db_session,
        first_name="Ana",
        last_name="Garcia",
        dni="0099998",
        status=PatientStatus.INACTIVE.value,
    )
    repository = PostgresPatientRepository(db_session)

    patients = repository.search(None, "Ana", "Garcia")

    assert [patient.id for patient in patients] == [active.id]


def test_search_by_dni_is_exact_and_preserves_leading_zeros(
    db_session: Session,
) -> None:
    target = _seed_patient(db_session, dni="0012345", first_name="Ana")
    _seed_patient(db_session, dni="0012346", first_name="Otra")
    repository = PostgresPatientRepository(db_session)

    assert [patient.id for patient in repository.search("0012345", None, None)] == [
        target.id
    ]
    assert repository.search("12345", None, None) == []
    assert repository.search("001234", None, None) == []
    assert repository.search(None, None, None) != []


def test_search_uses_case_insensitive_partial_name_matching_and_and_semantics(
    db_session: Session,
) -> None:
    first = _seed_patient(db_session, first_name="Ana Maria", last_name="Garcia")
    second = _seed_patient(db_session, first_name="Mariana", last_name="Garcia")
    third = _seed_patient(db_session, first_name="Ana", last_name="Lopez")
    repository = PostgresPatientRepository(db_session)

    first_name_matches = repository.search(None, "ANa", None)
    last_name_matches = repository.search(None, None, "gArCi")
    both_matches = repository.search(None, "ana", "garcia")

    assert [patient.id for patient in first_name_matches] == [
        first.id,
        second.id,
        third.id,
    ]
    assert [patient.id for patient in last_name_matches] == [
        first.id,
        second.id,
    ]
    assert [patient.id for patient in both_matches] == [first.id, second.id]


def test_search_treats_like_wildcards_and_backslashes_as_literal_characters(
    db_session: Session,
) -> None:
    percent = _seed_patient(db_session, first_name="Ana%", last_name="Uno")
    underscore = _seed_patient(db_session, first_name="Ana_", last_name="Dos")
    backslash = _seed_patient(db_session, first_name="Ana\\X", last_name="Tres")
    plain = _seed_patient(db_session, first_name="AnaX", last_name="Cuatro")
    repository = PostgresPatientRepository(db_session)

    assert [patient.id for patient in repository.search(None, "%", None)] == [percent.id]
    assert [patient.id for patient in repository.search(None, "_", None)] == [
        underscore.id
    ]
    assert [patient.id for patient in repository.search(None, "\\", None)] == [
        backslash.id
    ]
    assert [patient.id for patient in repository.search(None, "Ana%", None)] == [
        percent.id
    ]
    assert [patient.id for patient in repository.search(None, "Ana_", None)] == [
        underscore.id
    ]
    assert plain.id not in {
        patient.id for patient in repository.search(None, "Ana%", None)
    }


def test_search_with_absent_criteria_returns_all_active_ordered_without_limit(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    seeded = [
        _seed_patient(
            db_session,
            first_name=f"Paciente {index:02d}",
            last_name=f"Apellido {24 - index:02d}",
        )
        for index in range(25)
    ]
    repository = PostgresPatientRepository(db_session)

    patients = repository.search(None, None, None)

    assert len(patients) == 25
    expected_ids = [
        model.id
        for model in sorted(
            seeded,
            key=lambda model: (
                model.last_name.lower(),
                model.first_name.lower(),
                model.id,
            ),
        )
    ]
    assert [patient.id for patient in patients] == expected_ids
    with session_factory() as other_session:
        assert len(PostgresPatientRepository(other_session).list_all(False)) == 25


def test_search_returns_empty_list_when_no_patient_matches(db_session: Session) -> None:
    _seed_patient(db_session, first_name="Ana", last_name="Garcia")
    repository = PostgresPatientRepository(db_session)

    assert repository.search("9999999", None, None) == []
    assert repository.search(None, "NoExiste", None) == []
    assert repository.search(None, None, "NoExiste") == []
    assert repository.search("9999999", "Ana", "Garcia") == []


def _new_entity(**overrides: object) -> Patient:
    values: dict[str, object] = {
        "first_name": "Ana",
        "last_name": "Garcia",
        "dni": "0012345",
        "date_of_birth": date(1990, 1, 15),
        "phone": "5551234567",
        "email": "ana@example.com",
        "address": "Calle Falsa 123",
    }
    values.update(overrides)
    return Patient.create_new(**values)  # type: ignore[arg-type]


def test_add_persists_active_patient_with_generated_identity_and_utc_timestamps(
    db_session: Session,
) -> None:
    repository = PostgresPatientRepository(db_session)
    before = datetime.now(UTC)

    persisted = repository.add(_new_entity())

    after = datetime.now(UTC)
    assert persisted.id is not None
    assert persisted.id > 0
    assert persisted.first_name == "Ana"
    assert persisted.last_name == "Garcia"
    assert persisted.dni == "0012345"
    assert persisted.date_of_birth == date(1990, 1, 15)
    assert persisted.phone == "5551234567"
    assert persisted.email == "ana@example.com"
    assert persisted.address == "Calle Falsa 123"
    assert persisted.status is PatientStatus.ACTIVE
    assert persisted.linked_account_id is None
    assert persisted.linked_account_ref is None
    assert persisted.deactivated_at is None
    assert persisted.created_at is not None
    assert persisted.updated_at is not None
    assert persisted.created_at.tzinfo is not None
    assert persisted.created_at.utcoffset() == timedelta(0)
    assert before <= persisted.created_at <= after
    assert before <= persisted.updated_at <= after


def test_add_persists_linked_active_patient(db_session: Session) -> None:
    repository = PostgresPatientRepository(db_session)
    entity = _new_entity(
        linked_account_id=7,
        linked_account_ref="opaque-ref-7",
    )

    persisted = repository.add(entity)
    assert persisted.id is not None

    db_session.commit()
    reloaded = repository.get_by_id(persisted.id)

    assert reloaded is not None
    assert reloaded.linked_account_id == 7
    assert reloaded.linked_account_ref == "opaque-ref-7"
    assert reloaded.status is PatientStatus.ACTIVE


def test_add_does_not_commit_and_can_be_rolled_back(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    repository = PostgresPatientRepository(db_session)
    persisted = repository.add(_new_entity(dni="0011111"))
    assert persisted.id is not None

    with session_factory() as other_session:
        assert PostgresPatientRepository(other_session).get_by_id(persisted.id) is None

    db_session.rollback()
    assert repository.get_by_id(persisted.id) is None


def test_add_rejects_entity_that_is_already_persisted(db_session: Session) -> None:
    repository = PostgresPatientRepository(db_session)
    seeded = _seed_patient(db_session)
    entity = repository.get_by_id(seeded.id)
    assert entity is not None

    with pytest.raises(ValueError):
        repository.add(entity)


@pytest.mark.parametrize(
    "existing_status",
    [PatientStatus.ACTIVE.value, PatientStatus.INACTIVE.value],
)
def test_add_maps_duplicate_dni_constraint_across_statuses(
    db_session: Session,
    existing_status: str,
) -> None:
    existing = _seed_patient(db_session, dni="0012345", status=existing_status)
    repository = PostgresPatientRepository(db_session)

    with pytest.raises(DuplicateDniException):
        repository.add(_new_entity(dni="0012345", email="otro@example.com"))

    db_session.rollback()
    reloaded = repository.get_by_dni("0012345")
    assert reloaded is not None
    assert reloaded.id == existing.id


def test_add_maps_duplicate_linked_account_constraint(db_session: Session) -> None:
    existing = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
    )
    repository = PostgresPatientRepository(db_session)

    with pytest.raises(AccountAlreadyLinkedException):
        repository.add(
            _new_entity(
                dni="0011111",
                email="otro@example.com",
                linked_account_id=10,
                linked_account_ref="ref-nueva",
            )
        )

    db_session.rollback()
    reloaded = repository.get_by_linked_account_id(10)
    assert reloaded is not None
    assert reloaded.id == existing.id
    assert reloaded.linked_account_ref == "ref-10"


def test_add_unknown_constraint_error_surfaces_for_rollback(
    db_session: Session,
) -> None:
    _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-compartida",
    )
    repository = PostgresPatientRepository(db_session)

    with pytest.raises(IntegrityError):
        repository.add(
            _new_entity(
                dni="0011111",
                email="otro@example.com",
                linked_account_id=11,
                linked_account_ref="ref-compartida",
            )
        )

    db_session.rollback()
    assert repository.get_by_linked_account_id(11) is None


def test_save_updates_mutable_fields_link_and_timestamps(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        first_name="Ana",
        last_name="Garcia",
        dni="0012345",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    patient = repository.get_by_id(seeded.id)
    assert patient is not None

    changed_at = created_at + timedelta(hours=1)
    patient.update_personal_info(
        first_name="Ana Maria",
        last_name="Lopez",
        date_of_birth=date(1985, 5, 20),
        phone="5550001111",
        email="ana.nueva@example.com",
        address="Nueva Direccion 456",
        now=changed_at,
    )
    patient.change_dni("0098765", changed_at)
    patient.link_account(7, "opaque-ref-7", changed_at)
    persisted = repository.save(patient)

    assert persisted.id == seeded.id
    db_session.commit()
    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.first_name == "Ana Maria"
    assert reloaded.last_name == "Lopez"
    assert reloaded.dni == "0098765"
    assert reloaded.date_of_birth == date(1985, 5, 20)
    assert reloaded.phone == "5550001111"
    assert reloaded.email == "ana.nueva@example.com"
    assert reloaded.address == "Nueva Direccion 456"
    assert reloaded.linked_account_id == 7
    assert reloaded.linked_account_ref == "opaque-ref-7"
    assert reloaded.created_at == created_at
    assert reloaded.updated_at == changed_at


def test_save_persists_inactive_and_reactivated_state(db_session: Session) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    patient = repository.get_by_id(seeded.id)
    assert patient is not None

    deactivated_at = created_at + timedelta(days=1)
    patient.deactivate(deactivated_at)
    repository.save(patient)
    db_session.commit()

    inactive = repository.get_by_id(seeded.id)
    assert inactive is not None
    assert inactive.status is PatientStatus.INACTIVE
    assert inactive.deactivated_at == deactivated_at
    assert inactive.updated_at == deactivated_at

    reactivated_at = deactivated_at + timedelta(days=1)
    inactive.reactivate(reactivated_at)
    repository.save(inactive)
    db_session.commit()

    active = repository.get_by_id(seeded.id)
    assert active is not None
    assert active.status is PatientStatus.ACTIVE
    assert active.deactivated_at is None
    assert active.updated_at == reactivated_at


def test_save_maps_duplicate_dni_constraint_and_leaves_rows_unchanged(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    _seed_patient(db_session, dni="0011111", created_at=created_at, updated_at=created_at)
    target = _seed_patient(
        db_session,
        dni="0022222",
        first_name="Luis",
        created_at=created_at,
        updated_at=created_at,
    )
    original_email = target.email
    repository = PostgresPatientRepository(db_session)
    patient = repository.get_by_id(target.id)
    assert patient is not None
    changed_at = created_at + timedelta(hours=1)
    patient.update_personal_info(
        first_name="Cambiado",
        last_name="Perez",
        date_of_birth=date(1991, 2, 2),
        phone="5550002222",
        email="cambiado@example.com",
        address="Otra 789",
        now=changed_at,
    )
    patient.change_dni("0011111", changed_at)

    with pytest.raises(DuplicateDniException):
        repository.save(patient)

    db_session.rollback()
    reloaded = repository.get_by_id(target.id)
    assert reloaded is not None
    assert reloaded.dni == "0022222"
    assert reloaded.first_name == "Luis"
    assert reloaded.last_name == "Garcia"
    assert reloaded.email == original_email
    assert reloaded.email != "cambiado@example.com"
    assert reloaded.updated_at == created_at


def test_save_maps_duplicate_linked_account_constraint_and_leaves_rows_unchanged(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    first = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
        created_at=created_at,
        updated_at=created_at,
    )
    target = _seed_patient(
        db_session,
        linked_account_id=20,
        linked_account_ref="ref-20",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    patient = repository.get_by_id(target.id)
    assert patient is not None
    patient.link_account(10, "ref-nueva", created_at + timedelta(hours=1))

    with pytest.raises(AccountAlreadyLinkedException):
        repository.save(patient)

    db_session.rollback()
    reloaded_target = repository.get_by_id(target.id)
    reloaded_first = repository.get_by_id(first.id)
    assert reloaded_target is not None
    assert reloaded_target.linked_account_id == 20
    assert reloaded_target.linked_account_ref == "ref-20"
    assert reloaded_target.updated_at == created_at
    assert reloaded_first is not None
    assert reloaded_first.linked_account_id == 10
    assert reloaded_first.linked_account_ref == "ref-10"


def test_save_does_not_commit_changes(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        first_name="Ana",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    patient = repository.get_by_id(seeded.id)
    assert patient is not None
    patient.update_personal_info(
        first_name="Cambiada",
        last_name="Garcia",
        date_of_birth=date(1990, 1, 15),
        phone="5551234567",
        email="ana@example.com",
        address="Calle Falsa 123",
        now=created_at + timedelta(hours=1),
    )
    repository.save(patient)

    with session_factory() as other_session:
        other = PostgresPatientRepository(other_session).get_by_id(seeded.id)
        assert other is not None
        assert other.first_name == "Ana"

    db_session.rollback()
    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.first_name == "Ana"


def test_save_missing_target_raises_patient_not_found(db_session: Session) -> None:
    repository = PostgresPatientRepository(db_session)
    timestamp = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)

    with pytest.raises(PatientNotFoundException):
        repository.save(_new_entity())

    missing = Patient(
        first_name="Ana",
        last_name="Garcia",
        dni="0012345",
        date_of_birth=date(1990, 1, 15),
        phone="5551234567",
        email="ana@example.com",
        address="Calle Falsa 123",
        id=999_999,
        created_at=timestamp,
        updated_at=timestamp,
    )
    with pytest.raises(PatientNotFoundException):
        repository.save(missing)


def _wait_for_lock_waiter(engine: Engine) -> None:
    deadline = time.monotonic() + 5.0
    waiter_query = text(
        """
        SELECT count(*)
        FROM pg_stat_activity
        WHERE datname = current_database()
          AND wait_event_type = 'Lock'
          AND state = 'active'
          AND pid <> pg_backend_pid()
        """
    )
    while time.monotonic() < deadline:
        with engine.connect() as connection:
            waiting_sessions = connection.execute(waiter_query).scalar_one()
        if waiting_sessions:
            return
        time.sleep(0.01)
    raise AssertionError("The second transaction did not block on the patient row lock")


def test_get_by_id_for_update_returns_none_when_missing(db_session: Session) -> None:
    repository = PostgresPatientRepository(db_session)

    assert repository.get_by_id_for_update(999_999) is None


def test_get_by_id_for_update_blocks_second_transaction_until_lock_released(
    session_factory: sessionmaker[Session],
    engine: Engine,
    run_migrations: None,
) -> None:
    del run_migrations
    with session_factory() as first_session:
        seeded = _seed_patient(first_session)
        first_repository = PostgresPatientRepository(first_session)
        locked = first_repository.get_by_id_for_update(seeded.id)
        assert locked is not None
        assert locked.id == seeded.id

        started = threading.Event()
        finished = threading.Event()
        result: dict[str, object] = {}

        def worker() -> None:
            with session_factory() as second_session:
                started.set()
                try:
                    result["patient"] = PostgresPatientRepository(
                        second_session
                    ).get_by_id_for_update(seeded.id)
                except Exception as exc:
                    result["error"] = exc
                finally:
                    second_session.rollback()
                    finished.set()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        assert started.wait(5.0)
        try:
            _wait_for_lock_waiter(engine)
            assert not finished.is_set()
            first_session.commit()
            assert finished.wait(5.0)
            thread.join(5.0)
            assert not thread.is_alive()
            assert "error" not in result
            second_patient = result.get("patient")
            assert isinstance(second_patient, Patient)
            assert second_patient.id == seeded.id
        finally:
            first_session.rollback()
            if thread.is_alive():
                finished.wait(5.0)
                thread.join(5.0)


def test_list_linked_accounts_returns_empty_when_no_patient_has_link(
    db_session: Session,
) -> None:
    _seed_patient(db_session)
    _seed_patient(db_session)
    repository = PostgresPatientRepository(db_session)

    assert repository.list_linked_accounts() == []


def test_list_linked_accounts_returns_ordered_bindings_for_linked_patients(
    db_session: Session,
) -> None:
    _seed_patient(db_session)
    second = _seed_patient(db_session, linked_account_id=200, linked_account_ref="ref-200")
    third = _seed_patient(
        db_session,
        status=PatientStatus.INACTIVE.value,
        linked_account_id=100,
        linked_account_ref="ref-100",
    )
    fourth = _seed_patient(db_session, linked_account_id=300, linked_account_ref="ref-300")
    repository = PostgresPatientRepository(db_session)

    assert repository.list_linked_accounts() == [
        AccountLinkBinding(patient_id=second.id, account_id=200),
        AccountLinkBinding(patient_id=third.id, account_id=100),
        AccountLinkBinding(patient_id=fourth.id, account_id=300),
    ]


def test_revoke_link_if_matches_clears_link_and_updates_timestamp(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    revoked_at = created_at + timedelta(hours=1)

    assert repository.revoke_link_if_matches(seeded.id, 10, revoked_at) is True
    db_session.commit()

    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.linked_account_id is None
    assert reloaded.linked_account_ref is None
    assert reloaded.updated_at == revoked_at
    assert reloaded.created_at == created_at
    assert reloaded.status is PatientStatus.ACTIVE


def test_revoke_link_if_matches_does_nothing_for_mismatched_account_or_patient(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    attempted_at = created_at + timedelta(hours=1)

    assert repository.revoke_link_if_matches(seeded.id, 99, attempted_at) is False
    assert repository.revoke_link_if_matches(999_999, 10, attempted_at) is False
    db_session.commit()

    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.linked_account_id == 10
    assert reloaded.linked_account_ref == "ref-10"
    assert reloaded.updated_at == created_at


def test_revoke_link_if_matches_does_not_clear_replacement_link(
    db_session: Session,
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)
    patient = repository.get_by_id(seeded.id)
    assert patient is not None
    replacement_at = created_at + timedelta(hours=1)
    patient.link_account(20, "ref-20", replacement_at)
    repository.save(patient)
    db_session.commit()

    assert repository.revoke_link_if_matches(
        seeded.id,
        10,
        replacement_at + timedelta(hours=1),
    ) is False
    db_session.commit()

    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.linked_account_id == 20
    assert reloaded.linked_account_ref == "ref-20"
    assert reloaded.updated_at == replacement_at


def test_revoke_link_if_matches_does_not_commit(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    created_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    seeded = _seed_patient(
        db_session,
        linked_account_id=10,
        linked_account_ref="ref-10",
        created_at=created_at,
        updated_at=created_at,
    )
    repository = PostgresPatientRepository(db_session)

    assert repository.revoke_link_if_matches(
        seeded.id,
        10,
        created_at + timedelta(hours=1),
    ) is True

    with session_factory() as other_session:
        other = PostgresPatientRepository(other_session).get_by_id(seeded.id)
        assert other is not None
        assert other.linked_account_id == 10
        assert other.linked_account_ref == "ref-10"

    db_session.rollback()
    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.linked_account_id == 10
    assert reloaded.linked_account_ref == "ref-10"
    assert reloaded.updated_at == created_at


def test_linked_repository_exposes_no_physical_delete_method(db_session: Session) -> None:
    repository = PostgresPatientRepository(db_session)

    assert not hasattr(repository, "delete")
    assert not hasattr(repository, "delete_by_id")

