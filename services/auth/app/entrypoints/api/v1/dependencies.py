"""Dependencias de FastAPI para autenticación, base de datos y casos de uso."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.application.use_cases.user import (
    AssignRoleUseCase,
    BootstrapAdminUseCase,
    GetProfileUseCase,
    ListUsersUseCase,
    LoginUserUseCase,
    LogoutUseCase,
    LookupAccountsUseCase,
    RegisterUserUseCase,
)
from app.config import Settings
from app.domain.entities.user import Role
from app.domain.exceptions.auth_exceptions import ForbiddenException, InvalidTokenException
from app.domain.exceptions.internal_exceptions import (
    InvalidInternalServiceTokenException,
)
from app.domain.repositories.user_repository import UserRepository
from app.domain.services.password_hasher import PasswordHasher
from app.domain.services.token_service import TokenPayload, TokenService
from app.infrastructure.db.session import create_engine_and_session_factory
from app.infrastructure.repositories.postgres_user_repository import PostgresUserRepository
from app.infrastructure.services.argon2_password_hasher import Argon2PasswordHasher
from app.infrastructure.services.jwt_token_service import JwtTokenService

bearer_scheme = HTTPBearer(auto_error=False)


def get_settings() -> Settings:
    """Carga la configuraci��n del servicio desde el entorno."""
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


def get_user_repository(
    session: Annotated[Session, Depends(get_db_session)],
) -> UserRepository:
    """Construye el repositorio PostgreSQL ligado a la sesión de la petición."""
    return PostgresUserRepository(session)


def get_password_hasher() -> PasswordHasher:
    """Construye el servicio de hash Argon2id."""
    return Argon2PasswordHasher()


def get_token_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenService:
    """Construye el servicio JWT configurado con el secreto del entorno."""
    return JwtTokenService(secret=settings.jwt_secret.get_secret_value())


def get_current_token_payload(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    token_service: Annotated[TokenService, Depends(get_token_service)],
) -> TokenPayload:
    """Valida las credenciales Bearer y devuelve el contenido del token."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise InvalidTokenException
    return token_service.verify(credentials.credentials)


def require_admin(
    payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
) -> TokenPayload:
    """Autoriza ǧnicamente cuando el rol del token es administrador."""
    if payload.role is not Role.ADMIN:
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


def get_register_user_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> RegisterUserUseCase:
    """Proveedor del caso de uso de registro público."""
    return RegisterUserUseCase(user_repository, password_hasher)


def get_login_user_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
    token_service: Annotated[TokenService, Depends(get_token_service)],
) -> LoginUserUseCase:
    """Proveedor del caso de uso de inicio de sesión."""
    return LoginUserUseCase(user_repository, password_hasher, token_service)


def get_profile_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
) -> GetProfileUseCase:
    """Proveedor del caso de uso de consulta del perfil autenticado."""
    return GetProfileUseCase(user_repository)


def get_logout_use_case() -> LogoutUseCase:
    """Proveedor del caso de uso de cierre de sesión sin estado."""
    return LogoutUseCase()


def get_list_users_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
) -> ListUsersUseCase:
    """Proveedor del caso de uso de listado administrativo de usuarios."""
    return ListUsersUseCase(user_repository)


def get_assign_role_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
) -> AssignRoleUseCase:
    """Proveedor del caso de uso de asignación administrativa de roles."""
    return AssignRoleUseCase(user_repository)


def get_bootstrap_admin_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> BootstrapAdminUseCase:
    """Proveedor del caso de uso de provisi��n del administrador inicial."""
    return BootstrapAdminUseCase(user_repository, password_hasher)


def get_lookup_accounts_use_case(
    user_repository: Annotated[UserRepository, Depends(get_user_repository)],
) -> LookupAccountsUseCase:
    """Proveedor del caso de uso de consulta interna de cuentas."""
    return LookupAccountsUseCase(user_repository)
