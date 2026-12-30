"""Pruebas unitarias de la entidad User."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from app.domain.entities.user import Role, User


def make_user(
    *,
    user_id: int | None = 1,
    email: str = "user@example.com",
    password_hash: str = "argon2id$hash",
    role: Role = Role.PATIENT,
    created_at: datetime | None = None,
) -> User:
    if created_at is None and user_id is not None:
        created_at = datetime(2026, 1, 1, tzinfo=UTC)
    return User(
        id=user_id,
        email=email,
        password_hash=password_hash,
        role=role,
        created_at=created_at,
    )


def test_valid_persisted_user_is_accepted() -> None:
    user = make_user()

    assert user.id == 1
    assert user.email == "user@example.com"
    assert user.role is Role.PATIENT
    assert user.created_at is not None


def test_valid_unsaved_user_is_accepted() -> None:
    user = make_user(user_id=None, created_at=None)

    assert user.id is None
    assert user.created_at is None


@pytest.mark.parametrize(
    "email",
    [
        "",
        "user",
        "user@",
        "@example.com",
        "user example@example.com",
        "user@example",
        "user@example..com",
    ],
)
def test_invalid_email_is_rejected(email: str) -> None:
    with pytest.raises(ValueError, match="email"):
        make_user(email=email)


def test_non_normalized_email_is_rejected() -> None:
    with pytest.raises(ValueError, match="lower case"):
        make_user(email="User@Example.com")


@pytest.mark.parametrize("password_hash", ["", "   "])
def test_empty_password_hash_is_rejected(password_hash: str) -> None:
    with pytest.raises(ValueError, match="password_hash"):
        make_user(password_hash=password_hash)


def test_non_role_value_is_rejected() -> None:
    with pytest.raises(ValueError, match="role"):
        User(
            id=1,
            email="user@example.com",
            password_hash="argon2id$hash",
            role="patient",  # type: ignore[arg-type]
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


@pytest.mark.parametrize("user_id", [0, -1, True])
def test_non_positive_or_boolean_id_is_rejected(user_id: int) -> None:
    with pytest.raises(ValueError, match="id"):
        make_user(user_id=user_id)


def test_naive_created_at_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        make_user(created_at=datetime(2026, 1, 1))


def test_offset_aware_created_at_is_accepted() -> None:
    user = make_user(created_at=datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=-5))))

    assert user.created_at is not None


def test_id_without_created_at_is_rejected() -> None:
    with pytest.raises(ValueError, match="both set or both unset"):
        User(
            id=1,
            email="user@example.com",
            password_hash="argon2id$hash",
            role=Role.PATIENT,
            created_at=None,
        )


def test_created_at_without_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="both set or both unset"):
        User(
            id=None,
            email="user@example.com",
            password_hash="argon2id$hash",
            role=Role.PATIENT,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )


@pytest.mark.parametrize("new_role", list(Role))
def test_change_role_accepts_each_valid_role(new_role: Role) -> None:
    user = make_user()

    user.change_role(new_role)

    assert user.role is new_role


@pytest.mark.parametrize("new_role", ["admin", "invalid", None])
def test_change_role_rejects_invalid_role_and_preserves_current_role(new_role: object) -> None:
    user = make_user(role=Role.PATIENT)

    with pytest.raises(ValueError, match="role"):
        user.change_role(new_role)  # type: ignore[arg-type]

    assert user.role is Role.PATIENT
