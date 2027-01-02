"""Pruebas unitarias de dependencias de FastAPI y guardias de acceso."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

from services.users.app.application.use_cases.patient.change_patient_dni_use_case import (
    ChangePatientDniUseCase,
)
from services.users.app.application.use_cases.patient.deactivate_patient_use_case import (
    DeactivatePatientUseCase,
)
from services.users.app.application.use_cases.patient.get_own_appointments_use_case import (
    GetOwnAppointmentsUseCase,
)
from services.users.app.application.use_cases.patient.get_own_patient_use_case import (
    GetOwnPatientUseCase,
)
from services.users.app.application.use_cases.patient.get_patient_appointments_use_case import (
    GetPatientAppointmentsUseCase,
)
from services.users.app.application.use_cases.patient.get_patient_eligibility_use_case import (
    GetPatientEligibilityUseCase,
)
from services.users.app.application.use_cases.patient.get_patient_use_case import (
    GetPatientUseCase,
)
from services.users.app.application.use_cases.patient.link_account_use_case import (
    LinkAccountUseCase,
)
from services.users.app.application.use_cases.patient.list_patients_use_case import (
    ListPatientsUseCase,
)
from services.users.app.application.use_cases.patient.reactivate_patient_use_case import (
    ReactivatePatientUseCase,
)
from services.users.app.application.use_cases.patient.reconcile_account_links_use_case import (
    ReconcileAccountLinksUseCase,
)
from services.users.app.application.use_cases.patient.register_patient_use_case import (
    RegisterPatientUseCase,
)
from services.users.app.application.use_cases.patient.search_patients_use_case import (
    SearchPatientsUseCase,
)
from services.users.app.application.use_cases.patient.unlink_account_use_case import (
    UnlinkAccountUseCase,
)
from services.users.app.application.use_cases.patient.update_patient_use_case import (
    UpdatePatientUseCase,
)
from services.users.app.config import Settings
from services.users.app.domain.entities.patient import Role
from services.users.app.domain.exceptions.access_exceptions import (
    ForbiddenException,
    InvalidInternalServiceTokenException,
    InvalidTokenException,
    TokenExpiredException,
)
from services.users.app.domain.services.token_verifier import TokenPayload
from services.users.app.entrypoints.api.v1 import dependencies
from services.users.app.infrastructure.repositories.postgres_patient_repository import (
    PostgresPatientRepository,
)
from services.users.app.infrastructure.services.httpx_account_directory import (
    HttpxAccountDirectory,
)
from services.users.app.infrastructure.services.httpx_appointments_directory import (
    HttpxAppointmentsDirectory,
)
from services.users.app.infrastructure.services.jwt_token_service import JwtTokenService
from services.users.app.infrastructure.services.secrets_reference_generator import (
    SecretsReferenceGenerator,
)
from services.users.app.infrastructure.services.system_clock import SystemClock
from services.users.app.main import create_app
from tests.users.conftest import (
    FakeAccountDirectory,
    FakeAppointmentsDirectory,
    FakeOpaqueReferenceGenerator,
    FakeTokenVerifier,
    FixedClock,
    InMemoryPatientRepository,
)

SECRET_JWT = "dependency-test-jwt-secret-with-at-least-32-characters"
INTERNAL_TOKEN = "dependency-test-internal-service-token-with-at-least-32-characters"
INTERNAL_HEADER = "X-Internal-Service-Token"


def _make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "db_user": "users_service",
        "db_password": "users-db-password",
        "jwt_secret": SECRET_JWT,
        "internal_service_token": INTERNAL_TOKEN,
    }
    values.update(overrides)
    return Settings(**values)


def _payload(role: Role, account_id: int = 1) -> TokenPayload:
    return TokenPayload(
        account_id=account_id,
        role=role,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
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


def _build_guard_app() -> FastAPI:
    application = create_app()

    @application.get("/guarded/admin")
    def admin_route(
        payload: Annotated[TokenPayload, Depends(dependencies.require_admin)],
    ) -> dict[str, object]:
        return {"accountId": payload.account_id, "role": payload.role.value}

    @application.get("/guarded/staff")
    def staff_route(
        payload: Annotated[TokenPayload, Depends(dependencies.require_staff)],
    ) -> dict[str, object]:
        return {"accountId": payload.account_id, "role": payload.role.value}

    @application.get("/guarded/mutation-staff")
    def mutation_staff_route(
        payload: Annotated[
            TokenPayload,
            Depends(dependencies.require_mutation_staff),
        ],
    ) -> dict[str, object]:
        return {"accountId": payload.account_id, "role": payload.role.value}

    @application.get("/guarded/patient")
    def patient_route(
        payload: Annotated[TokenPayload, Depends(dependencies.require_patient)],
    ) -> dict[str, object]:
        return {"accountId": payload.account_id, "role": payload.role.value}

    return application


def _guard_client(verifier: FakeTokenVerifier) -> TestClient:
    application = _build_guard_app()
    application.dependency_overrides[dependencies.get_token_service] = lambda: verifier
    return TestClient(application)


def test_get_settings_loads_users_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("USERS_DB_USER", "env_user")
    monkeypatch.setenv("USERS_DB_PASSWORD", "env-password")
    monkeypatch.setenv("USERS_DB_HOST", "db.internal")
    monkeypatch.setenv("USERS_DB_PORT", "6543")
    monkeypatch.setenv("AUTH_JWT_SECRET", SECRET_JWT)
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", INTERNAL_TOKEN)

    settings = dependencies.get_settings()

    assert settings.db_user == "env_user"
    assert settings.db_password.get_secret_value() == "env-password"
    assert settings.db_host == "db.internal"
    assert settings.db_port == 6543
    assert settings.jwt_secret.get_secret_value() == SECRET_JWT
    assert settings.internal_service_token.get_secret_value() == INTERNAL_TOKEN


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
    _install_fake_database(monkeypatch, events)

    generator = dependencies.get_db_session(_make_settings())
    assert next(generator) is not None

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
    settings = _make_settings(appointments_base_url="https://appointments.example/")
    fake_session = object()

    repository = dependencies.get_patient_repository(fake_session)  # type: ignore[arg-type]
    token_verifier = dependencies.get_token_service(settings)
    account_directory = dependencies.get_account_directory(settings)
    appointments_directory = dependencies.get_appointments_directory(settings)
    reference_generator = dependencies.get_reference_generator()
    clock = dependencies.get_clock()

    assert isinstance(repository, PostgresPatientRepository)
    assert repository._session is fake_session
    assert isinstance(token_verifier, JwtTokenService)
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": "17",
            "role": "doctor",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        SECRET_JWT,
        algorithm="HS256",
    )
    payload = token_verifier.verify(token)
    assert payload.account_id == 17
    assert payload.role is Role.DOCTOR
    assert isinstance(account_directory, HttpxAccountDirectory)
    assert account_directory._endpoint == (
        "http://auth:8001/api/v1/auth/internal/accounts/lookup"
    )
    assert account_directory._timeout_seconds == settings.auth_timeout_seconds
    assert isinstance(appointments_directory, HttpxAppointmentsDirectory)
    assert appointments_directory._base_url == "https://appointments.example"
    assert (
        appointments_directory._timeout_seconds
        == settings.appointments_timeout_seconds
    )
    assert isinstance(reference_generator, SecretsReferenceGenerator)
    assert isinstance(reference_generator.generate(), str)
    assert isinstance(clock, SystemClock)
    assert clock.now().tzinfo is UTC


def test_appointments_directory_provider_accepts_missing_base_url() -> None:
    settings = _make_settings()
    appointments_directory = dependencies.get_appointments_directory(settings)

    assert isinstance(appointments_directory, HttpxAppointmentsDirectory)
    assert appointments_directory._base_url is None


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
    verifier = FakeTokenVerifier()

    with pytest.raises(InvalidTokenException):
        dependencies.get_current_token_payload(credentials, verifier)

    assert verifier.verify_calls == []


def test_get_current_token_payload_delegates_invalid_and_expired_errors() -> None:
    verifier = FakeTokenVerifier()
    verifier.register_error("invalid-token", InvalidTokenException())
    verifier.register_error("expired-token", TokenExpiredException())

    with pytest.raises(InvalidTokenException):
        dependencies.get_current_token_payload(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials="invalid-token"),
            verifier,
        )
    with pytest.raises(TokenExpiredException):
        dependencies.get_current_token_payload(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials="expired-token"),
            verifier,
        )

    assert verifier.verify_calls == ["invalid-token", "expired-token"]


def test_get_current_token_payload_returns_payload_from_valid_bearer_token() -> None:
    expected = _payload(Role.DOCTOR, account_id=42)
    verifier = FakeTokenVerifier({"valid-token": expected})
    credentials = HTTPAuthorizationCredentials(
        scheme="bearer",
        credentials="valid-token",
    )

    payload = dependencies.get_current_token_payload(credentials, verifier)

    assert payload is expected
    assert verifier.verify_calls == ["valid-token"]


@pytest.mark.parametrize(
    ("guard", "allowed_roles"),
    [
        (dependencies.require_admin, frozenset({Role.ADMIN})),
        (
            dependencies.require_staff,
            frozenset({Role.ADMIN, Role.RECEPTIONIST, Role.DOCTOR}),
        ),
        (
            dependencies.require_mutation_staff,
            frozenset({Role.ADMIN, Role.RECEPTIONIST}),
        ),
        (dependencies.require_patient, frozenset({Role.PATIENT})),
    ],
)
def test_role_guards_enforce_allowed_roles(
    guard: object,
    allowed_roles: frozenset[Role],
) -> None:
    for role in Role:
        payload = _payload(role)
        if role in allowed_roles:
            assert guard(payload) is payload  # type: ignore[operator]
        else:
            with pytest.raises(ForbiddenException):
                guard(payload)  # type: ignore[operator]


def test_guarded_routes_return_401_before_role_checks() -> None:
    verifier = FakeTokenVerifier()
    verifier.register_error("invalid-token", InvalidTokenException())
    verifier.register_error("expired-token", TokenExpiredException())
    client = _guard_client(verifier)

    cases = [
        (None, "INVALID_TOKEN"),
        ({"Authorization": "Basic dXNlcjpwYXNz"}, "INVALID_TOKEN"),
        ({"Authorization": "Bearer invalid-token"}, "INVALID_TOKEN"),
        ({"Authorization": "Bearer expired-token"}, "TOKEN_EXPIRED"),
    ]
    for headers, expected_code in cases:
        response = client.get("/guarded/admin", headers=headers)

        assert response.status_code == 401
        assert response.json()["error"]["code"] == expected_code
        assert response.json()["error"]["details"] == []


@pytest.mark.parametrize(
    ("path", "allowed_roles"),
    [
        ("/guarded/admin", frozenset({Role.ADMIN})),
        (
            "/guarded/staff",
            frozenset({Role.ADMIN, Role.RECEPTIONIST, Role.DOCTOR}),
        ),
        (
            "/guarded/mutation-staff",
            frozenset({Role.ADMIN, Role.RECEPTIONIST}),
        ),
        ("/guarded/patient", frozenset({Role.PATIENT})),
    ],
)
def test_role_guards_return_200_or_403_by_role(
    path: str,
    allowed_roles: frozenset[Role],
) -> None:
    verifier = FakeTokenVerifier()
    client = _guard_client(verifier)

    for index, role in enumerate(Role):
        token = f"valid-{role.value}"
        account_id = 10 + index
        verifier.register(token, _payload(role, account_id=account_id))
        response = client.get(
            path,
            headers={"Authorization": f"Bearer {token}"},
        )

        if role in allowed_roles:
            assert response.status_code == 200
            assert response.json() == {
                "accountId": account_id,
                "role": role.value,
            }
        else:
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "FORBIDDEN"
            assert response.json()["error"]["details"] == []


def test_internal_token_route_accepts_valid_token_and_rejects_invalid_inputs() -> None:
    settings = _make_settings()
    application = create_app()

    @application.post("/internal-check")
    def internal_check(
        _token: Annotated[None, Depends(dependencies.require_internal_service_token)],
    ) -> dict[str, str]:
        return {"status": "ok"}

    application.dependency_overrides[dependencies.get_settings] = lambda: settings
    client = TestClient(application)

    valid = client.post(
        "/internal-check",
        headers={INTERNAL_HEADER: INTERNAL_TOKEN},
    )
    assert valid.status_code == 200
    assert valid.json() == {"status": "ok"}

    now = datetime.now(UTC)
    user_jwt = jwt.encode(
        {
            "sub": "5",
            "role": "admin",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        SECRET_JWT,
        algorithm="HS256",
    )
    invalid_cases = [
        {},
        {INTERNAL_HEADER: ""},
        {INTERNAL_HEADER: "wrong-internal-token-with-at-least-32-characters"},
        {"Authorization": f"Bearer {user_jwt}"},
        {INTERNAL_HEADER: user_jwt},
    ]
    for headers in invalid_cases:
        response = client.post("/internal-check", headers=headers)

        assert response.status_code == 401
        assert response.json() == {
            "error": {
                "code": "INVALID_INTERNAL_TOKEN",
                "message": "Invalid or missing internal service token",
                "details": [],
            }
        }
        assert INTERNAL_TOKEN not in response.text
        assert user_jwt not in response.text


def test_require_internal_service_token_directly_rejects_invalid_values() -> None:
    settings = _make_settings()

    assert dependencies.require_internal_service_token(INTERNAL_TOKEN, settings) is None
    for header_token in (None, "", "wrong-token"):
        with pytest.raises(InvalidInternalServiceTokenException):
            dependencies.require_internal_service_token(header_token, settings)


def test_use_case_providers_return_concrete_use_cases_with_injected_fakes() -> None:
    patient_repository = InMemoryPatientRepository()
    account_directory = FakeAccountDirectory()
    appointments_directory = FakeAppointmentsDirectory()
    reference_generator = FakeOpaqueReferenceGenerator()
    clock = FixedClock()
    settings = _make_settings(reconciliation_batch_size=37)

    register_patient = dependencies.get_register_patient_use_case(
        patient_repository,
        account_directory,
        reference_generator,
    )
    assert isinstance(register_patient, RegisterPatientUseCase)
    assert register_patient._patient_repository is patient_repository
    assert register_patient._account_directory is account_directory
    assert register_patient._reference_generator is reference_generator

    get_patient = dependencies.get_patient_use_case(patient_repository)
    assert isinstance(get_patient, GetPatientUseCase)
    assert get_patient._patient_repository is patient_repository

    get_own_patient = dependencies.get_own_patient_use_case(
        patient_repository,
        account_directory,
    )
    assert isinstance(get_own_patient, GetOwnPatientUseCase)
    assert get_own_patient._patient_repository is patient_repository
    assert get_own_patient._account_directory is account_directory

    search_patients = dependencies.get_search_patients_use_case(patient_repository)
    assert isinstance(search_patients, SearchPatientsUseCase)
    assert search_patients._patient_repository is patient_repository

    list_patients = dependencies.get_list_patients_use_case(patient_repository)
    assert isinstance(list_patients, ListPatientsUseCase)
    assert list_patients._patient_repository is patient_repository
    assert list_patients.execute(include_inactive=False) == []

    update_patient = dependencies.get_update_patient_use_case(
        patient_repository,
        clock,
    )
    assert isinstance(update_patient, UpdatePatientUseCase)
    assert update_patient._patient_repository is patient_repository
    assert update_patient._clock is clock

    change_dni = dependencies.get_change_patient_dni_use_case(
        patient_repository,
        clock,
    )
    assert isinstance(change_dni, ChangePatientDniUseCase)
    assert change_dni._patient_repository is patient_repository
    assert change_dni._clock is clock

    deactivate_patient = dependencies.get_deactivate_patient_use_case(
        patient_repository,
        clock,
    )
    assert isinstance(deactivate_patient, DeactivatePatientUseCase)
    assert deactivate_patient._patient_repository is patient_repository
    assert deactivate_patient._clock is clock

    reactivate_patient = dependencies.get_reactivate_patient_use_case(
        patient_repository,
        clock,
    )
    assert isinstance(reactivate_patient, ReactivatePatientUseCase)
    assert reactivate_patient._patient_repository is patient_repository
    assert reactivate_patient._clock is clock

    link_account = dependencies.get_link_account_use_case(
        patient_repository,
        account_directory,
        reference_generator,
        clock,
    )
    assert isinstance(link_account, LinkAccountUseCase)
    assert link_account._patient_repository is patient_repository
    assert link_account._account_directory is account_directory
    assert link_account._reference_generator is reference_generator
    assert link_account._clock is clock

    unlink_account = dependencies.get_unlink_account_use_case(
        patient_repository,
        clock,
    )
    assert isinstance(unlink_account, UnlinkAccountUseCase)
    assert unlink_account._patient_repository is patient_repository
    assert unlink_account._clock is clock

    patient_appointments = dependencies.get_patient_appointments_use_case(
        patient_repository,
        appointments_directory,
    )
    assert isinstance(patient_appointments, GetPatientAppointmentsUseCase)
    assert patient_appointments._patient_repository is patient_repository
    assert patient_appointments._appointments_directory is appointments_directory

    own_appointments = dependencies.get_own_appointments_use_case(
        patient_repository,
        account_directory,
        appointments_directory,
    )
    assert isinstance(own_appointments, GetOwnAppointmentsUseCase)
    assert own_appointments._patient_repository is patient_repository
    assert own_appointments._account_directory is account_directory
    assert own_appointments._appointments_directory is appointments_directory

    eligibility = dependencies.get_patient_eligibility_use_case(patient_repository)
    assert isinstance(eligibility, GetPatientEligibilityUseCase)
    assert eligibility._patient_repository is patient_repository

    reconcile = dependencies.get_reconcile_account_links_use_case(
        patient_repository,
        account_directory,
        clock,
        settings,
    )
    assert isinstance(reconcile, ReconcileAccountLinksUseCase)
    assert reconcile._patient_repository is patient_repository
    assert reconcile._account_directory is account_directory
    assert reconcile._clock is clock
    assert reconcile._batch_size == 37
