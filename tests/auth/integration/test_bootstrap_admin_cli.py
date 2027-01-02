"""Pruebas de integración de la CLI de aprovisionamiento del administrador."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from app.domain.entities.user import Role, User
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from app.infrastructure.services.argon2_password_hasher import Argon2PasswordHasher
from sqlalchemy.orm import Session, sessionmaker

from tests.auth.integration.conftest import (
    SERVICES_AUTH_ROOT,
    TEST_INTERNAL_SERVICE_TOKEN,
    TEST_JWT_SECRET,
)
from tests.auth.integration.conftest import TestDatabase as IntegrationDatabase

pytestmark = pytest.mark.integration


def _run_bootstrap_cli(
    database: IntegrationDatabase,
    *,
    email: str,
    password: str,
) -> subprocess.CompletedProcess[str]:
    process_env = os.environ.copy()
    process_env.update(
        {
            "AUTH_DB_USER": database.user,
            "AUTH_DB_PASSWORD": database.password,
            "AUTH_DB_HOST": database.host,
            "AUTH_DB_PORT": str(database.port),
            "AUTH_JWT_SECRET": TEST_JWT_SECRET,
            "INTERNAL_SERVICE_TOKEN": TEST_INTERNAL_SERVICE_TOKEN,
            "AUTH_BOOTSTRAP_ADMIN_EMAIL": email,
            "AUTH_BOOTSTRAP_ADMIN_PASSWORD": password,
        }
    )
    return subprocess.run(
        [sys.executable, "-m", "app.entrypoints.cli.bootstrap_admin"],
        cwd=SERVICES_AUTH_ROOT,
        env=process_env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_bootstrap_cli_creates_admin_idempotently_and_rejects_non_admin(
    run_migrations: None,
    integration_postgres: IntegrationDatabase,
    session_factory: sessionmaker[Session],
) -> None:
    del run_migrations
    hasher = Argon2PasswordHasher()
    admin_email = "bootstrap-admin@example.com"
    admin_password = "BootstrapAdminCanary1"

    first_run = _run_bootstrap_cli(
        integration_postgres,
        email=admin_email,
        password=admin_password,
    )

    assert first_run.returncode == 0, first_run.stderr
    first_output = first_run.stdout + first_run.stderr
    assert admin_password not in first_output

    with session_factory() as session:
        repository = PostgresUserRepository(session)
        stored_admin = repository.get_by_email(admin_email)
        assert stored_admin is not None
        assert stored_admin.id is not None
        assert stored_admin.role is Role.ADMIN
        assert stored_admin.password_hash.startswith("$argon2id$")
        assert hasher.verify(stored_admin.password_hash, admin_password)
        assert len(repository.list_all()) == 1
        admin_id = stored_admin.id
        admin_password_hash = stored_admin.password_hash

    assert admin_password_hash not in first_output

    second_run = _run_bootstrap_cli(
        integration_postgres,
        email=admin_email,
        password=admin_password,
    )

    assert second_run.returncode == 0, second_run.stderr
    second_output = second_run.stdout + second_run.stderr
    assert admin_password not in second_output
    assert admin_password_hash not in second_output

    with session_factory() as session:
        repository = PostgresUserRepository(session)
        users = repository.list_all()
        assert len(users) == 1
        assert users[0].id == admin_id
        assert users[0].email == admin_email
        assert users[0].role is Role.ADMIN
        assert users[0].password_hash == admin_password_hash

    occupied_email = "occupied@example.com"
    occupied_password = "OccupiedPatientPassword1"
    occupied_hash = hasher.hash(occupied_password)
    with session_factory() as session:
        repository = PostgresUserRepository(session)
        repository.add(
            User(
                id=None,
                email=occupied_email,
                password_hash=occupied_hash,
                role=Role.PATIENT,
                created_at=None,
            )
        )
        session.commit()

    conflict_password = "BootstrapConflictCanary2"
    conflict_run = _run_bootstrap_cli(
        integration_postgres,
        email=occupied_email,
        password=conflict_password,
    )

    assert conflict_run.returncode == 3
    conflict_output = conflict_run.stdout + conflict_run.stderr
    for secret in (
        conflict_password,
        occupied_password,
        occupied_hash,
        admin_password,
        admin_password_hash,
    ):
        assert secret not in conflict_output

    with session_factory() as session:
        repository = PostgresUserRepository(session)
        users = repository.list_all()
        assert len(users) == 2
        occupied_user = repository.get_by_email(occupied_email)
        stored_admin = repository.get_by_email(admin_email)
        assert occupied_user is not None
        assert occupied_user.role is Role.PATIENT
        assert occupied_user.password_hash == occupied_hash
        assert stored_admin is not None
        assert stored_admin.role is Role.ADMIN
        assert stored_admin.password_hash == admin_password_hash
