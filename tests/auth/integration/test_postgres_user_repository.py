"""Pruebas de integración de los métodos de lectura de PostgresUserRepository."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import (
    DuplicateEmailException,
    UserNotFoundException,
)
from app.infrastructure.db.models.user_model import UserModel
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

pytestmark = pytest.mark.integration


@pytest.fixture
def db_session(
    session_factory: sessionmaker[Session],
    run_migrations: None,
) -> Iterator[Session]:
    del run_migrations
    with session_factory() as session:
        yield session


def _seed_user(
    session: Session,
    *,
    email: str,
    password_hash: str = "seeded-password-hash",
    role: Role = Role.PATIENT,
) -> UserModel:
    model = UserModel(
        email=email,
        password_hash=password_hash,
        role=role.value,
    )
    session.add(model)
    session.commit()
    session.refresh(model)
    return model


def test_get_by_id_returns_mapped_user(db_session: Session) -> None:
    seeded = _seed_user(
        db_session,
        email="ana@example.com",
        password_hash="argon2-hash-value",
        role=Role.ADMIN,
    )
    repository = PostgresUserRepository(db_session)

    user = repository.get_by_id(seeded.id)

    assert user == User(
        id=seeded.id,
        email="ana@example.com",
        password_hash="argon2-hash-value",
        role=Role.ADMIN,
        created_at=seeded.created_at,
    )
    assert user is not None
    assert user.created_at is not None
    assert user.created_at.tzinfo is not None


def test_get_by_id_returns_none_for_missing_user(db_session: Session) -> None:
    repository = PostgresUserRepository(db_session)

    assert repository.get_by_id(999_999) is None


def test_get_by_email_returns_mapped_user_for_normalized_email(
    db_session: Session,
) -> None:
    seeded = _seed_user(
        db_session,
        email="luis@example.com",
        password_hash="doctor-hash",
        role=Role.DOCTOR,
    )
    repository = PostgresUserRepository(db_session)

    user = repository.get_by_email("luis@example.com")

    assert user == User(
        id=seeded.id,
        email="luis@example.com",
        password_hash="doctor-hash",
        role=Role.DOCTOR,
        created_at=seeded.created_at,
    )
    assert repository.get_by_email("LUIS@EXAMPLE.COM") is None


def test_get_by_email_returns_none_for_missing_email(db_session: Session) -> None:
    repository = PostgresUserRepository(db_session)

    assert repository.get_by_email("missing@example.com") is None


def test_list_all_returns_complete_users_ordered_by_id(db_session: Session) -> None:
    seeded = [
        _seed_user(db_session, email="zoe@example.com", role=Role.PATIENT),
        _seed_user(db_session, email="ana@example.com", role=Role.ADMIN),
        _seed_user(db_session, email="miguel@example.com", role=Role.RECEPTIONIST),
    ]
    repository = PostgresUserRepository(db_session)

    users = repository.list_all()

    assert [user.id for user in users] == sorted(model.id for model in seeded)
    assert [user.email for user in users] == [
        "zoe@example.com",
        "ana@example.com",
        "miguel@example.com",
    ]
    assert [user.role for user in users] == [
        Role.PATIENT,
        Role.ADMIN,
        Role.RECEPTIONIST,
    ]
    assert all(user.password_hash == "seeded-password-hash" for user in users)
    assert all(user.created_at is not None for user in users)
    assert all(user.created_at.tzinfo is not None for user in users)


def test_add_persists_user_with_generated_id_and_utc_created_at(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    repository = PostgresUserRepository(db_session)
    before = datetime.now(UTC)

    persisted = repository.add(
        User(
            id=None,
            email="new@example.com",
            password_hash="new-password-hash",
            role=Role.PATIENT,
            created_at=None,
        )
    )
    after = datetime.now(UTC)

    assert persisted.id is not None
    assert persisted.id > 0
    assert persisted.email == "new@example.com"
    assert persisted.password_hash == "new-password-hash"
    assert persisted.role is Role.PATIENT
    assert persisted.created_at is not None
    assert persisted.created_at.tzinfo is not None
    assert persisted.created_at.utcoffset() == timedelta(0)
    assert before <= persisted.created_at <= after

    with session_factory() as observer:
        assert observer.scalars(select(UserModel.id)).all() == []
    db_session.commit()
    with session_factory() as observer:
        assert observer.scalars(select(UserModel.id)).all() == [persisted.id]


def test_add_translates_duplicate_email_and_leaves_session_for_rollback(
    db_session: Session,
) -> None:
    existing = _seed_user(db_session, email="duplicate@example.com")
    repository = PostgresUserRepository(db_session)

    with pytest.raises(DuplicateEmailException):
        repository.add(
            User(
                id=None,
                email="duplicate@example.com",
                password_hash="other-hash",
                role=Role.PATIENT,
                created_at=None,
            )
        )

    assert not db_session.is_active
    db_session.rollback()
    reloaded = repository.get_by_email("duplicate@example.com")
    assert reloaded is not None
    assert reloaded.id == existing.id
    assert reloaded.password_hash == "seeded-password-hash"


def test_save_updates_role_and_returns_updated_entity(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    seeded = _seed_user(
        db_session,
        email="role-change@example.com",
        role=Role.PATIENT,
    )
    repository = PostgresUserRepository(db_session)
    target = repository.get_by_id(seeded.id)
    assert target is not None
    original_created_at = target.created_at
    original_hash = target.password_hash

    target.change_role(Role.DOCTOR)
    saved = repository.save(target)

    assert saved.id == seeded.id
    assert saved.email == "role-change@example.com"
    assert saved.password_hash == original_hash
    assert saved.created_at == original_created_at
    assert saved.role is Role.DOCTOR

    with session_factory() as observer:
        assert observer.get(UserModel, seeded.id).role == "patient"
    db_session.commit()
    db_session.expire_all()
    reloaded = repository.get_by_id(seeded.id)
    assert reloaded is not None
    assert reloaded.role is Role.DOCTOR


def test_save_missing_user_raises_user_not_found(db_session: Session) -> None:
    repository = PostgresUserRepository(db_session)
    missing = User(
        id=999_999,
        email="missing@example.com",
        password_hash="hash",
        role=Role.PATIENT,
        created_at=datetime.now(UTC),
    )

    with pytest.raises(UserNotFoundException):
        repository.save(missing)


def test_count_users_with_role_for_update_returns_zero_for_no_admins(
    db_session: Session,
) -> None:
    _seed_user(db_session, email="patient@example.com", role=Role.PATIENT)
    _seed_user(db_session, email="doctor@example.com", role=Role.DOCTOR)
    repository = PostgresUserRepository(db_session)

    assert repository.count_users_with_role_for_update(Role.ADMIN) == 0


def test_count_users_with_role_for_update_returns_one_admin(
    db_session: Session,
) -> None:
    _seed_user(db_session, email="admin@example.com", role=Role.ADMIN)
    _seed_user(db_session, email="patient@example.com", role=Role.PATIENT)
    repository = PostgresUserRepository(db_session)

    assert repository.count_users_with_role_for_update(Role.ADMIN) == 1


def test_count_users_with_role_for_update_returns_multiple_admins(
    db_session: Session,
) -> None:
    _seed_user(db_session, email="admin1@example.com", role=Role.ADMIN)
    _seed_user(db_session, email="admin2@example.com", role=Role.ADMIN)
    _seed_user(db_session, email="admin3@example.com", role=Role.ADMIN)
    _seed_user(db_session, email="patient@example.com", role=Role.PATIENT)
    repository = PostgresUserRepository(db_session)

    assert repository.count_users_with_role_for_update(Role.ADMIN) == 3


def test_count_users_with_role_for_update_counts_non_admin_roles(
    db_session: Session,
) -> None:
    _seed_user(db_session, email="admin@example.com", role=Role.ADMIN)
    _seed_user(db_session, email="patient1@example.com", role=Role.PATIENT)
    _seed_user(db_session, email="patient2@example.com", role=Role.PATIENT)
    _seed_user(db_session, email="doctor@example.com", role=Role.DOCTOR)
    _seed_user(db_session, email="reception@example.com", role=Role.RECEPTIONIST)
    repository = PostgresUserRepository(db_session)

    assert repository.count_users_with_role_for_update(Role.PATIENT) == 2
    assert repository.count_users_with_role_for_update(Role.DOCTOR) == 1
    assert repository.count_users_with_role_for_update(Role.RECEPTIONIST) == 1
    assert repository.count_users_with_role_for_update(Role.ADMIN) == 1


def test_count_users_with_role_for_update_locks_rows_until_transaction_end(
    db_session: Session,
    session_factory: sessionmaker[Session],
) -> None:
    admin = _seed_user(db_session, email="locked-admin@example.com", role=Role.ADMIN)
    repository = PostgresUserRepository(db_session)

    assert repository.count_users_with_role_for_update(Role.ADMIN) == 1
    assert db_session.in_transaction()

    with session_factory() as contender:
        with pytest.raises(OperationalError) as exc_info:
            contender.execute(
                select(UserModel.id)
                .where(UserModel.role == Role.ADMIN.value)
                .with_for_update(nowait=True)
            )
        assert getattr(exc_info.value.orig, "sqlstate", None) == "55P03"
        contender.rollback()

        db_session.rollback()
        locked_ids = (
            contender.execute(
                select(UserModel.id)
                .where(UserModel.role == Role.ADMIN.value)
                .with_for_update(nowait=True)
            )
            .scalars()
            .all()
        )
        assert locked_ids == [admin.id]
        contender.rollback()
