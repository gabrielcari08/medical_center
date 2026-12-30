"""Pruebas unitarias de los DTOs de aplicación."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.application.dtos.auth_dtos import LoginInput, LoginOutput
from app.application.dtos.user_dtos import (
    AssignRoleInput,
    RegisterUserInput,
    RegisterUserOutput,
    UserProfileOutput,
    UserSummaryOutput,
)
from app.domain.entities.user import Role
from pydantic import ValidationError


def test_register_input_normalizes_email() -> None:
    data = RegisterUserInput(email="  User@Example.COM  ", password="Password1")

    assert data.email == "user@example.com"


@pytest.mark.parametrize("email", ["not-an-email", "user@", "@example.com"])
def test_register_input_rejects_invalid_email(email: str) -> None:
    with pytest.raises(ValidationError):
        RegisterUserInput(email=email, password="Password1")


@pytest.mark.parametrize(
    "password",
    [
        "Abcdef1",
        "abcdefgh",
        "12345678",
        "!@#$%^&*",
    ],
)
def test_register_input_rejects_weak_passwords(password: str) -> None:
    with pytest.raises(ValidationError):
        RegisterUserInput(email="user@example.com", password=password)


@pytest.mark.parametrize("password", ["abcdefgh1", "Password1", "a1aaaaaa"])
def test_register_input_accepts_policy_compliant_passwords(password: str) -> None:
    data = RegisterUserInput(email="user@example.com", password=password)

    assert data.password == password


def test_register_input_rejects_role_field() -> None:
    with pytest.raises(ValidationError) as error_info:
        RegisterUserInput(
            email="user@example.com",
            password="Password1",
            role="admin",
        )

    assert any(error["type"] == "extra_forbidden" for error in error_info.value.errors())


def test_register_input_rejects_unknown_extra_field() -> None:
    with pytest.raises(ValidationError):
        RegisterUserInput(
            email="user@example.com",
            password="Password1",
            unexpected="value",
        )


def test_login_input_normalizes_email() -> None:
    data = LoginInput(email="  USER@Example.com ", password="x")

    assert data.email == "user@example.com"
    assert data.password == "x"


def test_login_input_accepts_password_without_complexity_policy() -> None:
    data = LoginInput(email="user@example.com", password="simple")

    assert data.password == "simple"


def test_login_input_rejects_empty_password() -> None:
    with pytest.raises(ValidationError):
        LoginInput(email="user@example.com", password="")


def test_login_input_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        LoginInput(email="user@example.com", password="x", token="abc")


@pytest.mark.parametrize("role", list(Role))
def test_assign_role_input_accepts_valid_roles(role: Role) -> None:
    data = AssignRoleInput(role=role)

    assert data.role is role


@pytest.mark.parametrize("role", ["admin", "receptionist", "patient", "doctor"])
def test_assign_role_input_accepts_valid_role_strings(role: str) -> None:
    data = AssignRoleInput(role=role)

    assert data.role is Role(role)


@pytest.mark.parametrize("role", ["superadmin", "", None])
def test_assign_role_input_rejects_invalid_roles(role: object) -> None:
    with pytest.raises(ValidationError):
        AssignRoleInput(role=role)


def test_assign_role_input_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        AssignRoleInput(role="doctor", user_id=1)


def test_profile_outputs_serialize_created_at_as_camel_case() -> None:
    created_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

    for output in (
        UserProfileOutput(
            id=10, email="user@example.com", role=Role.PATIENT, created_at=created_at
        ),
        RegisterUserOutput(
            id=10, email="user@example.com", role=Role.PATIENT, created_at=created_at
        ),
    ):
        dumped = output.model_dump(by_alias=True)

        assert dumped["createdAt"] == created_at
        assert "created_at" not in dumped
        assert set(dumped) == {"id", "email", "role", "createdAt"}


def test_user_summary_output_serializes_expected_fields() -> None:
    summary = UserSummaryOutput(id=3, email="doc@example.com", role=Role.DOCTOR)

    assert summary.model_dump() == {
        "id": 3,
        "email": "doc@example.com",
        "role": Role.DOCTOR,
    }


def test_login_output_defaults_and_camel_case_serialization() -> None:
    output = LoginOutput(access_token="token-value")

    assert output.token_type == "bearer"
    assert output.expires_in == 3600

    dumped = output.model_dump(by_alias=True)

    assert dumped == {
        "accessToken": "token-value",
        "tokenType": "bearer",
        "expiresIn": 3600,
    }
    assert set(dumped) == {"accessToken", "tokenType", "expiresIn"}


def test_login_output_accepts_camel_case_aliases() -> None:
    output = LoginOutput(accessToken="abc", tokenType="bearer", expiresIn=3600)

    assert output.access_token == "abc"
