"""Pruebas unitarias de la consulta interna de cuentas."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from app.application.dtos.internal_account_dtos import (
    AccountLookupInput,
    AccountLookupItem,
    AccountLookupOutput,
)
from app.application.use_cases.user.lookup_accounts_use_case import (
    LookupAccountsUseCase,
)
from app.domain.entities.user import Role, User
from pydantic import ValidationError

from tests.auth.conftest import InMemoryUserRepository


def persisted_user(user_id: int, role: Role) -> User:
    """Construye un usuario persistido con credenciales centinela."""
    return User(
        id=user_id,
        email=f"user-{user_id}@example.com",
        password_hash=f"secret-hash-{user_id}",
        role=role,
        created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
    )


def test_lookup_accounts_returns_found_accounts_sorted_without_sensitive_data(
    user_repository: InMemoryUserRepository,
) -> None:
    user_repository.seed(persisted_user(30, Role.PATIENT))
    user_repository.seed(persisted_user(10, Role.ADMIN))
    user_repository.seed(persisted_user(20, Role.DOCTOR))
    requested = AccountLookupInput(accountIds=[30, 10, 20, 999])
    use_case = LookupAccountsUseCase(user_repository)

    output = use_case.execute(requested)

    assert isinstance(output, AccountLookupOutput)
    assert [account.id for account in output.accounts] == [10, 20, 30]
    assert [account.role for account in output.accounts] == [
        Role.ADMIN,
        Role.DOCTOR,
        Role.PATIENT,
    ]
    assert all(isinstance(account, AccountLookupItem) for account in output.accounts)

    user_repository_calls = [f"get_by_ids:{requested.account_ids}"]
    assert user_repository.get_by_ids_calls == [requested.account_ids]
    assert user_repository.call_order == user_repository_calls
    assert user_repository.get_by_id_calls == []
    assert user_repository.get_by_email_calls == []
    assert user_repository.list_all_calls == 0

    dumped = output.model_dump()
    assert set(dumped) == {"accounts"}
    for account in dumped["accounts"]:
        assert set(account) == {"id", "role"}
    serialized = output.model_dump_json()
    for user_id in (10, 20, 30, 999):
        assert f"user-{user_id}@example.com" not in serialized
        assert f"secret-hash-{user_id}" not in serialized
    assert "password" not in serialized
    assert "email" not in serialized


def test_lookup_accounts_omits_missing_accounts(
    user_repository: InMemoryUserRepository,
) -> None:
    user_repository.seed(persisted_user(2, Role.RECEPTIONIST))
    use_case = LookupAccountsUseCase(user_repository)

    output = use_case.execute(AccountLookupInput(accountIds=[1, 2, 3]))

    assert [(account.id, account.role) for account in output.accounts] == [
        (2, Role.RECEPTIONIST),
    ]
    assert user_repository.get_by_ids_calls == [[1, 2, 3]]


def test_lookup_accounts_returns_empty_output_when_all_accounts_are_missing(
    user_repository: InMemoryUserRepository,
) -> None:
    user_repository.seed(persisted_user(1, Role.PATIENT))
    use_case = LookupAccountsUseCase(user_repository)

    output = use_case.execute(AccountLookupInput(accountIds=[100, 200]))

    assert output.accounts == []
    assert user_repository.get_by_ids_calls == [[100, 200]]


@pytest.mark.parametrize("account_ids", [[1], list(range(1, 501))])
def test_account_lookup_input_accepts_valid_batch_bounds(
    account_ids: list[int],
) -> None:
    data = AccountLookupInput(account_ids=account_ids)

    assert data.account_ids == account_ids


def test_account_lookup_input_accepts_camel_case_alias() -> None:
    data = AccountLookupInput(accountIds=[3, 1, 2])

    assert data.account_ids == [3, 1, 2]


@pytest.mark.parametrize(
    "account_ids",
    [
        [],
        [0],
        [-1],
        [1, 2, 1],
        list(range(1, 502)),
        ["1"],
        [True],
    ],
)
def test_account_lookup_input_rejects_invalid_account_ids(
    account_ids: list[object],
) -> None:
    with pytest.raises(ValidationError):
        AccountLookupInput(account_ids=account_ids)


@pytest.mark.parametrize(
    "extra_field",
    [
        {"email": "user@example.com"},
        {"role": "admin"},
        {"unexpected": "value"},
    ],
)
def test_account_lookup_input_rejects_unknown_fields(
    extra_field: dict[str, object],
) -> None:
    with pytest.raises(ValidationError) as error_info:
        AccountLookupInput(accountIds=[1], **extra_field)

    assert any(
        error["type"] == "extra_forbidden" for error in error_info.value.errors()
    )
