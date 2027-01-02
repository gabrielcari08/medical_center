"""Prueba de integración de concurrencia al degradar administradores."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

import pytest
from app.application.use_cases.user import AssignRoleUseCase
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import LastAdminProtectionException
from app.domain.repositories.user_repository import UserRepository
from app.entrypoints.api.v1.error_handlers import DOMAIN_ERROR_MAPPINGS
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

pytestmark = pytest.mark.integration

WAIT_TIMEOUT_SECONDS = 5.0


class PausingRepository(UserRepository):
    """Repositorio que pausa la transacción después de bloquear las filas admin."""

    def __init__(
        self,
        delegate: UserRepository,
        locked_event: threading.Event,
        release_event: threading.Event,
    ) -> None:
        self._delegate = delegate
        self._locked_event = locked_event
        self._release_event = release_event

    def get_by_id(self, user_id: int) -> User | None:
        return self._delegate.get_by_id(user_id)

    def get_by_ids(self, user_ids: Sequence[int]) -> list[User]:
        return self._delegate.get_by_ids(user_ids)

    def get_by_email(self, email: str) -> User | None:
        return self._delegate.get_by_email(email)

    def list_all(self) -> list[User]:
        return self._delegate.list_all()

    def add(self, user: User) -> User:
        return self._delegate.add(user)

    def save(self, user: User) -> User:
        return self._delegate.save(user)

    def count_users_with_role_for_update(self, role: Role) -> int:
        count = self._delegate.count_users_with_role_for_update(role)
        self._locked_event.set()
        if not self._release_event.wait(timeout=WAIT_TIMEOUT_SECONDS):
            raise TimeoutError("Timed out waiting to release the admin row lock")
        return count


def _seed_admin(
    session_factory: sessionmaker[Session],
    *,
    email: str,
    password_hash: str,
) -> User:
    with session_factory() as session:
        repository = PostgresUserRepository(session)
        user = repository.add(
            User(
                id=None,
                email=email,
                password_hash=password_hash,
                role=Role.ADMIN,
                created_at=None,
            )
        )
        session.commit()
        return user


def _wait_for_lock_waiter(engine: Engine) -> None:
    deadline = time.monotonic() + WAIT_TIMEOUT_SECONDS
    waiter_query = text(
        """
        SELECT count(*)
        FROM pg_stat_activity
        WHERE datname = current_database()
          AND wait_event_type = 'Lock'
          AND state = 'active'
          AND pid <> pg_backend_pid()
        """
    )
    while time.monotonic() < deadline:
        with engine.connect() as connection:
            waiting_sessions = connection.execute(waiter_query).scalar_one()
        if waiting_sessions:
            return
        time.sleep(0.01)
    raise AssertionError("The concurrent role change did not block on the admin row lock")


def test_concurrent_admins_cannot_demote_each_other_simultaneously(
    run_migrations: None,
    session_factory: sessionmaker[Session],
    engine: Engine,
) -> None:
    del run_migrations
    first_admin = _seed_admin(
        session_factory,
        email="first-admin@example.com",
        password_hash="seeded-password-hash-first",
    )
    second_admin = _seed_admin(
        session_factory,
        email="second-admin@example.com",
        password_hash="seeded-password-hash-second",
    )
    if first_admin.id is None or second_admin.id is None:
        raise AssertionError("Seeded administrators must have persisted ids")

    first_locked = threading.Event()
    release_first = threading.Event()

    def demote_other(
        acting_admin_id: int,
        target_admin_id: int,
        *,
        pause_after_lock: bool,
    ) -> tuple[str, str]:
        with session_factory() as session:
            session.begin()
            try:
                base_repository = PostgresUserRepository(session)
                repository: UserRepository = (
                    PausingRepository(base_repository, first_locked, release_first)
                    if pause_after_lock
                    else base_repository
                )
                result = AssignRoleUseCase(repository).execute(
                    target_admin_id,
                    Role.PATIENT,
                    acting_admin_id,
                )
                session.commit()
                return ("success", result.role.value)
            except LastAdminProtectionException:
                session.rollback()
                _, code, _ = DOMAIN_ERROR_MAPPINGS[LastAdminProtectionException]
                return ("last_admin_protected", code)
            except BaseException:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(
            demote_other,
            first_admin.id,
            second_admin.id,
            pause_after_lock=True,
        )
        try:
            assert first_locked.wait(timeout=WAIT_TIMEOUT_SECONDS)
            second_future = executor.submit(
                demote_other,
                second_admin.id,
                first_admin.id,
                pause_after_lock=False,
            )
            _wait_for_lock_waiter(engine)
        finally:
            release_first.set()
        outcomes = [
            first_future.result(timeout=WAIT_TIMEOUT_SECONDS + 5),
            second_future.result(timeout=WAIT_TIMEOUT_SECONDS + 5),
        ]

    assert sorted(status for status, _ in outcomes) == [
        "last_admin_protected",
        "success",
    ]
    failure_code = next(code for status, code in outcomes if status == "last_admin_protected")
    assert failure_code == "LAST_ADMIN_PROTECTED"

    with session_factory() as session:
        users = PostgresUserRepository(session).list_all()
    remaining_admins = [user for user in users if user.role is Role.ADMIN]
    assert len(remaining_admins) == 1
    assert len(users) == 2
