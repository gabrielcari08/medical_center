"""Pruebas unitarias de dependencias de FastAPI y seguridad Bearer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

import pytest
from app.application.use_cases.user import (
    AssignRoleUseCase,
    BootstrapAdminUseCase,
    GetProfileUseCase,
    ListUsersUseCase,
    LoginUserUseCase,
    LogoutUseCase,
    RegisterUserUseCase,
)
from app.config import Settings
from app.domain.entities.user import Role
from app.domain.exceptions.auth_exceptions import (
    ForbiddenException,
    InvalidTokenException,
    TokenExpiredException,
)
from app.domain.services.token_service import TokenPayload
from app.entrypoints.api.v1 import dependencies
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from app.infrastructure.services.argon2_password_hasher import Argon2PasswordHasher
from app.infrastructure.services.jwt_token_service import JwtTokenService
from app.main import create_app
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

from tests.auth.conftest import (
    TEST_INTERNAL_SERVICE_TOKEN,
    FakePasswordHasher,
    FakeTokenService,
    InMemoryUserRepository,
)

SECRET_JWT = "dependency-test-jwt-secret-with-at-least-32-characters"


def _make_settings() -> Settings:
    return Settings(
        db_user="auth_service",
        db_password="db-password",
        jwt_secret=SECRET_JWT,
        internal_service_token=TEST_INTERNAL_SERVICE_TOKEN,
    )


class RecordingSession:
    """Sesión falsa que registra las operaciones de transacción y cierre."""

    def __init__(self, events: list[str]) -> None:
        self.events = events

    def begin(self) -> None:
        self.events.append("begin")

    def commit(self) -> None:
        self.events.append("commit")

    def rollback(self) -> None:
        self.events.append("rollback")

    def close(self) -> None:
        self.events.append("close")


class RecordingEngine:
    """Motor falso que registra su liberación."""

    def __init__(self, events: list[str]) -> None:
        self.events = events

    def dispose(self) -> None:
        self.events.append("dispose")


def _install_fake_database(
    monkeypatch: pytest.MonkeyPatch,
    events: list[str],
) -> RecordingSession:
    session = RecordingSession(events)
    engine = RecordingEngine(events)

    def factory(_settings: Settings) -> tuple[RecordingEngine, object]:
        return engine, lambda: session

    monkeypatch.setattr(dependencies, "create_engine_and_session_factory", factory)
    return session


def test_get_settings_loads_auth_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_DB_USER", "env_user")
    monkeypatch.setenv("AUTH_DB_PASSWORD", "env-password")
    monkeypatch.setenv("AUTH_DB_HOST", "db.internal")
    monkeypatch.setenv("AUTH_DB_PORT", "6543")
    monkeypatch.setenv("AUTH_JWT_SECRET", SECRET_JWT)
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", TEST_INTERNAL_SERVICE_TOKEN)

    settings = dependencies.get_settings()

    assert settings.db_user == "env_user"
    assert settings.db_password.get_secret_value() == "env-password"
    assert settings.db_host == "db.internal"
    assert settings.db_port == 6543
    assert settings.jwt_secret.get_secret_value() == SECRET_JWT
    assert (
        settings.internal_service_token.get_secret_value()
        == TEST_INTERNAL_SERVICE_TOKEN
    )


def test_get_db_session_commits_closes_and_disposes_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    session = _install_fake_database(monkeypatch, events)

    generator = dependencies.get_db_session(_make_settings())
    assert next(generator) is session
    assert events == ["begin"]

    with pytest.raises(StopIteration):
        next(generator)

    assert events == ["begin", "commit", "close", "dispose"]


def test_get_db_session_rolls_back_on_route_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    session = _install_fake_database(monkeypatch, events)

    generator = dependencies.get_db_session(_make_settings())
    assert next(generator) is session

    with pytest.raises(RuntimeError, match="fallo de prueba"):
        generator.throw(RuntimeError("fallo de prueba"))

    assert events == ["begin", "rollback", "close", "dispose"]


def test_get_db_session_rolls_back_if_closed_before_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    _install_fake_database(monkeypatch, events)

    generator = dependencies.get_db_session(_make_settings())
    next(generator)
    generator.close()

    assert events == ["begin", "rollback", "close", "dispose"]


def test_infrastructure_dependency_providers() -> None:
    settings = _make_settings()
    fake_session = object()

    repository = dependencies.get_user_repository(fake_session)
    hasher = dependencies.get_password_hasher()
    token_service = dependencies.get_token_service(settings)

    assert isinstance(repository, PostgresUserRepository)
    assert repository._session is fake_session
    assert isinstance(hasher, Argon2PasswordHasher)
    assert isinstance(token_service, JwtTokenService)
    token = token_service.issue(17, Role.DOCTOR)
    payload = token_service.verify(token)
    assert payload.user_id == 17
    assert payload.role is Role.DOCTOR


def test_use_case_provider_dependencies() -> None:
    repository = InMemoryUserRepository()
    hasher = FakePasswordHasher()
    token_service = FakeTokenService()

    assert isinstance(
        dependencies.get_register_user_use_case(repository, hasher),
        RegisterUserUseCase,
    )
    assert isinstance(
        dependencies.get_login_user_use_case(repository, hasher, token_service),
        LoginUserUseCase,
    )
    assert isinstance(
        dependencies.get_profile_use_case(repository),
        GetProfileUseCase,
    )
    assert isinstance(dependencies.get_logout_use_case(), LogoutUseCase)
    assert isinstance(
        dependencies.get_list_users_use_case(repository),
        ListUsersUseCase,
    )
    assert isinstance(
        dependencies.get_assign_role_use_case(repository),
        AssignRoleUseCase,
    )
    assert isinstance(
        dependencies.get_bootstrap_admin_use_case(repository, hasher),
        BootstrapAdminUseCase,
    )


@pytest.mark.parametrize(
    "credentials",
    [
        None,
        HTTPAuthorizationCredentials(scheme="Basic", credentials="token"),
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=""),
    ],
)
def test_get_current_token_payload_rejects_missing_or_malformed_credentials(
    credentials: HTTPAuthorizationCredentials | None,
) -> None:
    token_service = JwtTokenService(secret=SECRET_JWT)

    with pytest.raises(InvalidTokenException):
        dependencies.get_current_token_payload(credentials, token_service)


def test_get_current_token_payload_rejects_invalid_token() -> None:
    token_service = JwtTokenService(secret=SECRET_JWT)
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials="not-a-valid-jwt",
    )

    with pytest.raises(InvalidTokenException):
        dependencies.get_current_token_payload(credentials, token_service)


def test_get_current_token_payload_rejects_expired_token() -> None:
    expired_issuer = JwtTokenService(
        secret=SECRET_JWT,
        ttl=timedelta(seconds=-60),
    )
    token_service = JwtTokenService(secret=SECRET_JWT)
    expired_token = expired_issuer.issue(9, Role.PATIENT)
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=expired_token,
    )

    with pytest.raises(TokenExpiredException):
        dependencies.get_current_token_payload(credentials, token_service)


def test_get_current_token_payload_returns_valid_payload() -> None:
    token_service = JwtTokenService(secret=SECRET_JWT)
    token = token_service.issue(42, Role.DOCTOR)
    credentials = HTTPAuthorizationCredentials(scheme="bearer", credentials=token)

    payload = dependencies.get_current_token_payload(credentials, token_service)

    assert payload.user_id == 42
    assert payload.role is Role.DOCTOR
    assert payload.expires_at > datetime.now(UTC)


def test_require_admin_accepts_admin_token_payload() -> None:
    payload = TokenPayload(
        user_id=1,
        role=Role.ADMIN,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    assert dependencies.require_admin(payload) is payload


@pytest.mark.parametrize("role", [Role.PATIENT, Role.RECEPTIONIST, Role.DOCTOR])
def test_require_admin_rejects_non_admin_token_role(role: Role) -> None:
    payload = TokenPayload(
        user_id=5,
        role=role,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    with pytest.raises(ForbiddenException):
        dependencies.require_admin(payload)


def test_admin_route_uses_bearer_token_role() -> None:
    token_service = JwtTokenService(secret=SECRET_JWT)
    application = create_app()

    @application.get("/admin-check")
    def admin_check(
        payload: Annotated[TokenPayload, Depends(dependencies.require_admin)],
    ) -> dict[str, str]:
        return {"role": payload.role.value}

    application.dependency_overrides[dependencies.get_token_service] = lambda: token_service
    client = TestClient(application)

    admin_token = token_service.issue(1, Role.ADMIN)
    response = client.get(
        "/admin-check",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 200
    assert response.json() == {"role": "admin"}

    patient_token = token_service.issue(2, Role.PATIENT)
    forbidden = client.get(
        "/admin-check",
        headers={"Authorization": f"Bearer {patient_token}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    missing = client.get("/admin-check")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "INVALID_TOKEN"

    malformed = client.get(
        "/admin-check",
        headers={"Authorization": "Basic dXNlcjpwYXNz"},
    )
    assert malformed.status_code == 401
    assert malformed.json()["error"]["code"] == "INVALID_TOKEN"
