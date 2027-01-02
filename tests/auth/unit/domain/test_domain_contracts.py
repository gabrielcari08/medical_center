"""Pruebas de contrato de las abstracciones y excepciones del dominio."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime

import pytest
from app.domain.entities.user import Role
from app.domain.exceptions.auth_exceptions import (
    ForbiddenException,
    InvalidCredentialsException,
    InvalidTokenException,
    TokenExpiredException,
)
from app.domain.exceptions.user_exceptions import (
    DuplicateEmailException,
    LastAdminProtectionException,
    SelfRoleChangeException,
    UserNotFoundException,
)
from app.domain.repositories.user_repository import UserRepository
from app.domain.services.password_hasher import PasswordHasher
from app.domain.services.token_service import TokenPayload, TokenService

DOMAIN_EXCEPTIONS = [
    InvalidCredentialsException,
    InvalidTokenException,
    TokenExpiredException,
    ForbiddenException,
    DuplicateEmailException,
    UserNotFoundException,
    SelfRoleChangeException,
    LastAdminProtectionException,
]


@pytest.mark.parametrize(
    "abstract_class",
    [UserRepository, PasswordHasher, TokenService],
)
def test_domain_abstractions_cannot_be_instantiated(abstract_class: type[object]) -> None:
    with pytest.raises(TypeError):
        abstract_class()


def test_repository_contract_defines_expected_abstract_methods() -> None:
    assert UserRepository.__abstractmethods__ == {
        "get_by_id",
        "get_by_ids",
        "get_by_email",
        "list_all",
        "add",
        "save",
        "count_users_with_role_for_update",
    }


def test_password_hasher_contract_defines_expected_abstract_methods() -> None:
    assert PasswordHasher.__abstractmethods__ == {"hash", "verify"}


def test_token_service_contract_defines_expected_abstract_methods() -> None:
    assert TokenService.__abstractmethods__ == {"issue", "verify"}


@pytest.mark.parametrize("exception_class", DOMAIN_EXCEPTIONS)
def test_domain_exceptions_inherit_from_exception(exception_class: type[Exception]) -> None:
    assert issubclass(exception_class, Exception)
    assert exception_class is not Exception


def test_domain_exceptions_are_distinct_classes() -> None:
    assert len(set(DOMAIN_EXCEPTIONS)) == len(DOMAIN_EXCEPTIONS)
    for exception_class in DOMAIN_EXCEPTIONS:
        for other_class in DOMAIN_EXCEPTIONS:
            if exception_class is not other_class:
                assert not issubclass(exception_class, other_class)


def test_token_payload_is_frozen_and_preserves_values() -> None:
    expires_at = datetime(2026, 1, 1, tzinfo=UTC)
    payload = TokenPayload(user_id=7, role=Role.DOCTOR, expires_at=expires_at)

    assert payload.user_id == 7
    assert payload.role is Role.DOCTOR
    assert payload.expires_at == expires_at

    with pytest.raises(FrozenInstanceError):
        payload.role = Role.ADMIN  # type: ignore[misc]
