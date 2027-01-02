"""Manejadores uniformes de errores para la API de autenticación."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.exceptions.auth_exceptions import (
    ForbiddenException,
    InvalidCredentialsException,
    InvalidTokenException,
    TokenExpiredException,
)
from app.domain.exceptions.internal_exceptions import (
    InvalidInternalServiceTokenException,
)
from app.domain.exceptions.user_exceptions import (
    DuplicateEmailException,
    LastAdminProtectionException,
    SelfRoleChangeException,
    UserNotFoundException,
)

DomainErrorMapping = tuple[int, str, str]

DOMAIN_ERROR_MAPPINGS: dict[type[Exception], DomainErrorMapping] = {
    DuplicateEmailException: (409, "EMAIL_ALREADY_EXISTS", "Email is already registered"),
    InvalidCredentialsException: (401, "INVALID_CREDENTIALS", "Invalid email or password"),
    InvalidTokenException: (401, "INVALID_TOKEN", "Invalid or missing authentication token"),
    TokenExpiredException: (401, "TOKEN_EXPIRED", "Token has expired"),
    InvalidInternalServiceTokenException: (
        401,
        "INVALID_INTERNAL_TOKEN",
        "Invalid or missing internal service token",
    ),
    ForbiddenException: (403, "FORBIDDEN", "You do not have permission to perform this action"),
    SelfRoleChangeException: (
        409,
        "SELF_ROLE_CHANGE_NOT_ALLOWED",
        "Administrators cannot change their own role",
    ),
    LastAdminProtectionException: (
        409,
        "LAST_ADMIN_PROTECTED",
        "The last administrator cannot be demoted",
    ),
    UserNotFoundException: (404, "USER_NOT_FOUND", "User not found"),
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
