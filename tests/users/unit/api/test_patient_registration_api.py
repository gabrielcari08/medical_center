"""Pruebas API del registro de pacientes."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.users.app.domain.entities.patient import Patient, Role
from services.users.app.domain.exceptions.access_exceptions import TokenExpiredException
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.services.token_verifier import TokenPayload
from services.users.app.entrypoints.api.v1.dependencies import (
    get_account_directory,
    get_patient_repository,
    get_reference_generator,
    get_token_service,
)
from services.users.app.main import create_app
from tests.users.conftest import (
    DEFAULT_NOW,
    FakeAccountDirectory,
    FakeOpaqueReferenceGenerator,
    FakeTokenVerifier,
    InMemoryPatientRepository,
)

REGISTER_PATH = "/api/v1/users/patients"
EXPECTED_OUTPUT_KEYS = {
    "id",
    "firstName",
    "lastName",
    "dni",
    "dateOfBirth",
    "phone",
    "email",
    "address",
    "status",
    "linkedAccountRef",
    "createdAt",
    "updatedAt",
    "deactivatedAt",
}


def _valid_payload() -> dict[str, object]:
    return {
        "firstName": "Maria",
        "lastName": "Lopez",
        "dni": "0012345",
        "dateOfBirth": "1988-03-15",
        "phone": "5551234567",
        "email": "maria.lopez@example.com",
        "address": "Main Street 100",
    }


def _headers_for_role(
    token_verifier: FakeTokenVerifier,
    role: Role,
) -> dict[str, str]:
    token = f"registration-{role.value}-token"
    token_verifier.register(
        token,
        TokenPayload(
            account_id=700 + list(Role).index(role),
            role=role,
            expires_at=DEFAULT_NOW + timedelta(hours=1),
        ),
    )
    return {"Authorization": f"Bearer {token}"}


def _assert_error_envelope(
    response: object,
    *,
    status_code: int,
    code: str,
    message: str,
) -> None:
    assert response.status_code == status_code  # type: ignore[attr-defined]
    assert response.json() == {  # type: ignore[attr-defined]
        "error": {
            "code": code,
            "message": message,
            "details": [],
        }
    }


@pytest.fixture
def api_app(
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
) -> Iterator[FastAPI]:
    application = create_app()
    application.dependency_overrides[get_patient_repository] = lambda: (
        patient_repository
    )
    application.dependency_overrides[get_account_directory] = lambda: account_directory
    application.dependency_overrides[get_reference_generator] = lambda: (
        reference_generator
    )
    application.dependency_overrides[get_token_service] = lambda: token_verifier
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("role", "linked_account_id"),
    [(Role.ADMIN, None), (Role.RECEPTIONIST, 101)],
)
def test_register_patient_allowed_roles_return_201_patient_output(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
    role: Role,
    linked_account_id: int | None,
) -> None:
    payload = _valid_payload()
    if linked_account_id is not None:
        payload["linkedAccountId"] = linked_account_id
    headers = _headers_for_role(token_verifier, role)

    response = client.post(REGISTER_PATH, headers=headers, json=payload)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == EXPECTED_OUTPUT_KEYS
    assert body["id"] == 1
    assert body["firstName"] == "Maria"
    assert body["lastName"] == "Lopez"
    assert body["dni"] == "0012345"
    assert body["dateOfBirth"] == "1988-03-15"
    assert body["phone"] == "5551234567"
    assert body["email"] == "maria.lopez@example.com"
    assert body["address"] == "Main Street 100"
    assert body["status"] == "active"
    assert body["createdAt"].startswith("2026-01-01T12:00:00")
    assert body["updatedAt"] == body["createdAt"]
    assert body["deactivatedAt"] is None
    assert "linkedAccountId" not in response.text
    assert "linked_account_id" not in response.text

    stored = patient_repository.list_all(include_inactive=True)
    assert len(stored) == 1
    assert stored[0].id == 1
    assert stored[0].dni == "0012345"
    assert stored[0].status.value == "active"
    assert len(patient_repository.add_calls) == 1

    if linked_account_id is None:
        assert body["linkedAccountRef"] is None
        assert account_directory.lookup_calls == []
        assert reference_generator.calls == 0
        assert stored[0].linked_account_id is None
    else:
        assert body["linkedAccountRef"] == "opaque-ref-1"
        assert account_directory.lookup_calls == [[101]]
        assert reference_generator.calls == 1
        assert stored[0].linked_account_id == 101
        assert stored[0].linked_account_ref == "opaque-ref-1"


@pytest.mark.parametrize("role", [Role.DOCTOR, Role.PATIENT])
def test_register_patient_forbidden_for_doctor_and_patient(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
    role: Role,
) -> None:
    headers = _headers_for_role(token_verifier, role)

    response = client.post(REGISTER_PATH, headers=headers, json=_valid_payload())

    _assert_error_envelope(
        response,
        status_code=403,
        code="FORBIDDEN",
        message="You do not have permission to perform this action",
    )
    assert patient_repository.add_calls == []
    assert patient_repository.list_all(include_inactive=True) == []
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0


def test_register_patient_rejects_missing_and_invalid_tokens(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    token_verifier: FakeTokenVerifier,
) -> None:
    token_verifier.register_error("expired-token", TokenExpiredException())
    cases = [
        ({}, "INVALID_TOKEN"),
        ({"Authorization": "Basic dXNlcjpwYXNz"}, "INVALID_TOKEN"),
        ({"Authorization": "Bearer invalid-token"}, "INVALID_TOKEN"),
        ({"Authorization": "Bearer expired-token"}, "TOKEN_EXPIRED"),
    ]

    for headers, expected_code in cases:
        response = client.post(
            REGISTER_PATH,
            headers=headers,
            json=_valid_payload(),
        )

        assert response.status_code == 401
        assert response.json()["error"]["code"] == expected_code
        assert response.json()["error"]["details"] == []

    assert patient_repository.add_calls == []


def test_register_patient_unauthenticated_malformed_request_returns_sanitized_error(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
) -> None:
    response = client.post(
        REGISTER_PATH,
        headers={"Content-Type": "application/json"},
        content='{"firstName": "canary-secret"',
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["message"] == "Request validation failed"
    assert "canary-secret" not in response.text
    assert patient_repository.add_calls == []


def test_register_patient_duplicate_dni_returns_409_without_persisting(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    token_verifier: FakeTokenVerifier,
) -> None:
    existing = patient_repository.seed(
        Patient.create_new(
            first_name="Existing",
            last_name="Patient",
            dni="0012345",
            date_of_birth=date(1980, 1, 1),
            phone="5550000000",
            email="existing@example.com",
            address="Existing Street 1",
        )
    )
    before = patient_repository.list_all(include_inactive=True)
    headers = _headers_for_role(token_verifier, Role.ADMIN)

    response = client.post(
        REGISTER_PATH,
        headers=headers,
        json=_valid_payload(),
    )

    _assert_error_envelope(
        response,
        status_code=409,
        code="DUPLICATE_DNI",
        message="DNI is already registered",
    )
    assert patient_repository.add_calls == []
    assert patient_repository.list_all(include_inactive=True) == before
    assert existing.id is not None


def test_register_patient_account_already_linked_returns_409_without_persisting(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
) -> None:
    existing = patient_repository.seed(
        Patient.create_new(
            first_name="Existing",
            last_name="Patient",
            dni="7654321",
            date_of_birth=date(1980, 1, 1),
            phone="5550000000",
            email="existing@example.com",
            address="Existing Street 1",
            linked_account_id=101,
            linked_account_ref="existing-ref",
        )
    )
    before = patient_repository.list_all(include_inactive=True)
    payload = _valid_payload()
    payload["linkedAccountId"] = 101
    headers = _headers_for_role(token_verifier, Role.RECEPTIONIST)

    response = client.post(REGISTER_PATH, headers=headers, json=payload)

    _assert_error_envelope(
        response,
        status_code=409,
        code="ACCOUNT_ALREADY_LINKED",
        message="Account is already linked to another patient",
    )
    assert patient_repository.add_calls == []
    assert patient_repository.list_all(include_inactive=True) == before
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0
    assert existing.id is not None


@pytest.mark.parametrize(
    ("field", "value", "expected_field"),
    [
        ("unexpectedField", "extra-secret-canary", "unexpectedField"),
        ("dni", "dni-secret-canary", "dni"),
        ("phone", "phone-secret-canary", "phone"),
        ("email", "email-secret-canary", "email"),
        ("dateOfBirth", "date-secret-canary", "dateOfBirth"),
        ("dateOfBirth", "2999-01-01", "dateOfBirth"),
        ("linkedAccountId", 0, "linkedAccountId"),
        ("linkedAccountId", "", "linkedAccountId"),
        ("linkedAccountId", "linked-secret-canary", "linkedAccountId"),
    ],
)
def test_register_patient_validation_errors_are_sanitized_and_do_not_persist(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
    field: str,
    value: object,
    expected_field: str,
) -> None:
    payload: dict[str, object] = {
        "firstName": "firstName-secret-canary",
        "lastName": "lastName-secret-canary",
        "dni": "0012345",
        "dateOfBirth": "1988-03-15",
        "phone": "5551234567",
        "email": "email-secret-canary@example.com",
        "address": "address-secret-canary",
    }
    payload[field] = value
    headers = _headers_for_role(token_verifier, Role.ADMIN)

    response = client.post(REGISTER_PATH, headers=headers, json=payload)

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["message"] == "Request validation failed"
    details = error["details"]
    assert isinstance(details, list)
    assert details
    details_by_field = {detail["field"]: detail for detail in details}
    assert expected_field in details_by_field
    for detail in details:
        assert set(detail) == {"field", "type", "message"}
        assert all(isinstance(entry, str) and entry for entry in detail.values())

    submitted_values = [str(entry) for entry in payload.values() if entry]
    for submitted in submitted_values:
        assert submitted not in response.text
    assert '"input"' not in response.text

    assert patient_repository.add_calls == []
    assert patient_repository.list_all(include_inactive=True) == []
    assert account_directory.lookup_calls == []
    assert reference_generator.calls == 0


def test_register_patient_malformed_json_returns_sanitized_validation_error(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    token_verifier: FakeTokenVerifier,
) -> None:
    canary = "malformed-json-secret-canary"
    headers = {
        **_headers_for_role(token_verifier, Role.ADMIN),
        "Content-Type": "application/json",
    }

    response = client.post(
        REGISTER_PATH,
        headers=headers,
        content=f'{{"firstName": "{canary}"',
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["message"] == "Request validation failed"
    assert error["details"]
    for detail in error["details"]:
        assert set(detail) == {"field", "type", "message"}
        assert all(isinstance(entry, str) and entry for entry in detail.values())
    assert canary not in response.text
    assert patient_repository.add_calls == []


@pytest.mark.parametrize(
    "missing_field",
    [
        "firstName",
        "lastName",
        "dni",
        "dateOfBirth",
        "phone",
        "email",
        "address",
    ],
)
def test_register_patient_missing_required_fields_return_validation_error(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    token_verifier: FakeTokenVerifier,
    missing_field: str,
) -> None:
    payload = _valid_payload()
    payload.pop(missing_field)
    headers = _headers_for_role(token_verifier, Role.ADMIN)

    response = client.post(REGISTER_PATH, headers=headers, json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    details_by_field = {detail["field"]: detail for detail in error["details"]}
    assert missing_field in details_by_field
    for submitted in (str(value) for value in payload.values()):
        assert submitted not in response.text
    assert patient_repository.add_calls == []


@pytest.mark.parametrize("account_id", [102, 999])
def test_register_patient_invalid_account_link_returns_422_without_persisting(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
    account_id: int,
) -> None:
    payload = _valid_payload()
    payload["linkedAccountId"] = account_id
    headers = _headers_for_role(token_verifier, Role.ADMIN)

    response = client.post(REGISTER_PATH, headers=headers, json=payload)

    _assert_error_envelope(
        response,
        status_code=422,
        code="INVALID_ACCOUNT_LINK",
        message="Account cannot be linked as a patient",
    )
    assert patient_repository.add_calls == []
    assert patient_repository.list_all(include_inactive=True) == []
    assert account_directory.lookup_calls == [[account_id]]
    assert reference_generator.calls == 0


def test_register_patient_auth_outage_returns_503_without_persisting(
    client: TestClient,
    patient_repository: InMemoryPatientRepository,
    account_directory: FakeAccountDirectory,
    reference_generator: FakeOpaqueReferenceGenerator,
    token_verifier: FakeTokenVerifier,
) -> None:
    account_directory.lookup_error = AccountDirectoryUnavailableException()
    payload = _valid_payload()
    payload["linkedAccountId"] = 101
    headers = _headers_for_role(token_verifier, Role.ADMIN)

    response = client.post(REGISTER_PATH, headers=headers, json=payload)

    _assert_error_envelope(
        response,
        status_code=503,
        code="AUTH_SERVICE_UNAVAILABLE",
        message="Authentication service is unavailable",
    )
    assert patient_repository.add_calls == []
    assert patient_repository.list_all(include_inactive=True) == []
    assert account_directory.lookup_calls == [[101]]
    assert reference_generator.calls == 0
