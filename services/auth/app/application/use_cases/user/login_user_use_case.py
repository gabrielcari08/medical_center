"""Caso de uso para el inicio de sesión de usuarios."""

from __future__ import annotations

from app.application.dtos.auth_dtos import LoginInput, LoginOutput
from app.domain.exceptions.auth_exceptions import InvalidCredentialsException
from app.domain.repositories.user_repository import UserRepository
from app.domain.services.password_hasher import PasswordHasher
from app.domain.services.token_service import TokenService
from app.infrastructure.services.argon2_password_hasher import DUMMY_PASSWORD_HASH

_INVALID_CREDENTIALS_MESSAGE = "Invalid email or password"


class LoginUserUseCase:
    """Valida credenciales y emite un token de acceso para la sesión."""

    def __init__(
        self,
        user_repository: UserRepository,
        password_hasher: PasswordHasher,
        token_service: TokenService,
    ) -> None:
        self._user_repository = user_repository
        self._password_hasher = password_hasher
        self._token_service = token_service

    def execute(self, data: LoginInput) -> LoginOutput:
        """Autentica al usuario con un error genérico ante cualquier fallo."""
        email = data.email.strip().lower()
        user = self._user_repository.get_by_email(email)
        if user is None:
            # Iguala el costo de verificación para no revelar si el email existe.
            self._password_hasher.verify(DUMMY_PASSWORD_HASH, data.password)
            raise InvalidCredentialsException(_INVALID_CREDENTIALS_MESSAGE)

        if not self._password_hasher.verify(user.password_hash, data.password):
            raise InvalidCredentialsException(_INVALID_CREDENTIALS_MESSAGE)

        token = self._token_service.issue(user.id, user.role)
        return LoginOutput(access_token=token)
