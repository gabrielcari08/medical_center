"""Pruebas unitarias del hasher de contraseñas Argon2id."""

from __future__ import annotations

from app.domain.services.password_hasher import PasswordHasher
from app.infrastructure.services.argon2_password_hasher import (
    DUMMY_PASSWORD_HASH,
    Argon2PasswordHasher,
)

PASSWORD = "Password1"


def test_hasher_implements_password_hasher_contract() -> None:
    hasher = Argon2PasswordHasher()

    assert isinstance(hasher, PasswordHasher)


def test_hash_is_argon2id_and_verifies_correct_password() -> None:
    hasher = Argon2PasswordHasher()

    password_hash = hasher.hash(PASSWORD)

    assert password_hash.startswith("$argon2id$")
    assert PASSWORD not in password_hash
    assert hasher.verify(password_hash, PASSWORD) is True


def test_verify_returns_false_for_wrong_password() -> None:
    hasher = Argon2PasswordHasher()
    password_hash = hasher.hash(PASSWORD)

    assert hasher.verify(password_hash, "WrongPassword1") is False


def test_verify_returns_false_for_malformed_hash() -> None:
    hasher = Argon2PasswordHasher()

    assert hasher.verify("not-a-valid-hash", PASSWORD) is False
    assert hasher.verify("", PASSWORD) is False
    assert hasher.verify("$argon2id$v=19$broken", PASSWORD) is False


def test_same_password_produces_different_hashes() -> None:
    hasher = Argon2PasswordHasher()

    first_hash = hasher.hash(PASSWORD)
    second_hash = hasher.hash(PASSWORD)

    assert first_hash != second_hash
    assert hasher.verify(first_hash, PASSWORD) is True
    assert hasher.verify(second_hash, PASSWORD) is True


def test_dummy_hash_is_valid_argon2id_and_never_verifies_arbitrary_password() -> None:
    hasher = Argon2PasswordHasher()

    assert DUMMY_PASSWORD_HASH.startswith("$argon2id$")
    assert hasher.verify(DUMMY_PASSWORD_HASH, "anything") is False
    assert hasher.verify(DUMMY_PASSWORD_HASH, PASSWORD) is False
