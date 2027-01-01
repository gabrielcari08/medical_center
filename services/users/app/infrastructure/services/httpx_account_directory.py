"""Adaptador HTTP para consultar cuentas en el servicio de autenticación."""

from __future__ import annotations

from collections.abc import Sequence

import httpx

from services.users.app.domain.entities.patient import Role
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)
from services.users.app.domain.services.account_directory import (
    AccountDescriptor,
    AccountDirectory,
)

_LOOKUP_PATH = "/api/v1/auth/internal/accounts/lookup"
_UNAVAILABLE_MESSAGE = "Account directory is unavailable"
_VALID_ROLES = frozenset(role.value for role in Role)


class HttpxAccountDirectory(AccountDirectory):
    """Cliente HTTP del directorio interno de cuentas de autenticación."""

    def __init__(
        self,
        base_url: str,
        service_token: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._endpoint = f"{base_url.rstrip('/')}{_LOOKUP_PATH}"
        self._service_token = service_token
        self._timeout_seconds = timeout_seconds
        self._client = client

    def lookup(self, account_ids: Sequence[int]) -> dict[int, AccountDescriptor]:
        """Consulta las cuentas indicadas en un único lote HTTP."""
        requested_ids = list(account_ids)
        if self._client is not None:
            return self._lookup_with_client(self._client, requested_ids)
        with httpx.Client(timeout=self._timeout_seconds) as client:
            return self._lookup_with_client(client, requested_ids)

    def _lookup_with_client(
        self,
        client: httpx.Client,
        requested_ids: list[int],
    ) -> dict[int, AccountDescriptor]:
        try:
            response = client.post(
                self._endpoint,
                json={"accountIds": requested_ids},
                headers={"X-Internal-Service-Token": self._service_token},
                timeout=self._timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE) from exc

        if not response.is_success:
            raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)

        try:
            payload = response.json()
        except ValueError as exc:
            raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE) from exc

        return self._parse_payload(payload, requested_ids)

    def _parse_payload(
        self,
        payload: object,
        requested_ids: list[int],
    ) -> dict[int, AccountDescriptor]:
        if not isinstance(payload, dict):
            raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        accounts = payload.get("accounts")
        if not isinstance(accounts, list):
            raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)

        requested_set = set(requested_ids)
        descriptors: dict[int, AccountDescriptor] = {}
        for item in accounts:
            if not isinstance(item, dict):
                raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
            account_id = item.get("id")
            role = item.get("role")
            if (
                isinstance(account_id, bool)
                or not isinstance(account_id, int)
                or account_id <= 0
            ):
                raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
            if not isinstance(role, str) or role not in _VALID_ROLES:
                raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
            if account_id not in requested_set or account_id in descriptors:
                raise AccountDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
            descriptors[account_id] = AccountDescriptor(
                account_id=account_id,
                has_patient_role=role == Role.PATIENT.value,
            )
        return descriptors
