"""Pruebas de integración del flujo completo de la API de autenticación."""

from __future__ import annotations

from collections.abc import Iterator

import jwt
import pytest
from app.config import Settings
from app.domain.entities.user import Role, User
from app.entrypoints.api.v1.dependencies import get_settings
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from app.infrastructure.services.argon2_password_hasher import Argon2PasswordHasher
from app.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from tests.auth.integration.conftest import TEST_JWT_SECRET

pytestmark = pytest.mark.integration

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "AdminPassword1"
PATIENT_EMAIL = "patient@example.com"
PATIENT_PASSWORD = "PatientPassword1"


@pytest.fixture
def api_app(integration_settings: Settings) -> Iterator[FastAPI]:
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: integration_settings
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(api_app: FastAPI, run_migrations: None) -> Iterator[TestClient]:
    del run_migrations
    with TestClient(api_app) as test_client:
        yield test_client


def _seed_user(
    session_factory: sessionmaker[Session],
    *,
    email: str,
    password: str,
    role: Role,
) -> User:
    hasher = Argon2PasswordHasher()
    with session_factory() as session:
        repository = PostgresUserRepository(session)
        user = repository.add(
            User(
                id=None,
                email=email,
                password_hash=hasher.hash(password),
                role=role,
                created_at=None,
            )
        )
        session.commit()
        return user


def _login(client: TestClient, email: str, password: str) -> tuple[str, dict[str, object]]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"accessToken", "tokenType", "expiresIn"}
    assert body["tokenType"] == "bearer"
    assert body["expiresIn"] == 3600
    return str(body["accessToken"]), body


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assert_no_credentials(response_text: str, *secrets_to_hide: str) -> None:
    for credential_key in ("password", "passwordHash", "password_hash"):
        assert credential_key not in response_text
    for secret in secrets_to_hide:
        assert secret not in response_text


def _decode_claims(token: str) -> dict[str, object]:
    return jwt.decode(token, TEST_JWT_SECRET, algorithms=["HS256"])


def test_register_login_profile_admin_list_role_change_and_logout_flow(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    admin = _seed_user(
        session_factory,
        email=ADMIN_EMAIL,
        password=ADMIN_PASSWORD,
        role=Role.ADMIN,
    )

    registered = client.post(
        "/api/v1/auth/register",
        json={"email": " Patient@Example.COM ", "password": PATIENT_PASSWORD},
    )

    assert registered.status_code == 201
    registered_body = registered.json()
    assert set(registered_body) == {"id", "email", "role", "createdAt"}
    assert registered_body["email"] == PATIENT_EMAIL
    assert registered_body["role"] == "patient"
    assert "accessToken" not in registered_body
    assert "token" not in registered_body

    patient_id = int(registered_body["id"])
    with session_factory() as session:
        stored_patient = PostgresUserRepository(session).get_by_id(patient_id)
        assert stored_patient is not None
        assert stored_patient.password_hash != PATIENT_PASSWORD
        assert stored_patient.password_hash.startswith("$argon2id$")
        assert Argon2PasswordHasher().verify(
            stored_patient.password_hash,
            PATIENT_PASSWORD,
        )

    old_patient_token, _ = _login(client, PATIENT_EMAIL, PATIENT_PASSWORD)
    old_claims = _decode_claims(old_patient_token)
    assert old_claims["sub"] == str(patient_id)
    assert old_claims["role"] == "patient"
    assert old_patient_token not in registered.text

    profile = client.get("/api/v1/auth/me", headers=_bearer(old_patient_token))

    assert profile.status_code == 200
    assert set(profile.json()) == {"id", "email", "role", "createdAt"}
    assert profile.json()["id"] == patient_id
    assert profile.json()["email"] == PATIENT_EMAIL
    assert profile.json()["role"] == "patient"

    admin_token, _ = _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)

    users = client.get("/api/v1/auth/users", headers=_bearer(admin_token))

    assert users.status_code == 200
    assert users.json() == [
        {"id": admin.id, "email": ADMIN_EMAIL, "role": "admin"},
        {"id": patient_id, "email": PATIENT_EMAIL, "role": "patient"},
    ]
    assert all(set(item) == {"id", "email", "role"} for item in users.json())

    role_update = client.put(
        f"/api/v1/auth/users/{patient_id}/role",
        headers=_bearer(admin_token),
        json={"role": "doctor"},
    )

    assert role_update.status_code == 200
    assert role_update.json() == {
        "id": patient_id,
        "email": PATIENT_EMAIL,
        "role": "doctor",
    }

    assert _decode_claims(old_patient_token)["role"] == "patient"

    new_patient_token, _ = _login(client, PATIENT_EMAIL, PATIENT_PASSWORD)
    assert _decode_claims(new_patient_token)["role"] == "doctor"

    updated_profile = client.get("/api/v1/auth/me", headers=_bearer(new_patient_token))

    assert updated_profile.status_code == 200
    assert updated_profile.json()["role"] == "doctor"

    logout = client.post("/api/v1/auth/logout", headers=_bearer(new_patient_token))

    assert logout.status_code == 204
    assert logout.content == b""

    profile_after_logout = client.get(
        "/api/v1/auth/me",
        headers=_bearer(new_patient_token),
    )
    assert profile_after_logout.status_code == 200
    assert profile_after_logout.json()["role"] == "doctor"

    _assert_no_credentials(
        registered.text + profile.text + users.text + role_update.text,
        PATIENT_PASSWORD,
        ADMIN_PASSWORD,
        stored_patient.password_hash,
    )


def test_admin_self_role_change_is_rejected_and_same_role_update_is_idempotent(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    admin = _seed_user(
        session_factory,
        email=ADMIN_EMAIL,
        password=ADMIN_PASSWORD,
        role=Role.ADMIN,
    )
    target = _seed_user(
        session_factory,
        email="doctor@example.com",
        password="DoctorPassword1",
        role=Role.DOCTOR,
    )
    admin_token, _ = _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)

    self_change = client.put(
        f"/api/v1/auth/users/{admin.id}/role",
        headers=_bearer(admin_token),
        json={"role": "patient"},
    )

    assert self_change.status_code == 409
    assert self_change.json()["error"]["code"] == "SELF_ROLE_CHANGE_NOT_ALLOWED"

    same_role = client.put(
        f"/api/v1/auth/users/{target.id}/role",
        headers=_bearer(admin_token),
        json={"role": "doctor"},
    )

    assert same_role.status_code == 200
    assert same_role.json() == {
        "id": target.id,
        "email": "doctor@example.com",
        "role": "doctor",
    }

    with session_factory() as session:
        repository = PostgresUserRepository(session)
        stored_admin = repository.get_by_id(admin.id)
        stored_target = repository.get_by_id(target.id)
        assert stored_admin is not None
        assert stored_admin.role is Role.ADMIN
        assert stored_target is not None
        assert stored_target.role is Role.DOCTOR

    _assert_no_credentials(
        self_change.text + same_role.text,
        ADMIN_PASSWORD,
        "DoctorPassword1",
    )


def test_last_admin_protection_rejects_demotion_by_stale_admin_token(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    first_admin = _seed_user(
        session_factory,
        email="first-admin@example.com",
        password="FirstAdminPassword1",
        role=Role.ADMIN,
    )
    second_admin = _seed_user(
        session_factory,
        email="second-admin@example.com",
        password="SecondAdminPassword1",
        role=Role.ADMIN,
    )
    first_token, _ = _login(client, "first-admin@example.com", "FirstAdminPassword1")
    second_token, _ = _login(client, "second-admin@example.com", "SecondAdminPassword1")

    demote_second = client.put(
        f"/api/v1/auth/users/{second_admin.id}/role",
        headers=_bearer(first_token),
        json={"role": "doctor"},
    )
    assert demote_second.status_code == 200
    assert demote_second.json()["role"] == "doctor"

    demote_first = client.put(
        f"/api/v1/auth/users/{first_admin.id}/role",
        headers=_bearer(second_token),
        json={"role": "patient"},
    )

    assert demote_first.status_code == 409
    assert demote_first.json()["error"]["code"] == "LAST_ADMIN_PROTECTED"

    with session_factory() as session:
        repository = PostgresUserRepository(session)
        admins = [user for user in repository.list_all() if user.role is Role.ADMIN]
        stored_first = repository.get_by_id(first_admin.id)
        stored_second = repository.get_by_id(second_admin.id)
    assert len(admins) == 1
    assert stored_first is not None
    assert stored_first.role is Role.ADMIN
    assert stored_second is not None
    assert stored_second.role is Role.DOCTOR
