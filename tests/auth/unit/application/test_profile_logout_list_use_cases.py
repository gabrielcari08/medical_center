"""Pruebas unitarias de perfil, cierre de sesión y listado de usuarios."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.application.dtos.user_dtos import UserProfileOutput, UserSummaryOutput
from app.application.use_cases.user.get_profile_use_case import GetProfileUseCase
from app.application.use_cases.user.list_users_use_case import ListUsersUseCase
from app.application.use_cases.user.logout_use_case import LogoutUseCase
from app.domain.entities.user import Role, User
from app.domain.exceptions.auth_exceptions import InvalidTokenException

from tests.auth.conftest import InMemoryUserRepository


def persisted_user(
    user_id: int,
    email: str,
    role: Role = Role.PATIENT,
) -> User:
    return User(
        id=user_id,
        email=email,
        password_hash=f"secret-hash-{user_id}",
        role=role,
        created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
    )


def test_get_profile_returns_public_fields_without_credentials(
    user_repository: InMemoryUserRepository,
) -> None:
    user_repository.seed(persisted_user(7, "doctor@example.com", Role.DOCTOR))
    use_case = GetProfileUseCase(user_repository)

    output = use_case.execute(7)

    assert isinstance(output, UserProfileOutput)
    assert output.id == 7
    assert output.email == "doctor@example.com"
    assert output.role is Role.DOCTOR
    assert output.created_at == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    dumped = output.model_dump(by_alias=True)
    assert set(dumped) == {"id", "email", "role", "createdAt"}
    assert "secret-hash-7" not in output.model_dump_json()
    assert "password" not in dumped
    assert "passwordHash" not in dumped


def test_get_profile_rejects_token_subject_missing_from_repository(
    user_repository: InMemoryUserRepository,
) -> None:
    use_case = GetProfileUseCase(user_repository)

    with pytest.raises(InvalidTokenException):
        use_case.execute(999)

    assert user_repository.get_by_id_calls == [999]


def test_logout_has_no_side_effects() -> None:
    use_case = LogoutUseCase()

    assert use_case.execute() is None
    assert use_case.execute() is None


def test_list_users_returns_complete_ordered_summaries_without_credentials(
    user_repository: InMemoryUserRepository,
) -> None:
    user_repository.seed(persisted_user(30, "receptionist@example.com", Role.RECEPTIONIST))
    user_repository.seed(persisted_user(10, "admin@example.com", Role.ADMIN))
    user_repository.seed(persisted_user(20, "patient@example.com", Role.PATIENT))
    use_case = ListUsersUseCase(user_repository)

    output = use_case.execute()

    assert user_repository.list_all_calls == 1
    assert [summary.id for summary in output] == [10, 20, 30]
    assert [summary.email for summary in output] == [
        "admin@example.com",
        "patient@example.com",
        "receptionist@example.com",
    ]
    assert [summary.role for summary in output] == [
        Role.ADMIN,
        Role.PATIENT,
        Role.RECEPTIONIST,
    ]
    assert all(isinstance(summary, UserSummaryOutput) for summary in output)
    for summary in output:
        dumped = summary.model_dump(by_alias=True)
        assert set(dumped) == {"id", "email", "role"}
        assert "password" not in dumped
        assert "passwordHash" not in dumped
        assert "secret-hash" not in summary.model_dump_json()


def test_list_users_returns_empty_list_when_no_users_exist(
    user_repository: InMemoryUserRepository,
) -> None:
    use_case = ListUsersUseCase(user_repository)

    output = use_case.execute()

    assert output == []
    assert user_repository.list_all_calls == 1
