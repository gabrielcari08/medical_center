"""Pruebas unitarias de la API: health y manejadores uniformes de errores."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.users.app.application.dtos.patient_dtos import RegisterPatientInput
from services.users.app.domain.exceptions.access_exceptions import (
    ForbiddenException,
    InvalidInternalServiceTokenException,
    InvalidTokenException,
    TokenExpiredException,
)
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
    AppointmentsDirectoryUnavailableException,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    AccountNotEligibleException,
    DuplicateDniException,
    InvalidPatientDataException,
    LinkedAccountConflictException,
    PatientAccessRevokedException,
    PatientAlreadyActiveException,
    PatientAlreadyInactiveException,
    PatientInactiveException,
    PatientNotFoundException,
    PatientNotLinkedException,
)
from services.users.app.main import create_app


def _app_raising(exception: Exception) -> FastAPI:
    application = create_app()

    @application.get("/raise")
    def raise_error() -> None:
        raise exception

    return application


def _app_with_register_route() -> FastAPI:
    application = create_app()

    @application.post("/register")
    def register(payload: RegisterPatientInput) -> dict[str, str]:
        return {"email": payload.email}

    return application


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_code", "expected_message"),
    [
        (
            InvalidTokenException(),
            401,
            "INVALID_TOKEN",
            "Invalid or missing authentication token",
        ),
        (TokenExpiredException(), 401, "TOKEN_EXPIRED", "Token has expired"),
        (
            ForbiddenException(),
            403,
            "FORBIDDEN",
            "You do not have permission to perform this action",
        ),
        (
            PatientNotLinkedException(),
            403,
            "PATIENT_NOT_LINKED",
            "Patient account is not linked to a patient record",
        ),
        (
            PatientAccessRevokedException(),
            403,
            "PATIENT_NOT_LINKED",
            "Patient account is not linked to a patient record",
        ),
        (
            InvalidInternalServiceTokenException(),
            401,
            "INVALID_INTERNAL_TOKEN",
            "Invalid or missing internal service token",
        ),
        (
            PatientNotFoundException(),
            404,
            "PATIENT_NOT_FOUND",
            "Patient not found",
        ),
        (
            DuplicateDniException(),
            409,
            "DUPLICATE_DNI",
            "DNI is already registered",
        ),
        (
            AccountAlreadyLinkedException(),
            409,
            "ACCOUNT_ALREADY_LINKED",
            "Account is already linked to another patient",
        ),
        (
            PatientInactiveException(),
            409,
            "PATIENT_INACTIVE",
            "Inactive patient cannot be modified",
        ),
        (
            PatientAlreadyInactiveException(),
            409,
            "PATIENT_ALREADY_INACTIVE",
            "Patient is already inactive",
        ),
        (
            PatientAlreadyActiveException(),
            409,
            "PATIENT_ALREADY_ACTIVE",
            "Patient is already active",
        ),
        (
            LinkedAccountConflictException(),
            409,
            "LINKED_ACCOUNT_CONFLICT",
            "Linked account is reserved by another patient record",
        ),
        (
            AccountNotEligibleException(),
            422,
            "INVALID_ACCOUNT_LINK",
            "Account cannot be linked as a patient",
        ),
        (
            InvalidPatientDataException(),
            422,
            "INVALID_PATIENT_DATA",
            "Patient data violates domain constraints",
        ),
        (
            AccountDirectoryUnavailableException(),
            503,
            "AUTH_SERVICE_UNAVAILABLE",
            "Authentication service is unavailable",
        ),
        (
            AppointmentsDirectoryUnavailableException(),
            503,
            "APPOINTMENTS_SERVICE_UNAVAILABLE",
            "Appointments service is unavailable",
        ),
    ],
)
def test_domain_exception_maps_to_uniform_error_envelope(
    exception: Exception,
    expected_status: int,
    expected_code: str,
    expected_message: str,
) -> None:
    client = TestClient(_app_raising(exception))

    response = client.get("/raise")

    assert response.status_code == expected_status
    assert response.json() == {
        "error": {
            "code": expected_code,
            "message": expected_message,
            "details": [],
        }
    }


def test_validation_error_returns_sanitized_details_without_submitted_values() -> None:
    canaries = {
        "firstName": "firstName-secret-canary",
        "lastName": "lastName-secret-canary",
        "dni": "dni-secret-canary",
        "dateOfBirth": "date-secret-canary",
        "phone": "phone-secret-canary",
        "email": "email-secret-canary",
        "address": "address-secret-canary",
        "unknownField": "extra-secret-canary",
    }
    client = TestClient(_app_with_register_route())

    response = client.post(
        "/register",
        json={
            "firstName": canaries["firstName"],
            "lastName": canaries["lastName"],
            "dni": canaries["dni"],
            "dateOfBirth": canaries["dateOfBirth"],
            "phone": canaries["phone"],
            "email": canaries["email"],
            "address": canaries["address"],
            "unknownField": canaries["unknownField"],
        },
    )

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["message"] == "Request validation failed"

    details = error["details"]
    assert isinstance(details, list)
    details_by_field = {detail["field"]: detail for detail in details}
    assert {"dni", "dateOfBirth", "phone", "email", "unknownField"} <= set(
        details_by_field
    )
    for detail in details:
        assert set(detail) == {"field", "type", "message"}
        assert all(isinstance(value, str) and value for value in detail.values())
    assert details_by_field["unknownField"]["type"] == "extra_forbidden"

    for canary in canaries.values():
        assert canary not in response.text
    assert '"input"' not in response.text


def test_validation_error_strips_path_and_query_locations() -> None:
    application = create_app()

    @application.get("/items/{item_id}")
    def get_item(item_id: int, limit: int) -> dict[str, int]:
        return {"item_id": item_id, "limit": limit}

    query_canary = "limit-secret-canary"
    client = TestClient(application)

    response = client.get(f"/items/not-an-integer?limit={query_canary}")

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    details_by_field = {detail["field"]: detail for detail in error["details"]}
    assert set(details_by_field) == {"item_id", "limit"}
    assert query_canary not in response.text


def test_unhandled_exception_returns_generic_500_without_secrets() -> None:
    secret_canary = "database-password-canary"
    application = create_app()

    @application.get("/boom")
    def boom() -> None:
        raise RuntimeError(f"query failed with secret {secret_canary}")

    client = TestClient(application, raise_server_exceptions=False)

    response = client.get("/boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "Internal server error",
            "details": [],
        }
    }
    assert secret_canary not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text
