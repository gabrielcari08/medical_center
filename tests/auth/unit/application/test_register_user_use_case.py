"""Pruebas unitarias del caso de uso de registro de usuarios."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.application.dtos.user_dtos import RegisterUserInput, UserProfileOutput
from app.application.use_cases.user.register_user_use_case import RegisterUserUseCase
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import DuplicateEmailException

from tests.auth.conftest import FakePasswordHasher, InMemoryUserRepository


def test_register_user_persists_patient_with_hashed_password(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    use_case = RegisterUserUseCase(user_repository, password_hasher)
    data = RegisterUserInput(
        email="  New.Patient@Example.COM ",
        password="Password1",
    )

    output = use_case.execute(data)

    assert isinstance(output, UserProfileOutput)
    assert output.id == 1
    assert output.email == "new.patient@example.com"
    assert output.role is Role.PATIENT
    assert output.created_at == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert password_hasher.hash_calls == ["Password1"]
    assert user_repository.get_by_email_calls == ["new.patient@example.com"]

    submitted = user_repository.add_calls[0]
    assert submitted.id is None
    assert submitted.created_at is None
    assert submitted.email == "new.patient@example.com"
    assert submitted.password_hash == "fake-hash::Password1"
    assert submitted.role is Role.PATIENT

    persisted = user_repository.get_by_email("new.patient@example.com")
    assert persisted is not None
    assert persisted.password_hash == "fake-hash::Password1"


def test_register_user_rejects_normalized_duplicate_before_hashing(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    user_repository.seed(
        User(
            id=None,
            email="patient@example.com",
            password_hash="existing-hash",
            role=Role.PATIENT,
            created_at=None,
        )
    )
    use_case = RegisterUserUseCase(user_repository, password_hasher)

    with pytest.raises(DuplicateEmailException):
        use_case.execute(RegisterUserInput(email="  PATIENT@Example.COM ", password="Password1"))

    assert user_repository.get_by_email_calls == ["patient@example.com"]
    assert password_hasher.hash_calls == []
    assert user_repository.add_calls == []


def test_register_user_translates_repository_duplicate_race(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    user_repository.duplicate_on_add = True
    use_case = RegisterUserUseCase(user_repository, password_hasher)

    with pytest.raises(DuplicateEmailException):
        use_case.execute(RegisterUserInput(email="patient@example.com", password="Password1"))

    assert password_hasher.hash_calls == ["Password1"]
    assert len(user_repository.add_calls) == 1
    assert user_repository.get_by_email("patient@example.com") is None


def test_register_user_output_contains_no_token_or_credentials(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
) -> None:
    use_case = RegisterUserUseCase(user_repository, password_hasher)

    output = use_case.execute(RegisterUserInput(email="patient@example.com", password="Password1"))
    dumped = output.model_dump(by_alias=True)

    assert set(dumped) == {"id", "email", "role", "createdAt"}
    assert "token" not in dumped
    assert "accessToken" not in dumped
    assert "password" not in dumped
    assert "passwordHash" not in dumped
    serialized = output.model_dump_json(by_alias=True)
    assert "Password1" not in serialized
    assert "fake-hash" not in serialized
