"""Pruebas unitarias del caso de uso de inicio de sesión."""

from __future__ import annotations

import pytest
from app.application.dtos.auth_dtos import LoginInput, LoginOutput
from app.application.use_cases.user.login_user_use_case import LoginUserUseCase
from app.domain.entities.user import Role, User
from app.domain.exceptions.auth_exceptions import InvalidCredentialsException
from app.infrastructure.services.argon2_password_hasher import DUMMY_PASSWORD_HASH

from tests.auth.conftest import (
    FakePasswordHasher,
    FakeTokenService,
    InMemoryUserRepository,
)


def seed_user(
    repository: InMemoryUserRepository,
    hasher: FakePasswordHasher,
    *,
    email: str = "patient@example.com",
    password: str = "Password1",
    role: Role = Role.PATIENT,
) -> int:
    user = repository.seed(
        User(
            id=None,
            email=email,
            password_hash=hasher.hash(password),
            role=role,
            created_at=None,
        )
    )
    assert user.id is not None
    return user.id


def test_login_returns_token_for_valid_credentials(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    user_id = seed_user(user_repository, password_hasher)
    use_case = LoginUserUseCase(user_repository, password_hasher, token_service)

    output = use_case.execute(LoginInput(email="  PATIENT@Example.COM ", password="Password1"))

    assert isinstance(output, LoginOutput)
    assert user_repository.get_by_email_calls == ["patient@example.com"]
    assert token_service.issue_calls == [(user_id, Role.PATIENT)]
    assert output.access_token in token_service.issued_payloads
    assert output.token_type == "bearer"
    assert output.expires_in == 3600
    dumped = output.model_dump(by_alias=True)
    assert set(dumped) == {"accessToken", "tokenType", "expiresIn"}
    assert dumped["tokenType"] == "bearer"
    assert dumped["expiresIn"] == 3600
    assert "Password1" not in output.model_dump_json()


def test_login_unknown_email_verifies_dummy_hash_and_rejects(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    use_case = LoginUserUseCase(user_repository, password_hasher, token_service)

    with pytest.raises(InvalidCredentialsException) as error_info:
        use_case.execute(LoginInput(email="  Missing@Example.COM ", password="Password1"))

    assert str(error_info.value) == "Invalid email or password"
    assert user_repository.get_by_email_calls == ["missing@example.com"]
    assert password_hasher.verify_calls == [(DUMMY_PASSWORD_HASH, "Password1")]
    assert token_service.issue_calls == []


def test_login_wrong_password_rejects_without_token(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    seed_user(user_repository, password_hasher)
    use_case = LoginUserUseCase(user_repository, password_hasher, token_service)

    with pytest.raises(InvalidCredentialsException) as error_info:
        use_case.execute(LoginInput(email="patient@example.com", password="WrongPassword1"))

    assert str(error_info.value) == "Invalid email or password"
    assert password_hasher.verify_calls == [("fake-hash::Password1", "WrongPassword1")]
    assert token_service.issue_calls == []


def test_login_unknown_email_and_wrong_password_are_indistinguishable(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    user_id = seed_user(user_repository, password_hasher)
    use_case = LoginUserUseCase(user_repository, password_hasher, token_service)

    with pytest.raises(InvalidCredentialsException) as unknown_error:
        use_case.execute(LoginInput(email="missing@example.com", password="Password1"))
    with pytest.raises(InvalidCredentialsException) as wrong_error:
        use_case.execute(LoginInput(email="patient@example.com", password="Wrong1"))

    assert user_id == 1
    assert type(unknown_error.value) is type(wrong_error.value)
    assert str(unknown_error.value) == str(wrong_error.value)
    assert unknown_error.value.args == wrong_error.value.args


def test_login_repeated_failures_do_not_lock_account(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    seed_user(user_repository, password_hasher)
    use_case = LoginUserUseCase(user_repository, password_hasher, token_service)

    for _ in range(3):
        with pytest.raises(InvalidCredentialsException):
            use_case.execute(LoginInput(email="patient@example.com", password="WrongPassword1"))

    output = use_case.execute(LoginInput(email="patient@example.com", password="Password1"))

    assert output.access_token
    assert len(password_hasher.verify_calls) == 4
    assert len(token_service.issue_calls) == 1


def test_login_consecutive_logins_issue_independent_tokens(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    user_id = seed_user(user_repository, password_hasher)
    use_case = LoginUserUseCase(user_repository, password_hasher, token_service)
    data = LoginInput(email="patient@example.com", password="Password1")

    first = use_case.execute(data)
    second = use_case.execute(data)

    assert first.access_token != second.access_token
    assert token_service.issue_calls == [
        (user_id, Role.PATIENT),
        (user_id, Role.PATIENT),
    ]
    assert first.access_token in token_service.issued_payloads
    assert second.access_token in token_service.issued_payloads
