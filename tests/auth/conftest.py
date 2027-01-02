"""Fakes y fixtures compartidos para las pruebas del servicio de autenticación."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from app.domain.entities.user import Role, User
from app.domain.exceptions.auth_exceptions import InvalidTokenException
from app.domain.exceptions.user_exceptions import (
    DuplicateEmailException,
    UserNotFoundException,
)
from app.domain.repositories.user_repository import UserRepository
from app.domain.services.password_hasher import PasswordHasher
from app.domain.services.token_service import TokenPayload, TokenService

TEST_INTERNAL_SERVICE_TOKEN = "test-internal-service-token-with-at-least-32-characters"


class InMemoryUserRepository(UserRepository):
    """Repositorio en memoria con grabación de llamadas y escenarios configurables."""

    def __init__(self) -> None:
        self._users: dict[int, User] = {}
        self._next_id = 1
        self._now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
        self.duplicate_on_add = False
        self.role_count_overrides: dict[Role, int] = {}
        self.get_by_id_calls: list[int] = []
        self.get_by_ids_calls: list[list[int]] = []
        self.get_by_email_calls: list[str] = []
        self.list_all_calls = 0
        self.add_calls: list[User] = []
        self.save_calls: list[User] = []
        self.count_calls: list[Role] = []
        self.call_order: list[str] = []

    def seed(self, user: User) -> User:
        """Inserta un usuario persistido y completa id/created_at si faltan."""
        user_id = user.id if user.id is not None else self._next_id
        created_at = user.created_at if user.created_at is not None else self._now
        persisted = User(
            id=user_id,
            email=user.email,
            password_hash=user.password_hash,
            role=user.role,
            created_at=created_at,
        )
        self._users[user_id] = replace(persisted)
        self._next_id = max(self._next_id, user_id + 1)
        return replace(persisted)

    def get_by_id(self, user_id: int) -> User | None:
        self.get_by_id_calls.append(user_id)
        self.call_order.append(f"get_by_id:{user_id}")
        user = self._users.get(user_id)
        return replace(user) if user is not None else None

    def get_by_ids(self, user_ids: Sequence[int]) -> list[User]:
        requested = list(user_ids)
        self.get_by_ids_calls.append(requested)
        self.call_order.append(f"get_by_ids:{requested}")
        return [
            replace(self._users[user_id])
            for user_id in dict.fromkeys(requested)
            if user_id in self._users
        ]

    def get_by_email(self, email: str) -> User | None:
        self.get_by_email_calls.append(email)
        self.call_order.append(f"get_by_email:{email}")
        for user in self._users.values():
            if user.email == email:
                return replace(user)
        return None

    def list_all(self) -> list[User]:
        self.list_all_calls += 1
        self.call_order.append("list_all")
        return [replace(user) for _, user in sorted(self._users.items())]

    def add(self, user: User) -> User:
        self.add_calls.append(replace(user))
        self.call_order.append(f"add:{user.email}")
        if self.duplicate_on_add or any(
            existing.email == user.email for existing in self._users.values()
        ):
            raise DuplicateEmailException
        if user.id is not None or user.created_at is not None:
            raise ValueError("a new user must not have id or created_at")

        persisted = User(
            id=self._next_id,
            email=user.email,
            password_hash=user.password_hash,
            role=user.role,
            created_at=self._now,
        )
        self._users[persisted.id] = replace(persisted)
        self._next_id += 1
        return replace(persisted)

    def save(self, user: User) -> User:
        self.save_calls.append(replace(user))
        self.call_order.append(f"save:{user.id}")
        if user.id is None or user.id not in self._users:
            raise UserNotFoundException
        persisted = User(
            id=user.id,
            email=user.email,
            password_hash=user.password_hash,
            role=user.role,
            created_at=user.created_at,
        )
        self._users[user.id] = replace(persisted)
        return replace(persisted)

    def count_users_with_role_for_update(self, role: Role) -> int:
        self.count_calls.append(role)
        self.call_order.append(f"count_users_with_role_for_update:{role.value}")
        if role in self.role_count_overrides:
            return self.role_count_overrides[role]
        return sum(1 for user in self._users.values() if user.role is role)


class FakePasswordHasher(PasswordHasher):
    """Hasher determinista para pruebas de aplicación."""

    def __init__(self) -> None:
        self.hash_calls: list[str] = []
        self.verify_calls: list[tuple[str, str]] = []

    @staticmethod
    def _generate(password: str) -> str:
        return f"fake-hash::{password}"

    def hash(self, password: str) -> str:
        self.hash_calls.append(password)
        return self._generate(password)

    def verify(self, password_hash: str, password: str) -> bool:
        self.verify_calls.append((password_hash, password))
        return password_hash == self._generate(password)


class FakeTokenService(TokenService):
    """Servicio de tokens determinista que registra emisiones y validaciones."""

    def __init__(self) -> None:
        self.issue_calls: list[tuple[int, Role]] = []
        self.verify_calls: list[str] = []
        self.issued_payloads: dict[str, TokenPayload] = {}

    def issue(self, user_id: int, role: Role) -> str:
        sequence = len(self.issue_calls) + 1
        token = f"fake-token-{sequence}-{user_id}-{role.value}"
        self.issue_calls.append((user_id, role))
        self.issued_payloads[token] = TokenPayload(
            user_id=user_id,
            role=role,
            expires_at=datetime(2026, 1, 1, 13, 0, tzinfo=UTC) + timedelta(minutes=sequence),
        )
        return token

    def verify(self, token: str) -> TokenPayload:
        self.verify_calls.append(token)
        payload = self.issued_payloads.get(token)
        if payload is None:
            raise InvalidTokenException
        return payload


@pytest.fixture
def user_repository() -> InMemoryUserRepository:
    """Repositorio de usuarios en memoria vacío."""
    return InMemoryUserRepository()


@pytest.fixture
def password_hasher() -> FakePasswordHasher:
    """Hasher de contraseñas determinista."""
    return FakePasswordHasher()


@pytest.fixture
def token_service() -> FakeTokenService:
    """Servicio de tokens determinista."""
    return FakeTokenService()
