"""Pruebas de integración de las migraciones Alembic de auth."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from tests.auth.integration.conftest import MigrationCommand

pytestmark = pytest.mark.integration

EXPECTED_ROLES = ("admin", "receptionist", "patient", "doctor")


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
        WHERE table_schema = 'public' AND table_name = 'users'
        ORDER BY ordinal_position
        """
    )
    with engine.connect() as connection:
        rows = connection.execute(query).mappings().all()
    return {str(row["column_name"]): dict(row) for row in rows}


def test_upgrade_head_creates_users_table_with_expected_schema(
    run_migrations: None,
    engine: Engine,
) -> None:
    del run_migrations
    inspector = inspect(engine)

    assert inspector.has_table("users")
    assert set(_columns(engine)) == {
        "id",
        "email",
        "password_hash",
        "role",
        "created_at",
    }

    columns = _columns(engine)
    assert columns["id"]["data_type"] == "integer"
    assert columns["id"]["is_nullable"] == "NO"
    assert columns["id"]["is_identity"] == "YES"
    assert columns["id"]["identity_generation"] == "BY DEFAULT"

    assert columns["email"]["data_type"] == "character varying"
    assert columns["email"]["character_maximum_length"] == 254
    assert columns["email"]["is_nullable"] == "NO"

    assert columns["password_hash"]["data_type"] == "character varying"
    assert columns["password_hash"]["character_maximum_length"] == 255
    assert columns["password_hash"]["is_nullable"] == "NO"

    assert columns["role"]["data_type"] == "character varying"
    assert columns["role"]["character_maximum_length"] == 20
    assert columns["role"]["is_nullable"] == "NO"

    assert columns["created_at"]["data_type"] == "timestamp with time zone"
    assert columns["created_at"]["is_nullable"] == "NO"
    assert "now()" in str(columns["created_at"]["column_default"])

    primary_key = inspector.get_pk_constraint("users")
    assert primary_key["constrained_columns"] == ["id"]

    unique_constraints = inspector.get_unique_constraints("users")
    assert any(
        constraint["name"] == "uq_users_email" and constraint["column_names"] == ["email"]
        for constraint in unique_constraints
    )

    check_constraints = {
        constraint["name"]: str(constraint["sqltext"]).lower()
        for constraint in inspector.get_check_constraints("users")
    }
    assert "ck_users_email_normalized" in check_constraints
    email_check = check_constraints["ck_users_email_normalized"]
    assert "email" in email_check
    assert "lower" in email_check

    assert "ck_users_role" in check_constraints
    role_check = check_constraints["ck_users_role"]
    for role in EXPECTED_ROLES:
        assert f"'{role}'" in role_check

    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        user_count = connection.execute(text("SELECT count(*) FROM users")).scalar_one()
    assert version == "0001"
    assert user_count == 0


def test_downgrade_base_drops_users_table(
    run_migrations: None,
    migration_runner: MigrationCommand,
    engine: Engine,
) -> None:
    del run_migrations
    assert inspect(engine).has_table("users")

    migration_runner("downgrade", "base")

    assert not inspect(engine).has_table("users")
