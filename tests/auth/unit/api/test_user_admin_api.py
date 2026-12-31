"""Pruebas API de los endpoints administrativos de usuarios."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from app.domain.entities.user import Role, User
from app.entrypoints.api.v1.dependencies import (
    get_password_hasher,
    get_token_service,
    get_user_repository,
)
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


def _seed_user(
    repository: InMemoryUserRepository,
    *,
    email: str,
    role: Role,
) -> User:
    return repository.seed(
        User(
            id=None,
            email=email,
            password_hash="fake-hash::Secret1",
            role=role,
            created_at=None,
        )
    )


def _auth_headers(
    token_service: FakeTokenService,
    user_id: int,
    role: Role,
) -> dict[str, str]:
    token = token_service.issue(user_id, role)
    return {"Authorization": f"Bearer {token}"}


def test_list_users_returns_ordered_summaries_without_credentials(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
) -> None:
    seeded = [
        _seed_user(user_repository, email="zoe@example.com", role=Role.PATIENT),
        _seed_user(user_repository, email="ana@example.com", role=Role.ADMIN),
        _seed_user(user_repository, email="miguel@example.com", role=Role.DOCTOR),
    ]
    headers = _auth_headers(token_service, seeded[1].id, Role.ADMIN)

    response = client.get("/api/v1/auth/users", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body == [
        {"id": 1, "email": "zoe@example.com", "role": "patient"},
        {"id": 2, "email": "ana@example.com", "role": "admin"},
        {"id": 3, "email": "miguel@example.com", "role": "doctor"},
    ]
    assert "password" not in response.text
    assert "fake-hash" not in response.text
    assert all(set(item) == {"id", "email", "role"} for item in body)


@pytest.mark.parametrize(
    "role",
    [Role.PATIENT, Role.RECEPTIONIST, Role.DOCTOR],
)
def test_non_admin_roles_are_forbidden_for_admin_endpoints(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
    role: Role,
) -> None:
    admin = _seed_user(user_repository, email="admin@example.com", role=Role.ADMIN)
    target = _seed_user(user_repository, email="target@example.com", role=Role.PATIENT)
    headers = _auth_headers(token_service, target.id, role)

    list_response = client.get("/api/v1/auth/users", headers=headers)
    assign_response = client.put(
        f"/api/v1/auth/users/{admin.id}/role",
        headers=headers,
        json={"role": "doctor"},
    )

    assert list_response.status_code == 403
    assert list_response.json()["error"]["code"] == "FORBIDDEN"
    assert assign_response.status_code == 403
    assert assign_response.json()["error"]["code"] == "FORBIDDEN"
    stored_admin = user_repository.get_by_id(admin.id)
    assert stored_admin is not None
    assert stored_admin.role is Role.ADMIN


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        ("GET", "/api/v1/auth/users", None),
        ("PUT", "/api/v1/auth/users/1/role", {"role": "doctor"}),
    ],
)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer invalid-token"},
    ],
    ids=["missing", "invalid"],
)
def test_admin_endpoints_require_authentication(
    client: TestClient,
    method: str,
    path: str,
    json_body: dict[str, str] | None,
    headers: dict[str, str],
) -> None:
    request_kwargs: dict[str, object] = {"headers": headers}
    if json_body is not None:
        request_kwargs["json"] = json_body

    response = client.request(method, path, **request_kwargs)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_assign_role_updates_user_and_returns_summary(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
) -> None:
    admin = _seed_user(user_repository, email="admin@example.com", role=Role.ADMIN)
    target = _seed_user(user_repository, email="target@example.com", role=Role.PATIENT)
    headers = _auth_headers(token_service, admin.id, Role.ADMIN)

    response = client.put(
        f"/api/v1/auth/users/{target.id}/role",
        headers=headers,
        json={"role": "doctor"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": target.id,
        "email": "target@example.com",
        "role": "doctor",
    }
    updated = user_repository.get_by_id(target.id)
    assert updated is not None
    assert updated.role is Role.DOCTOR
    assert "password" not in response.text
    assert "fake-hash" not in response.text


def test_assign_role_same_role_is_idempotent_200(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
) -> None:
    admin = _seed_user(user_repository, email="admin@example.com", role=Role.ADMIN)
    target = _seed_user(user_repository, email="doctor@example.com", role=Role.DOCTOR)
    headers = _auth_headers(token_service, admin.id, Role.ADMIN)

    response = client.put(
        f"/api/v1/auth/users/{target.id}/role",
        headers=headers,
        json={"role": "doctor"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": target.id,
        "email": "doctor@example.com",
        "role": "doctor",
    }
    assert user_repository.save_calls == []
    stored = user_repository.get_by_id(target.id)
    assert stored is not None
    assert stored.role is Role.DOCTOR


def test_assign_role_missing_target_returns_404(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
) -> None:
    admin = _seed_user(user_repository, email="admin@example.com", role=Role.ADMIN)
    headers = _auth_headers(token_service, admin.id, Role.ADMIN)

    response = client.put(
        "/api/v1/auth/users/999/role",
        headers=headers,
        json={"role": "doctor"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "USER_NOT_FOUND"


def test_admin_cannot_change_own_role(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
) -> None:
    admin = _seed_user(user_repository, email="admin@example.com", role=Role.ADMIN)
    headers = _auth_headers(token_service, admin.id, Role.ADMIN)

    response = client.put(
        f"/api/v1/auth/users/{admin.id}/role",
        headers=headers,
        json={"role": "doctor"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SELF_ROLE_CHANGE_NOT_ALLOWED"
    stored = user_repository.get_by_id(admin.id)
    assert stored is not None
    assert stored.role is Role.ADMIN
    assert user_repository.count_calls == []


def test_assign_role_blocks_demoting_last_admin(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
) -> None:
    sole_admin = _seed_user(
        user_repository,
        email="sole-admin@example.com",
        role=Role.ADMIN,
    )
    headers = _auth_headers(token_service, 999, Role.ADMIN)

    response = client.put(
        f"/api/v1/auth/users/{sole_admin.id}/role",
        headers=headers,
        json={"role": "patient"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "LAST_ADMIN_PROTECTED"
    stored = user_repository.get_by_id(sole_admin.id)
    assert stored is not None
    assert stored.role is Role.ADMIN
    assert user_repository.save_calls == []


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        ({"role": "superadmin"}, "role"),
        ({"role": "doctor", "user_id": 1}, "user_id"),
        ({"role": "doctor", "unexpected": "extra-canary"}, "unexpected"),
    ],
    ids=["invalid-role", "extra-user-id", "extra-field"],
)
def test_assign_role_rejects_invalid_payload_with_422(
    client: TestClient,
    user_repository: InMemoryUserRepository,
    token_service: FakeTokenService,
    payload: dict[str, object],
    expected_field: str,
) -> None:
    admin = _seed_user(user_repository, email="admin@example.com", role=Role.ADMIN)
    target = _seed_user(user_repository, email="target@example.com", role=Role.PATIENT)
    headers = _auth_headers(token_service, admin.id, Role.ADMIN)

    response = client.put(
        f"/api/v1/auth/users/{target.id}/role",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert expected_field in {detail["field"] for detail in error["details"]}
    assert "superadmin" not in response.text
    assert "extra-canary" not in response.text
    stored = user_repository.get_by_id(target.id)
    assert stored is not None
    assert stored.role is Role.PATIENT
    assert user_repository.save_calls == []
