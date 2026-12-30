"""Pruebas unitarias de la API: health y manejadores uniformes de errores."""

from __future__ import annotations

import pytest
from app.application.dtos.user_dtos import RegisterUserInput
from app.domain.exceptions.auth_exceptions import (
    ForbiddenException,
    InvalidCredentialsException,
    InvalidTokenException,
    TokenExpiredException,
)
from app.domain.exceptions.user_exceptions import (
    DuplicateEmailException,
    LastAdminProtectionException,
    SelfRoleChangeException,
    UserNotFoundException,
)
from app.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _app_raising(exception: Exception) -> FastAPI:
    application = create_app()

    @application.get("/raise")
    def raise_error() -> None:
        raise exception

    return application


def _app_with_register_route() -> FastAPI:
    application = create_app()

    @application.post("/register")
    def register(payload: RegisterUserInput) -> dict[str, str]:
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
            DuplicateEmailException(),
            409,
            "EMAIL_ALREADY_EXISTS",
            "Email is already registered",
        ),
        (
            InvalidCredentialsException(),
            401,
            "INVALID_CREDENTIALS",
            "Invalid email or password",
        ),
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
            SelfRoleChangeException(),
            409,
            "SELF_ROLE_CHANGE_NOT_ALLOWED",
            "Administrators cannot change their own role",
        ),
        (
            LastAdminProtectionException(),
            409,
            "LAST_ADMIN_PROTECTED",
            "The last administrator cannot be demoted",
        ),
        (UserNotFoundException(), 404, "USER_NOT_FOUND", "User not found"),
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
    password_canary = "SecretCanary"
    role_canary = "admin-secret-canary"
    client = TestClient(_app_with_register_route())

    response = client.post(
        "/register",
        json={
            "email": "user@example.com",
            "password": password_canary,
            "role": role_canary,
        },
    )

    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert isinstance(error["message"], str)
    assert error["message"]

    details = error["details"]
    assert isinstance(details, list)
    details_by_field = {detail["field"]: detail for detail in details}
    assert set(details_by_field) == {"password", "role"}
    for detail in details:
        assert set(detail) == {"field", "type", "message"}
        assert all(isinstance(value, str) and value for value in detail.values())

    assert details_by_field["password"]["type"] == "value_error"
    assert "at least one number" in details_by_field["password"]["message"]
    assert details_by_field["role"]["type"] == "extra_forbidden"
    assert password_canary not in response.text
    assert role_canary not in response.text
    assert '"input"' not in response.text


def test_validation_error_includes_email_field_path() -> None:
    client = TestClient(_app_with_register_route())

    response = client.post(
        "/register",
        json={"email": "not-an-email", "password": "Password1"},
    )

    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert len(details) == 1
    assert details[0]["field"] == "email"
    assert details[0]["type"] == "value_error"
    assert "valid email address" in details[0]["message"]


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
