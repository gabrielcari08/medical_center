"""Pruebas de integración de las migraciones Alembic de usuarios."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from tests.users.integration.conftest import MigrationCommand

pytestmark = pytest.mark.integration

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

EXPECTED_CHECKS = {
    "ck_patients_dni_format",
    "ck_patients_phone_format",
    "ck_patients_email_lowercase",
    "ck_patients_non_empty_text",
    "ck_patients_linked_account_pair",
    "ck_patients_linked_account_positive",
    "ck_patients_status_deactivated",
    "ck_patients_timestamp_order",
}


def _columns(engine: Engine) -> dict[str, dict[str, object]]:
    query = text(
        """
        SELECT
            column_name,
            data_type,
            is_nullable,
            column_default,
            character_maximum_length,
            is_identity,
            identity_generation
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'patients'
        ORDER BY ordinal_position
        """
    )
    with engine.connect() as connection:
        rows = connection.execute(query).mappings().all()
    return {str(row["column_name"]): dict(row) for row in rows}


def test_upgrade_head_creates_patients_table_with_expected_schema(
    run_migrations: None,
    engine: Engine,
) -> None:
    del run_migrations
    inspector = inspect(engine)

    assert inspector.has_table("patients")
    columns = _columns(engine)
    assert set(columns) == EXPECTED_COLUMNS

    assert columns["id"]["data_type"] == "integer"
    assert columns["id"]["is_nullable"] == "NO"
    assert columns["id"]["is_identity"] == "YES"
    assert columns["id"]["identity_generation"] == "BY DEFAULT"

    expected_strings = {
        "first_name": 255,
        "last_name": 255,
        "dni": 7,
        "phone": 10,
        "email": 255,
        "address": 255,
        "status": 10,
    }
    for name, length in expected_strings.items():
        assert columns[name]["data_type"] == "character varying"
        assert columns[name]["character_maximum_length"] == length
        assert columns[name]["is_nullable"] == "NO"

    assert columns["date_of_birth"]["data_type"] == "date"
    assert columns["date_of_birth"]["is_nullable"] == "NO"

    assert columns["linked_account_id"]["data_type"] == "integer"
    assert columns["linked_account_id"]["is_nullable"] == "YES"
    assert columns["linked_account_id"]["column_default"] is None

    assert columns["linked_account_ref"]["data_type"] == "character varying"
    assert columns["linked_account_ref"]["character_maximum_length"] == 64
    assert columns["linked_account_ref"]["is_nullable"] == "YES"
    assert columns["linked_account_ref"]["column_default"] is None

    for name in ("created_at", "updated_at"):
        assert columns[name]["data_type"] == "timestamp with time zone"
        assert columns[name]["is_nullable"] == "NO"
        assert "now()" in str(columns[name]["column_default"])

    assert columns["deactivated_at"]["data_type"] == "timestamp with time zone"
    assert columns["deactivated_at"]["is_nullable"] == "YES"
    assert columns["deactivated_at"]["column_default"] is None

    primary_key = inspector.get_pk_constraint("patients")
    assert primary_key["constrained_columns"] == ["id"]

    unique_constraints = {
        constraint["name"]: constraint["column_names"]
        for constraint in inspector.get_unique_constraints("patients")
    }
    assert unique_constraints == {
        "uq_patients_dni": ["dni"],
        "uq_patients_linked_account_id": ["linked_account_id"],
        "uq_patients_linked_account_ref": ["linked_account_ref"],
    }

    check_constraints = {
        constraint["name"]: str(constraint["sqltext"]).lower()
        for constraint in inspector.get_check_constraints("patients")
    }
    assert set(check_constraints) == EXPECTED_CHECKS
    assert "dni" in check_constraints["ck_patients_dni_format"]
    assert "0-9" in check_constraints["ck_patients_dni_format"]
    assert "phone" in check_constraints["ck_patients_phone_format"]
    assert "0-9" in check_constraints["ck_patients_phone_format"]
    assert "email" in check_constraints["ck_patients_email_lowercase"]
    assert "lower" in check_constraints["ck_patients_email_lowercase"]

    non_empty = check_constraints["ck_patients_non_empty_text"]
    assert "btrim" in non_empty
    for column_name in ("first_name", "last_name", "address"):
        assert column_name in non_empty

    pair = check_constraints["ck_patients_linked_account_pair"]
    assert "linked_account_id" in pair
    assert "linked_account_ref" in pair
    assert "is null" in pair

    positive = check_constraints["ck_patients_linked_account_positive"]
    assert "linked_account_id" in positive
    assert "> 0" in positive

    deactivated = check_constraints["ck_patients_status_deactivated"]
    assert "'active'" in deactivated
    assert "'inactive'" in deactivated
    assert "deactivated_at is null" in deactivated
    assert "deactivated_at is not null" in deactivated

    timestamp_order = check_constraints["ck_patients_timestamp_order"]
    assert "updated_at >= created_at" in timestamp_order
    assert "deactivated_at >= created_at" in timestamp_order

    with engine.connect() as connection:
        indexes = connection.execute(
            text(
                """
                SELECT indexname, indexdef
                FROM pg_indexes
                WHERE schemaname = 'public' AND tablename = 'patients'
                """
            )
        ).mappings().all()
        version = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        patient_count = connection.execute(
            text("SELECT count(*) FROM patients")
        ).scalar_one()

    indexes_by_name = {str(row["indexname"]): str(row["indexdef"]) for row in indexes}
    assert "ix_patients_name_order" in indexes_by_name
    index_definition = indexes_by_name["ix_patients_name_order"].lower()
    assert "lower" in index_definition
    assert "last_name" in index_definition
    assert "first_name" in index_definition
    assert index_definition.rstrip(")").endswith(", id") or ", id)" in index_definition

    assert version == "0001"
    assert patient_count == 0
    assert set(inspector.get_table_names()) == {"alembic_version", "patients"}
    assert inspector.get_foreign_keys("patients") == []


def test_downgrade_base_drops_patients_table_and_index_cleanly(
    run_migrations: None,
    migration_runner: MigrationCommand,
    engine: Engine,
) -> None:
    del run_migrations
    assert inspect(engine).has_table("patients")

    migration_runner("downgrade", "base")

    assert not inspect(engine).has_table("patients")
    with engine.connect() as connection:
        indexes = connection.execute(
            text(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public' AND tablename = 'patients'
                """
            )
        ).scalars().all()
        remaining_tables = connection.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                """
            )
        ).scalars().all()
    assert list(indexes) == []
    assert "patients" not in set(remaining_tables)


def test_upgrade_downgrade_upgrade_is_repeatable(
    fresh_database: None,
    migration_runner: MigrationCommand,
    engine: Engine,
) -> None:
    del fresh_database
    migration_runner("upgrade", "head")
    assert inspect(engine).has_table("patients")

    migration_runner("downgrade", "base")
    assert not inspect(engine).has_table("patients")

    migration_runner("upgrade", "head")
    assert inspect(engine).has_table("patients")
