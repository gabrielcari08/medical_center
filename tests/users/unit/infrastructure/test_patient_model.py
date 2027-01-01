"""Pruebas unitarias del modelo ORM de pacientes."""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.schema import CreateIndex, CreateTable

from services.users.app.infrastructure.db.base import Base
from services.users.app.infrastructure.db.models.patient_model import PatientModel

EXPECTED_COLUMNS = {
    "id",
    "first_name",
    "last_name",
    "dni",
    "date_of_birth",
    "phone",
    "email",
    "address",
    "status",
    "linked_account_id",
    "linked_account_ref",
    "created_at",
    "updated_at",
    "deactivated_at",
}


def test_base_is_sqlalchemy_declarative_base() -> None:
    assert issubclass(Base, DeclarativeBase)
    assert PatientModel.__table__.metadata is Base.metadata


def test_patient_model_maps_patients_table_and_columns() -> None:
    table = PatientModel.__table__

    assert table.name == "patients"
    assert set(table.columns.keys()) == EXPECTED_COLUMNS
    assert list(table.primary_key.columns) == [table.c.id]


def test_id_is_integer_identity_primary_key() -> None:
    column = PatientModel.__table__.c.id

    assert isinstance(column.type, Integer)
    assert column.primary_key is True
    assert column.nullable is False
    assert column.identity is not None
    assert column.identity.always is False


def test_required_string_columns_have_expected_lengths_and_nullability() -> None:
    table = PatientModel.__table__
    expected = {
        "first_name": 255,
        "last_name": 255,
        "dni": 7,
        "phone": 10,
        "email": 255,
        "address": 255,
        "status": 10,
    }
    for name, length in expected.items():
        column = table.c[name]
        assert isinstance(column.type, String)
        assert column.type.length == length
        assert column.nullable is False


def test_linked_account_columns_are_nullable_with_expected_types() -> None:
    table = PatientModel.__table__

    assert isinstance(table.c.linked_account_id.type, Integer)
    assert table.c.linked_account_id.nullable is True
    assert isinstance(table.c.linked_account_ref.type, String)
    assert table.c.linked_account_ref.type.length == 64
    assert table.c.linked_account_ref.nullable is True


def test_date_of_birth_is_non_null_date() -> None:
    column = PatientModel.__table__.c.date_of_birth

    assert isinstance(column.type, Date)
    assert column.nullable is False


def test_timestamp_columns_are_timestamptz_with_expected_defaults() -> None:
    table = PatientModel.__table__

    for name in ("created_at", "updated_at"):
        column = table.c[name]
        assert isinstance(column.type, DateTime)
        assert column.type.timezone is True
        assert column.nullable is False
        assert column.server_default is not None
        assert str(column.server_default.arg).lower() == "now()"

    deactivated = table.c.deactivated_at
    assert isinstance(deactivated.type, DateTime)
    assert deactivated.type.timezone is True
    assert deactivated.nullable is True
    assert deactivated.server_default is None


def test_unique_constraints_are_named_and_target_expected_columns() -> None:
    table = PatientModel.__table__
    constraints = {
        constraint.name: [column.name for column in constraint.columns]
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }

    assert constraints == {
        "uq_patients_dni": ["dni"],
        "uq_patients_linked_account_id": ["linked_account_id"],
        "uq_patients_linked_account_ref": ["linked_account_ref"],
    }


def test_check_constraints_names_and_expressions() -> None:
    table = PatientModel.__table__
    constraints = {
        constraint.name: str(constraint.sqltext)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert constraints == {
        "ck_patients_dni_format": "dni ~ '^[0-9]{7}$'",
        "ck_patients_phone_format": "phone ~ '^[0-9]{10}$'",
        "ck_patients_email_lowercase": "email = lower(email)",
        "ck_patients_non_empty_text": (
            "length(btrim(first_name)) > 0 AND length(btrim(last_name)) > 0 "
            "AND length(btrim(address)) > 0"
        ),
        "ck_patients_linked_account_pair": (
            "(linked_account_id IS NULL) = (linked_account_ref IS NULL)"
        ),
        "ck_patients_linked_account_positive": (
            "linked_account_id IS NULL OR linked_account_id > 0"
        ),
        "ck_patients_status_deactivated": (
            "(status = 'active' AND deactivated_at IS NULL) OR "
            "(status = 'inactive' AND deactivated_at IS NOT NULL)"
        ),
        "ck_patients_timestamp_order": (
            "updated_at >= created_at AND "
            "(status = 'active' OR deactivated_at >= created_at)"
        ),
    }


def test_name_order_index_uses_lowercase_names_and_id_tiebreaker() -> None:
    table = PatientModel.__table__
    indexes = {index.name: index for index in table.indexes if isinstance(index, Index)}

    assert set(indexes) == {"ix_patients_name_order"}
    index = indexes["ix_patients_name_order"]
    assert [column.name for column in index.columns] == [
        "last_name",
        "first_name",
        "id",
    ]
    assert [str(expression) for expression in index.expressions] == [
        "lower(patients.last_name)",
        "lower(patients.first_name)",
        "patients.id",
    ]


def test_postgresql_ddl_contains_expected_types_constraints_and_index() -> None:
    table = PatientModel.__table__
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    index_ddl = str(
        CreateIndex(next(iter(table.indexes))).compile(dialect=postgresql.dialect())
    )

    assert "CREATE TABLE patients" in ddl
    assert "id INTEGER GENERATED BY DEFAULT AS IDENTITY" in ddl
    assert "PRIMARY KEY (id)" in ddl
    assert "first_name VARCHAR(255) NOT NULL" in ddl
    assert "last_name VARCHAR(255) NOT NULL" in ddl
    assert "dni VARCHAR(7) NOT NULL" in ddl
    assert "date_of_birth DATE NOT NULL" in ddl
    assert "phone VARCHAR(10) NOT NULL" in ddl
    assert "email VARCHAR(255) NOT NULL" in ddl
    assert "address VARCHAR(255) NOT NULL" in ddl
    assert "status VARCHAR(10) NOT NULL" in ddl
    assert "linked_account_id INTEGER," in ddl
    assert "linked_account_ref VARCHAR(64)," in ddl
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in ddl
    assert "deactivated_at TIMESTAMP WITH TIME ZONE" in ddl
    for name in (
        "uq_patients_dni",
        "uq_patients_linked_account_id",
        "uq_patients_linked_account_ref",
        "ck_patients_dni_format",
        "ck_patients_phone_format",
        "ck_patients_email_lowercase",
        "ck_patients_non_empty_text",
        "ck_patients_linked_account_pair",
        "ck_patients_linked_account_positive",
        "ck_patients_status_deactivated",
        "ck_patients_timestamp_order",
    ):
        assert f"CONSTRAINT {name}" in ddl
    assert (
        "CREATE INDEX ix_patients_name_order ON patients "
        "(lower(last_name), lower(first_name), id)"
    ) in index_ddl


def test_model_has_no_forbidden_tables_columns_or_foreign_keys() -> None:
    table = PatientModel.__table__

    assert set(Base.metadata.tables) == {"patients"}
    assert len(table.foreign_keys) == 0
    assert len(table.foreign_key_constraints) == 0
    for forbidden in (
        "deleted_at",
        "is_deleted",
        "password",
        "password_hash",
        "appointment_id",
        "created_by",
    ):
        assert forbidden not in table.c
