"""Endpoints públicos de registro e inicio de sesión."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.application.dtos.auth_dtos import LoginInput, LoginOutput
from app.application.dtos.user_dtos import (
    RegisterUserInput,
    RegisterUserOutput,
    UserProfileOutput,
)
from app.application.use_cases.user import (
    GetProfileUseCase,
    LoginUserUseCase,
    LogoutUseCase,
    RegisterUserUseCase,
)
from app.domain.services.token_service import TokenPayload
from app.entrypoints.api.v1.dependencies import (
    get_current_token_payload,
    get_login_user_use_case,
    get_logout_use_case,
    get_profile_use_case,
    get_register_user_use_case,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=RegisterUserOutput,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterUserInput,
    use_case: Annotated[
        RegisterUserUseCase,
        Depends(get_register_user_use_case),
    ],
) -> RegisterUserOutput:
    """Registra una cuenta de paciente y devuelve su perfil público."""
    return use_case.execute(payload)


@router.post("/login", response_model=LoginOutput)
def login(
    payload: LoginInput,
    use_case: Annotated[
        LoginUserUseCase,
        Depends(get_login_user_use_case),
    ],
) -> LoginOutput:
    """Autentica credenciales y devuelve un token de acceso Bearer."""
    return use_case.execute(payload)


@router.get("/me", response_model=UserProfileOutput)
def get_me(
    token_payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
    use_case: Annotated[GetProfileUseCase, Depends(get_profile_use_case)],
) -> UserProfileOutput:
    """Devuelve el perfil público del usuario autenticado."""
    return use_case.execute(token_payload.user_id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    token_payload: Annotated[TokenPayload, Depends(get_current_token_payload)],
    use_case: Annotated[LogoutUseCase, Depends(get_logout_use_case)],
) -> Response:
    """Acepta el cierre de sesión sin revocar el token presentado."""
    del token_payload
    use_case.execute()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
