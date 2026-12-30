"""DTOs de la capa de aplicación."""

from app.application.dtos.auth_dtos import LoginInput, LoginOutput
from app.application.dtos.user_dtos import (
    AssignRoleInput,
    RegisterUserInput,
    RegisterUserOutput,
    UserProfileOutput,
    UserSummaryOutput,
)

__all__ = [
    "AssignRoleInput",
    "LoginInput",
    "LoginOutput",
    "RegisterUserInput",
    "RegisterUserOutput",
    "UserProfileOutput",
    "UserSummaryOutput",
]
