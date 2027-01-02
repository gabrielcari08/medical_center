"""Pruebas de integración de la consulta interna de cuentas."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from app.config import Settings
from app.domain.entities.user import Role, User
from app.entrypoints.api.v1 import dependencies
from app.entrypoints.api.v1.dependencies import get_settings
from app.infrastructure.repositories.postgres_user_repository import (
    PostgresUserRepository,
)
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from tests.auth.integration.conftest import TEST_INTERNAL_SERVICE_TOKEN

pytestmark = pytest.mark.integration

INTERNAL_HEADER = "X-Internal-Service-Token"
LOOKUP_PATH = "/api/v1/auth/internal/accounts/lookup"


def _assert_no_exposed_secret(text: str, *secrets: str) -> None:
    if any(secret and secret in text for secret in secrets):
        raise AssertionError("Response exposed sensitive data")


def _seed_user(
    session_factory: sessionmaker[Session],
    *,
    email: str,
    role: Role,
    password_hash: str,
) -> User:
    with session_factory() as session:
        repository = PostgresUserRepository(session)
        user = repository.add(
            User(
                id=None,
                email=email,
                password_hash=password_hash,
                role=role,
                created_at=None,
            )
        )
        session.commit()
    if user.id is None:
        raise AssertionError("Seeded user must have a persisted id")
    return user


@pytest.fixture
def internal_client(
    integration_settings: Settings,
    run_migrations: None,
) -> Iterator[TestClient]:
    del run_migrations
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: integration_settings
    try:
        with TestClient(application) as test_client:
            yield test_client
    finally:
        application.dependency_overrides.clear()


def test_postgres_repository_get_by_ids_returns_existing_and_omits_absent(
    run_migrations: None,
    session_factory: sessionmaker[Session],
) -> None:
    del run_migrations
    first = _seed_user(
        session_factory,
        email="repository-first@example.com",
        role=Role.PATIENT,
        password_hash="secret-hash-repository-first",
    )
    second = _seed_user(
        session_factory,
        email="repository-second@example.com",
        role=Role.ADMIN,
        password_hash="secret-hash-repository-second",
    )
    third = _seed_user(
        session_factory,
        email="repository-third@example.com",
        role=Role.DOCTOR,
        password_hash="secret-hash-repository-third",
    )
    absent_id = max(first.id, second.id, third.id) + 1000

    with session_factory() as session:
        repository = PostgresUserRepository(session)
        found = repository.get_by_ids([third.id, absent_id, first.id])
        empty = repository.get_by_ids([])

    assert {user.id for user in found} == {first.id, third.id}
    found_by_id = {user.id: user for user in found}
    assert found_by_id[first.id].role is Role.PATIENT
    assert found_by_id[third.id].role is Role.DOCTOR
    assert found_by_id[first.id].email == first.email
    assert found_by_id[third.id].email == third.email
    assert empty == []


def test_internal_lookup_route_with_real_repository_for_found_mixed_and_empty(
    internal_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    first = _seed_user(
        session_factory,
        email="route-first@example.com",
        role=Role.PATIENT,
        password_hash="secret-hash-route-first",
    )
    second = _seed_user(
        session_factory,
        email="route-second@example.com",
        role=Role.RECEPTIONIST,
        password_hash="secret-hash-route-second",
    )
    third = _seed_user(
        session_factory,
        email="route-third@example.com",
        role=Role.DOCTOR,
        password_hash="secret-hash-route-third",
    )
    absent_id = max(first.id, second.id, third.id) + 1000
    headers = {INTERNAL_HEADER: TEST_INTERNAL_SERVICE_TOKEN}
    sensitive_values = (
        TEST_INTERNAL_SERVICE_TOKEN,
        first.email,
        second.email,
        third.email,
        first.password_hash,
        second.password_hash,
        third.password_hash,
    )

    found_response = internal_client.post(
        LOOKUP_PATH,
        headers=headers,
        json={"accountIds": [second.id, first.id]},
    )
    mixed_response = internal_client.post(
        LOOKUP_PATH,
        headers=headers,
        json={"accountIds": [third.id, absent_id, first.id]},
    )
    empty_response = internal_client.post(
        LOOKUP_PATH,
        headers=headers,
        json={"accountIds": [absent_id, absent_id + 1]},
    )

    assert found_response.status_code == 200
    assert found_response.json() == {
        "accounts": [
            {"id": first.id, "role": "patient"},
            {"id": second.id, "role": "receptionist"},
        ]
    }
    assert mixed_response.status_code == 200
    assert mixed_response.json() == {
        "accounts": [
            {"id": first.id, "role": "patient"},
            {"id": third.id, "role": "doctor"},
        ]
    }
    assert empty_response.status_code == 200
    assert empty_response.json() == {"accounts": []}

    for response in (found_response, mixed_response, empty_response):
        _assert_no_exposed_secret(response.text, *sensitive_values)
        assert "password" not in response.text
        assert "passwordHash" not in response.text
        assert "email" not in response.text
        for account in response.json()["accounts"]:
            assert set(account) == {"id", "role"}


def test_internal_lookup_rejects_missing_or_invalid_token_before_db_access(
    internal_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seeded = _seed_user(
        session_factory,
        email="rejected-token@example.com",
        role=Role.ADMIN,
        password_hash="secret-hash-rejected-token",
    )
    database_factory_calls = 0
    real_factory = dependencies.create_engine_and_session_factory

    def spy_factory(settings: Settings) -> object:
        nonlocal database_factory_calls
        database_factory_calls += 1
        return real_factory(settings)

    monkeypatch.setattr(
        dependencies,
        "create_engine_and_session_factory",
        spy_factory,
    )
    wrong_token = "wrong-internal-token-with-at-least-32-characters"
    invalid_headers = [
        {},
        {INTERNAL_HEADER: ""},
        {INTERNAL_HEADER: wrong_token},
        {"Authorization": "Bearer user-jwt-is-not-a-service-token"},
    ]

    for headers in invalid_headers:
        response = internal_client.post(
            LOOKUP_PATH,
            headers=headers,
            json={"accountIds": [seeded.id]},
        )

        assert response.status_code == 401
        assert response.json() == {
            "error": {
                "code": "INVALID_INTERNAL_TOKEN",
                "message": "Invalid or missing internal service token",
                "details": [],
            }
        }
        _assert_no_exposed_secret(
            response.text,
            TEST_INTERNAL_SERVICE_TOKEN,
            seeded.password_hash,
            wrong_token,
        )
        assert database_factory_calls == 0

    with session_factory() as session:
        stored = PostgresUserRepository(session).list_all()

    assert len(stored) == 1
    assert stored[0].id == seeded.id
    assert stored[0].email == seeded.email
    assert stored[0].password_hash == seeded.password_hash
    assert stored[0].role is Role.ADMIN
