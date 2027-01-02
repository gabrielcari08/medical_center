"""DTOs para la consulta interna de cuentas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.domain.entities.user import Role


class AccountLookupInput(BaseModel):
    """Identificadores de cuentas solicitados por un servicio interno."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    account_ids: list[StrictInt] = Field(
        alias="accountIds",
        min_length=1,
        max_length=500,
    )

    @field_validator("account_ids")
    @classmethod
    def validate_account_ids(cls, value: list[int]) -> list[int]:
        if any(account_id <= 0 for account_id in value):
            raise ValueError("account_ids must contain positive integers")
        if len(set(value)) != len(value):
            raise ValueError("account_ids must be unique")
        return value


class AccountLookupItem(BaseModel):
    """Resumen mínimo de una cuenta encontrada."""

    id: int
    role: Role


class AccountLookupOutput(BaseModel):
    """Respuesta de la consulta interna con las cuentas encontradas."""

    accounts: list[AccountLookupItem]
