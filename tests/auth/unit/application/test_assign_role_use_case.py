"""Pruebas unitarias del caso de uso de asignación de roles."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.application.dtos.user_dtos import UserSummaryOutput
from app.application.use_cases.user.assign_role_use_case import AssignRoleUseCase
from app.domain.entities.user import Role, User
from app.domain.exceptions.user_exceptions import (
    LastAdminProtectionException,
    SelfRoleChangeException,
    UserNotFoundException,
)

from tests.auth.conftest import InMemoryUserRepository

ACTING_USER_ID = 1


def seed_user(
    repository: InMemoryUserRepository,
    user_id: int,
    email: str,
    role: Role,
) -> None:
    repository.seed(
        User(
            id=user_id,
            email=email,
            password_hash=f"secret-hash-{user_id}",
            role=role,
            created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        )
    )


@pytest.mark.parametrize("new_role", [Role.DOCTOR, Role.ADMIN])
def test_assign_role_rejects_self_change_before_any_repository_access(
    user_repository: InMemoryUserRepository,
    new_role: Role,
) -> None:
    seed_user(user_repository, 10, "admin@example.com", Role.ADMIN)
    use_case = AssignRoleUseCase(user_repository)

    with pytest.raises(SelfRoleChangeException):
        use_case.execute(10, new_role, acting_user_id=10)

    assert user_repository.count_calls == []
    assert user_repository.get_by_id_calls == []
    assert user_repository.save_calls == []


def test_assign_role_rejects_missing_target_after_locking_admins(
    user_repository: InMemoryUserRepository,
) -> None:
    use_case = AssignRoleUseCase(user_repository)

    with pytest.raises(UserNotFoundException):
        use_case.execute(99, Role.DOCTOR, acting_user_id=ACTING_USER_ID)

    assert user_repository.count_calls == [Role.ADMIN]
    assert user_repository.get_by_id_calls == [99]
    assert user_repository.save_calls == []
    assert user_repository.call_order == [
        "count_users_with_role_for_update:admin",
        "get_by_id:99",
    ]


def test_assign_role_same_role_is_idempotent_noop(
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, 10, "admin@example.com", Role.ADMIN)
    use_case = AssignRoleUseCase(user_repository)

    result = use_case.execute(10, Role.ADMIN, acting_user_id=ACTING_USER_ID)

    assert isinstance(result, UserSummaryOutput)
    assert result.id == 10
    assert result.email == "admin@example.com"
    assert result.role is Role.ADMIN
    assert user_repository.count_calls == [Role.ADMIN]
    assert user_repository.get_by_id_calls == [10]
    assert user_repository.save_calls == []
    assert user_repository.get_by_id(10).role is Role.ADMIN


def test_assign_role_protects_only_remaining_admin(
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, 10, "admin@example.com", Role.ADMIN)
    use_case = AssignRoleUseCase(user_repository)

    with pytest.raises(LastAdminProtectionException):
        use_case.execute(10, Role.DOCTOR, acting_user_id=ACTING_USER_ID)

    assert user_repository.count_calls == [Role.ADMIN]
    assert user_repository.get_by_id_calls == [10]
    assert user_repository.save_calls == []
    assert user_repository.call_order == [
        "count_users_with_role_for_update:admin",
        "get_by_id:10",
    ]
    assert user_repository.get_by_id(10).role is Role.ADMIN


def test_assign_role_promotes_patient_and_saves_after_locking(
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, 10, "patient@example.com", Role.PATIENT)
    use_case = AssignRoleUseCase(user_repository)

    result = use_case.execute(10, Role.DOCTOR, acting_user_id=ACTING_USER_ID)

    assert result.id == 10
    assert result.email == "patient@example.com"
    assert result.role is Role.DOCTOR
    assert set(result.model_dump(by_alias=True)) == {"id", "email", "role"}
    assert user_repository.save_calls[0].role is Role.DOCTOR
    assert user_repository.call_order == [
        "count_users_with_role_for_update:admin",
        "get_by_id:10",
        "save:10",
    ]
    persisted = user_repository.get_by_id(10)
    assert persisted is not None
    assert persisted.role is Role.DOCTOR


def test_assign_role_can_demote_one_of_two_admins(
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, 10, "first-admin@example.com", Role.ADMIN)
    seed_user(user_repository, 20, "second-admin@example.com", Role.ADMIN)
    use_case = AssignRoleUseCase(user_repository)

    result = use_case.execute(10, Role.PATIENT, acting_user_id=20)

    assert result.role is Role.PATIENT
    assert user_repository.count_calls == [Role.ADMIN]
    assert len(user_repository.save_calls) == 1
    assert user_repository.get_by_id(10).role is Role.PATIENT
    assert user_repository.get_by_id(20).role is Role.ADMIN


@pytest.mark.parametrize(
    ("initial_role", "new_role"),
    [
        (Role.PATIENT, Role.DOCTOR),
        (Role.RECEPTIONIST, Role.PATIENT),
        (Role.DOCTOR, Role.RECEPTIONIST),
        (Role.PATIENT, Role.ADMIN),
    ],
)
def test_assign_role_applies_allowed_role_changes(
    user_repository: InMemoryUserRepository,
    initial_role: Role,
    new_role: Role,
) -> None:
    seed_user(user_repository, 10, "target@example.com", initial_role)
    use_case = AssignRoleUseCase(user_repository)

    result = use_case.execute(10, new_role, acting_user_id=ACTING_USER_ID)

    assert result.role is new_role
    assert len(user_repository.save_calls) == 1
    assert user_repository.get_by_id(10).role is new_role
