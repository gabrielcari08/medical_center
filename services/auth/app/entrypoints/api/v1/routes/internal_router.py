"""Endpoints internos para servicios del sistema."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.application.dtos.internal_account_dtos import (
    AccountLookupInput,
    AccountLookupOutput,
)
from app.application.use_cases.user import LookupAccountsUseCase
from app.entrypoints.api.v1.dependencies import (
    get_lookup_accounts_use_case,
    require_internal_service_token,
)

router = APIRouter(prefix="/api/v1/auth/internal", tags=["internal"])


@router.post("/accounts/lookup", response_model=AccountLookupOutput)
def lookup_accounts(
    payload: AccountLookupInput,
    _internal_auth: Annotated[None, Depends(require_internal_service_token)],
    use_case: Annotated[LookupAccountsUseCase, Depends(get_lookup_accounts_use_case)],
) -> AccountLookupOutput:
    """Consulta en lote los resúmenes mínimos de las cuentas existentes."""
    return use_case.execute(payload)
