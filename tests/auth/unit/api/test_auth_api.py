"""Pruebas API de los endpoints públicos de registro e inicio de sesión."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from app.domain.entities.user import Role
from app.entrypoints.api.v1.dependencies import (
    get_password_hasher,
    get_token_service,
    get_user_repository,
)
from app.infrastructure.services.jwt_token_service import JwtTokenService
from app.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.auth.conftest import (
    FakePasswordHasher,
    FakeTokenService,
    InMemoryUserRepository,
)


@pytest.fixture
def api_app(
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> Iterator[FastAPI]:
    application = create_app()
    application.dependency_overrides[get_user_repository] = lambda: user_repository
    application.dependency_overrides[get_password_hasher] = lambda: password_hasher
    application.dependency_overrides[get_token_service] = lambda: token_service
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as test_client:
        yield test_client


def _register_and_login(
    client: TestClient,
    *,
    email: str = "profile@example.com",
    password: str = "Password1",
) -> tuple[dict[str, object], str]:
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert registered.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return registered.json(), login.json()["accessToken"]


def test_register_returns_201_public_profile_without_token(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    token_service: FakeTokenService,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "  New.Patient@Example.COM ",
            "password": "Password1",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "role", "createdAt"}
    assert isinstance(body["id"], int)
    assert body["id"] > 0
    assert body["email"] == "new.patient@example.com"
    assert body["role"] == "patient"
    created_at = datetime.fromisoformat(body["createdAt"])
    assert created_at.tzinfo is not None
    assert "accessToken" not in body
    assert "token" not in body
    assert "password" not in response.text
    assert "fake-hash" not in response.text
    assert "Password1" not in response.text

    stored = user_repository.get_by_email("new.patient@example.com")
    assert stored is not None
    assert stored.id == body["id"]
    assert stored.role is Role.PATIENT
    assert stored.password_hash == "fake-hash::Password1"
    assert password_hasher.hash_calls == ["Password1"]
    assert token_service.issue_calls == []


def test_register_duplicate_email_returns_409(
    client: TestClient,
    user_repository: InMemoryUserRepository,
) -> None:
    first = client.post(
        "/api/v1/auth/register",
        json={"email": "duplicate@example.com", "password": "Password1"},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/v1/auth/register",
        json={"email": " DUPLICATE@Example.COM ", "password": "Password2"},
    )

    assert second.status_code == 409
    assert second.json() == {
        "error": {
            "code": "EMAIL_ALREADY_EXISTS",
            "message": "Email is already registered",
            "details": [],
        }
    }
    assert "Password2" not in second.text
    assert len(user_repository.list_all()) == 1


@pytest.mark.parametrize(
    ("extra_field", "extra_value"),
    [
        ("role", "admin-canary"),
        ("unexpected", "extra-canary"),
    ],
)
def test_register_rejects_role_and_extra_fields_without_creating_account(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    password_hasher: FakePasswordHasher,
    extra_field: str,
    extra_value: str,
) -> None:
    payload = {
        "email": "rejected@example.com",
        "password": "PasswordCanary1",
        extra_field: extra_value,
    }

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert {detail["field"] for detail in error["details"]} == {extra_field}
    assert extra_value not in response.text
    assert "PasswordCanary1" not in response.text
    assert user_repository.list_all() == []
    assert password_hasher.hash_calls == []


def test_login_returns_200_token_response_shape(
    client: TestClient,
    token_service: FakeTokenService,
) -> None:
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": "login.user@example.com", "password": "Password1"},
    )
    assert registered.status_code == 201
    user_id = registered.json()["id"]

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": " LOGIN.USER@Example.COM ",
            "password": "Password1",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"accessToken", "tokenType", "expiresIn"}
    assert body["accessToken"] == f"fake-token-1-{user_id}-patient"
    assert body["tokenType"] == "bearer"
    assert body["expiresIn"] == 3600
    assert token_service.issue_calls == [(user_id, Role.PATIENT)]
    assert "password" not in response.text
    assert "fake-hash" not in response.text
    assert "Password1" not in response.text


def test_login_invalid_credentials_returns_identical_401_message(
    client: TestClient,
    token_service: FakeTokenService,
) -> None:
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": "existing@example.com", "password": "Password1"},
    )
    assert registered.status_code == 201

    unknown_email = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "Password1"},
    )
    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"email": "existing@example.com", "password": "WrongPassword1"},
    )

    assert unknown_email.status_code == 401
    assert wrong_password.status_code == 401
    expected_body = {
        "error": {
            "code": "INVALID_CREDENTIALS",
            "message": "Invalid email or password",
            "details": [],
        }
    }
    assert unknown_email.json() == expected_body
    assert wrong_password.json() == expected_body
    assert token_service.issue_calls == []
    assert "WrongPassword1" not in wrong_password.text
    assert "Password1" not in unknown_email.text
    assert "Password1" not in wrong_password.text


def test_profile_returns_authenticated_user_without_credentials(
    client: TestClient,
) -> None:
    registered_body, token = _register_and_login(client)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    profile = response.json()
    assert set(profile) == {"id", "email", "role", "createdAt"}
    assert profile == registered_body
    assert "password" not in profile
    assert "Password1" not in response.text
    assert "fake-hash" not in response.text
    assert token not in response.text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/auth/me"),
        ("post", "/api/v1/auth/logout"),
    ],
)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer invalid-token"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
    ],
    ids=["missing", "invalid", "non-bearer"],
)
def test_protected_endpoints_reject_missing_invalid_and_malformed_tokens(
    client: TestClient,
    method: str,
    path: str,
    headers: dict[str, str],
) -> None:
    response = getattr(client, method)(path, headers=headers)

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "INVALID_TOKEN",
            "message": "Invalid or missing authentication token",
            "details": [],
        }
    }


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/auth/me"),
        ("post", "/api/v1/auth/logout"),
    ],
)
def test_protected_endpoints_reject_expired_token(
    client: TestClient,
    api_app: FastAPI,
    method: str,
    path: str,
) -> None:
    expired_service = JwtTokenService(
        secret="expired-token-test-secret-with-at-least-32-characters",
        ttl=timedelta(minutes=-5),
    )
    api_app.dependency_overrides[get_token_service] = lambda: expired_service
    expired_token = expired_service.issue(1, Role.PATIENT)

    response = getattr(client, method)(
        path,
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "TOKEN_EXPIRED",
            "message": "Token has expired",
            "details": [],
        }
    }


def test_logout_returns_204_and_token_remains_valid(
    client: TestClient,
) -> None:
    registered_body, token = _register_and_login(
        client,
        email="logout@example.com",
    )
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post("/api/v1/auth/logout", headers=headers)

    assert response.status_code == 204
    assert response.content == b""

    profile_response = client.get("/api/v1/auth/me", headers=headers)
    assert profile_response.status_code == 200
    assert profile_response.json() == registered_body
