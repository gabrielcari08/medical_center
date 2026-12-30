"""Pruebas unitarias del caso de uso de aprovisionamiento del administrador."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.application.dtos.user_dtos import UserProfileOutput
from app.application.use_cases.user.bootstrap_admin_use_case import (
    BootstrapAdminUseCase,
)
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import DuplicateEmailException

from tests.auth.conftest import FakePasswordHasher, InMemoryUserRepository

ADMIN_PASSWORD = "AdminPass1"


def test_bootstrap_admin_creates_admin_when_email_is_unused(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    use_case = BootstrapAdminUseCase(user_repository, password_hasher)

    output = use_case.execute("  Admin@Example.COM ", ADMIN_PASSWORD)

    assert isinstance(output, UserProfileOutput)
    assert output.id == 1
    assert output.email == "admin@example.com"
    assert output.role is Role.ADMIN
    assert output.created_at == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert user_repository.get_by_email_calls == ["admin@example.com"]
    assert password_hasher.hash_calls == [ADMIN_PASSWORD]
    assert len(user_repository.add_calls) == 1

    submitted = user_repository.add_calls[0]
    assert submitted.id is None
    assert submitted.created_at is None
    assert submitted.email == "admin@example.com"
    assert submitted.password_hash == f"fake-hash::{ADMIN_PASSWORD}"
    assert submitted.role is Role.ADMIN

    persisted = user_repository.get_by_email("admin@example.com")
    assert persisted is not None
    assert persisted.role is Role.ADMIN
    assert persisted.password_hash == f"fake-hash::{ADMIN_PASSWORD}"

    dumped = output.model_dump(by_alias=True)
    assert set(dumped) == {"id", "email", "role", "createdAt"}
    serialized = output.model_dump_json(by_alias=True)
    assert ADMIN_PASSWORD not in serialized
    assert "fake-hash" not in serialized
    assert "token" not in dumped


def test_bootstrap_admin_existing_admin_is_idempotent_success(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    existing_admin = user_repository.seed(
        User(
            id=7,
            email="admin@example.com",
            password_hash="fake-hash::OriginalPass1",
            role=Role.ADMIN,
            created_at=datetime(2026, 1, 2, 8, 30, tzinfo=UTC),
        )
    )
    use_case = BootstrapAdminUseCase(user_repository, password_hasher)

    output = use_case.execute("  ADMIN@Example.COM ", "AnotherPass1")

    assert output.id == existing_admin.id
    assert output.email == existing_admin.email
    assert output.role is Role.ADMIN
    assert output.created_at == existing_admin.created_at
    assert user_repository.get_by_email_calls == ["admin@example.com"]
    assert password_hasher.hash_calls == []
    assert user_repository.add_calls == []
    assert user_repository.save_calls == []
    persisted = user_repository.get_by_email("admin@example.com")
    assert persisted is not None
    assert persisted.password_hash == "fake-hash::OriginalPass1"
    assert "AnotherPass1" not in output.model_dump_json()


def test_bootstrap_admin_existing_non_admin_email_raises_conflict_without_changes(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    user_repository.seed(
        User(
            id=8,
            email="patient@example.com",
            password_hash="fake-hash::PatientPass1",
            role=Role.PATIENT,
            created_at=datetime(2026, 1, 2, 8, 30, tzinfo=UTC),
        )
    )
    use_case = BootstrapAdminUseCase(user_repository, password_hasher)

    with pytest.raises(DuplicateEmailException):
        use_case.execute("  Patient@Example.COM ", ADMIN_PASSWORD)

    assert user_repository.get_by_email_calls == ["patient@example.com"]
    assert password_hasher.hash_calls == []
    assert user_repository.add_calls == []
    assert user_repository.save_calls == []
    persisted = user_repository.get_by_email("patient@example.com")
    assert persisted is not None
    assert persisted.role is Role.PATIENT
    assert persisted.password_hash == "fake-hash::PatientPass1"
