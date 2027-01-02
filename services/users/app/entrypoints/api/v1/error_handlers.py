"""Manejadores uniformes de errores para la API del servicio de usuarios."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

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

DomainErrorMapping = tuple[int, str, str]

DOMAIN_ERROR_MAPPINGS: dict[type[Exception], DomainErrorMapping] = {
    InvalidTokenException: (
        401,
        "INVALID_TOKEN",
        "Invalid or missing authentication token",
    ),
    TokenExpiredException: (401, "TOKEN_EXPIRED", "Token has expired"),
    ForbiddenException: (
        403,
        "FORBIDDEN",
        "You do not have permission to perform this action",
    ),
    PatientNotLinkedException: (
        403,
        "PATIENT_NOT_LINKED",
        "Patient account is not linked to a patient record",
    ),
    PatientAccessRevokedException: (
        403,
        "PATIENT_NOT_LINKED",
        "Patient account is not linked to a patient record",
    ),
    InvalidInternalServiceTokenException: (
        401,
        "INVALID_INTERNAL_TOKEN",
        "Invalid or missing internal service token",
    ),
    PatientNotFoundException: (404, "PATIENT_NOT_FOUND", "Patient not found"),
    DuplicateDniException: (409, "DUPLICATE_DNI", "DNI is already registered"),
    AccountAlreadyLinkedException: (
        409,
        "ACCOUNT_ALREADY_LINKED",
        "Account is already linked to another patient",
    ),
    PatientInactiveException: (
        409,
        "PATIENT_INACTIVE",
        "Inactive patient cannot be modified",
    ),
    PatientAlreadyInactiveException: (
        409,
        "PATIENT_ALREADY_INACTIVE",
        "Patient is already inactive",
    ),
    PatientAlreadyActiveException: (
        409,
        "PATIENT_ALREADY_ACTIVE",
        "Patient is already active",
    ),
    LinkedAccountConflictException: (
        409,
        "LINKED_ACCOUNT_CONFLICT",
        "Linked account is reserved by another patient record",
    ),
    AccountNotEligibleException: (
        422,
        "INVALID_ACCOUNT_LINK",
        "Account cannot be linked as a patient",
    ),
    InvalidPatientDataException: (
        422,
        "INVALID_PATIENT_DATA",
        "Patient data violates domain constraints",
    ),
    AccountDirectoryUnavailableException: (
        503,
        "AUTH_SERVICE_UNAVAILABLE",
        "Authentication service is unavailable",
    ),
    AppointmentsDirectoryUnavailableException: (
        503,
        "APPOINTMENTS_SERVICE_UNAVAILABLE",
        "Appointments service is unavailable",
    ),
}

_LOCATION_PREFIXES = {"body", "path", "query", "header", "cookie"}


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": [] if details is None else details,
            }
        },
    )


def _field_path(location: Sequence[object]) -> str:
    parts = [str(part) for part in location]
    if parts and parts[0] in _LOCATION_PREFIXES:
        parts = parts[1:]
    return ".".join(parts) if parts else "body"


def _validation_details(exc: RequestValidationError) -> list[dict[str, str]]:
    return [
        {
            "field": _field_path(error.get("loc", ())),
            "type": str(error.get("type", "value_error")),
            "message": str(error.get("msg", "Invalid value")),
        }
        for error in exc.errors()
    ]


async def _handle_domain_exception(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    status_code, code, message = DOMAIN_ERROR_MAPPINGS[type(exc)]
    return _error_response(status_code, code, message)


async def _handle_validation_exception(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return _error_response(
        422,
        "VALIDATION_ERROR",
        "Request validation failed",
        _validation_details(exc),
    )


async def _handle_unexpected_exception(
    _request: Request,
    _exc: Exception,
) -> JSONResponse:
    return _error_response(500, "INTERNAL_ERROR", "Internal server error")


def register_error_handlers(app: FastAPI) -> None:
    """Registra los manejadores uniformes de errores en la aplicación."""
    for exception_type in DOMAIN_ERROR_MAPPINGS:
        app.add_exception_handler(exception_type, _handle_domain_exception)
    app.add_exception_handler(RequestValidationError, _handle_validation_exception)
    app.add_exception_handler(Exception, _handle_unexpected_exception)
