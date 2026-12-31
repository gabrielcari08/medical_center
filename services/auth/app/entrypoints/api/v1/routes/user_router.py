"""Endpoints administrativos de usuarios."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.application.dtos.user_dtos import AssignRoleInput, UserSummaryOutput
from app.application.use_cases.user import AssignRoleUseCase, ListUsersUseCase
from app.domain.services.token_service import TokenPayload
from app.entrypoints.api.v1.dependencies import (
    get_assign_role_use_case,
    get_list_users_use_case,
    require_admin,
)

router = APIRouter(prefix="/api/v1/auth/users", tags=["users"])


@router.get("", response_model=list[UserSummaryOutput])
def list_users(
    _admin_payload: Annotated[TokenPayload, Depends(require_admin)],
    use_case: Annotated[ListUsersUseCase, Depends(get_list_users_use_case)],
) -> list[UserSummaryOutput]:
    """Lista todos los usuarios en formato resumido, ordenados por id."""
    return use_case.execute()


@router.put("/{user_id}/role", response_model=UserSummaryOutput)
def assign_role(
    user_id: int,
    payload: AssignRoleInput,
    admin_payload: Annotated[TokenPayload, Depends(require_admin)],
    use_case: Annotated[AssignRoleUseCase, Depends(get_assign_role_use_case)],
) -> UserSummaryOutput:
    """Asigna un rol a otro usuario usando el rol admin del token."""
    return use_case.execute(user_id, payload.role, admin_payload.user_id)
