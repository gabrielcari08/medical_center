"""Pruebas API del endpoint interno de consulta de cuentas."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from app.config import Settings
from app.domain.entities.user import Role, User
from app.entrypoints.api.v1.dependencies import get_settings, get_user_repository
from app.infrastructure.services.jwt_token_service import JwtTokenService
from app.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.auth.conftest import TEST_INTERNAL_SERVICE_TOKEN, InMemoryUserRepository

INTERNAL_HEADER = "X-Internal-Service-Token"
JWT_SECRET = "internal-api-test-jwt-secret-with-at-least-32-characters"
DB_PASSWORD = "internal-api-test-db-password"


def make_settings() -> Settings:
    return Settings(
        db_user="auth_service",
        db_password=DB_PASSWORD,
        jwt_secret=JWT_SECRET,
        internal_service_token=TEST_INTERNAL_SERVICE_TOKEN,
    )


def seed_user(
    repository: InMemoryUserRepository,
    *,
    user_id: int,
    role: Role,
) -> User:
    return repository.seed(
        User(
            id=user_id,
            email=f"account-{user_id}@example.com",
            password_hash=f"secret-hash-{user_id}",
            role=role,
            created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        )
    )


@pytest.fixture
def api_app(user_repository: InMemoryUserRepository) -> Iterator[FastAPI]:
    application = create_app()
    application.dependency_overrides[get_user_repository] = lambda: user_repository
    application.dependency_overrides[get_settings] = make_settings
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as test_client:
        yield test_client


def test_lookup_returns_found_accounts_sorted_and_omits_missing(
    client: TestClient,
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, user_id=1, role=Role.PATIENT)
    seed_user(user_repository, user_id=2, role=Role.DOCTOR)
    seed_user(user_repository, user_id=3, role=Role.RECEPTIONIST)
    seed_user(user_repository, user_id=4, role=Role.ADMIN)

    response = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        headers={INTERNAL_HEADER: TEST_INTERNAL_SERVICE_TOKEN},
        json={"accountIds": [3, 999, 1, 2]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "accounts": [
            {"id": 1, "role": "patient"},
            {"id": 2, "role": "doctor"},
            {"id": 3, "role": "receptionist"},
        ]
    }
    assert all(set(account) == {"id", "role"} for account in body["accounts"])
    assert user_repository.get_by_ids_calls == [[3, 999, 1, 2]]
    for value in (
        "account-1@example.com",
        "account-2@example.com",
        "account-3@example.com",
        "account-4@example.com",
        "secret-hash",
        "password",
        "email",
        "createdAt",
        TEST_INTERNAL_SERVICE_TOKEN,
    ):
        assert value not in response.text


def test_lookup_returns_200_with_empty_accounts_when_none_exist(
    client: TestClient,
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, user_id=1, role=Role.PATIENT)

    response = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        headers={INTERNAL_HEADER: TEST_INTERNAL_SERVICE_TOKEN},
        json={"accountIds": [999, 1000]},
    )

    assert response.status_code == 200
    assert response.json() == {"accounts": []}
    assert user_repository.get_by_ids_calls == [[999, 1000]]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {INTERNAL_HEADER: ""},
        {INTERNAL_HEADER: "wrong-internal-token-with-at-least-32-characters"},
        {INTERNAL_HEADER: "   "},
    ],
    ids=["missing", "empty", "wrong", "whitespace"],
)
def test_lookup_rejects_missing_empty_or_wrong_internal_token(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    headers: dict[str, str],
) -> None:
    response = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        headers=headers,
        json={"accountIds": [1]},
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "INVALID_INTERNAL_TOKEN",
            "message": "Invalid or missing internal service token",
            "details": [],
        }
    }
    assert user_repository.get_by_ids_calls == []
    assert TEST_INTERNAL_SERVICE_TOKEN not in response.text


def test_lookup_rejects_user_jwt_without_internal_service_token(
    client: TestClient,
    user_repository: InMemoryUserRepository,
) -> None:
    seed_user(user_repository, user_id=1, role=Role.ADMIN)
    token_service = JwtTokenService(secret=JWT_SECRET)
    user_token = token_service.issue(1, Role.ADMIN)

    authorization_only = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        headers={"Authorization": f"Bearer {user_token}"},
        json={"accountIds": [1]},
    )
    jwt_as_internal_token = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        headers={INTERNAL_HEADER: user_token},
        json={"accountIds": [1]},
    )

    for response in (authorization_only, jwt_as_internal_token):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_INTERNAL_TOKEN"
        assert user_token not in response.text
    assert user_repository.get_by_ids_calls == []


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        ({}, "accountIds"),
        ({"accountIds": []}, "accountIds"),
        ({"accountIds": list(range(1, 502))}, "accountIds"),
        ({"accountIds": [1, 2, 1]}, "accountIds"),
        ({"accountIds": [0]}, "accountIds"),
        ({"accountIds": [-1]}, "accountIds"),
        ({"accountIds": ["1"]}, "accountIds.0"),
        ({"accountIds": [True]}, "accountIds.0"),
        ({"accountIds": [1], "email": "extra@example.com"}, "email"),
        ({"accountIds": [1], "role": "admin"}, "role"),
    ],
    ids=[
        "missing",
        "empty",
        "too-many",
        "duplicate",
        "zero",
        "negative",
        "string-id",
        "boolean-id",
        "extra-email",
        "extra-role",
    ],
)
def test_lookup_rejects_invalid_payload_with_uniform_422(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    payload: dict[str, object],
    expected_field: str,
) -> None:
    response = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        headers={INTERNAL_HEADER: TEST_INTERNAL_SERVICE_TOKEN},
        json=payload,
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert expected_field in {detail["field"] for detail in error["details"]}
    assert "extra@example.com" not in response.text
    assert "admin" not in response.text
    assert user_repository.get_by_ids_calls == []


def test_lookup_checks_internal_token_before_payload_validation(
    client: TestClient,
    user_repository: InMemoryUserRepository,
) -> None:
    response = client.post(
        "/api/v1/auth/internal/accounts/lookup",
        json={"accountIds": []},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_INTERNAL_TOKEN"
    assert user_repository.get_by_ids_calls == []
