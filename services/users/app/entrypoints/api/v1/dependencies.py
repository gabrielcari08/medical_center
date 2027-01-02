"""Dependencias de FastAPI para configuración, base de datos y acceso."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from services.users.app.config import Settings
from services.users.app.domain.entities.patient import Role
from services.users.app.domain.exceptions.access_exceptions import (
    ForbiddenException,
    InvalidInternalServiceTokenException,
    InvalidTokenException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.account_directory import AccountDirectory
from services.users.app.domain.services.appointments_directory import (
    AppointmentsDirectory,
)
from services.users.app.domain.services.clock import Clock
from services.users.app.domain.services.reference_generator import (
    OpaqueReferenceGenerator,
)
from services.users.app.domain.services.token_verifier import (
    TokenPayload,
    TokenVerifier,
)
from services.users.app.infrastructure.db.session import (
    create_engine_and_session_factory,
)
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

bearer_scheme = HTTPBearer(auto_error=False)

_STAFF_ROLES = frozenset({Role.ADMIN, Role.RECEPTIONIST, Role.DOCTOR})
_MUTATION_STAFF_ROLES = frozenset({Role.ADMIN, Role.RECEPTIONIST})


def get_settings() -> Settings:
    """Carga la configuración del servicio desde el entorno."""
    return Settings()


_settings_dependency = Depends(get_settings)


def get_db_session(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Iterator[Session]:
    """Abre una sesión por petición y gestiona su transacción y cierre."""
    engine, session_factory = create_engine_and_session_factory(settings)
    session = session_factory()
    try:
        session.begin()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
    finally:
        session.close()
        dispose = getattr(engine, "dispose", None)
        if callable(dispose):
            dispose()


def get_patient_repository(
    session: Annotated[Session, Depends(get_db_session)],
) -> PatientRepository:
    """Construye el repositorio PostgreSQL ligado a la sesión de la petición."""
    return PostgresPatientRepository(session)


def get_token_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenVerifier:
    """Construye el verificador JWT configurado con el secreto compartido."""
    return JwtTokenService(secret=settings.jwt_secret.get_secret_value())


def get_current_token_payload(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    token_verifier: Annotated[TokenVerifier, Depends(get_token_service)],
) -> TokenPayload:
    """Valida las credenciales Bearer y devuelve el contenido del token."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise InvalidTokenException
    return token_verifier.verify(credentials.credentials)


def require_admin(
    payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
) -> TokenPayload:
    """Autoriza únicamente cuando el rol del token es administrador."""
    if payload.role is not Role.ADMIN:
        raise ForbiddenException
    return payload


def require_staff(
    payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
) -> TokenPayload:
    """Autoriza al personal administrativo, recepcionista y médico."""
    if payload.role not in _STAFF_ROLES:
        raise ForbiddenException
    return payload


def require_mutation_staff(
    payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
) -> TokenPayload:
    """Autoriza solo a administradores y recepcionistas para mutaciones."""
    if payload.role not in _MUTATION_STAFF_ROLES:
        raise ForbiddenException
    return payload


def require_patient(
    payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
) -> TokenPayload:
    """Autoriza únicamente al rol paciente sin resolver vínculos."""
    if payload.role is not Role.PATIENT:
        raise ForbiddenException
    return payload


def require_internal_service_token(
    header_token: Annotated[
        str | None,
        Header(alias="X-Internal-Service-Token"),
    ] = None,
    settings: Settings = _settings_dependency,
) -> None:
    """Valida el token compartido de servicios internos sin aceptar JWT de usuario."""
    if not header_token:
        raise InvalidInternalServiceTokenException

    expected_token = settings.internal_service_token.get_secret_value()
    if not hmac.compare_digest(
        header_token.encode("utf-8"),
        expected_token.encode("utf-8"),
    ):
        raise InvalidInternalServiceTokenException


def get_account_directory(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AccountDirectory:
    """Construye el cliente del directorio interno de cuentas de auth."""
    return HttpxAccountDirectory(
        base_url=settings.auth_base_url,
        service_token=settings.internal_service_token.get_secret_value(),
        timeout_seconds=settings.auth_timeout_seconds,
    )


def get_appointments_directory(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AppointmentsDirectory:
    """Construye el cliente del directorio interno de citas."""
    return HttpxAppointmentsDirectory(
        base_url=settings.appointments_base_url,
        service_token=settings.internal_service_token.get_secret_value(),
        timeout_seconds=settings.appointments_timeout_seconds,
    )


def get_reference_generator() -> OpaqueReferenceGenerator:
    """Construye el generador de referencias opacas seguras."""
    return SecretsReferenceGenerator()


def get_clock() -> Clock:
    """Construye el reloj del sistema basado en UTC."""
    return SystemClock()
