"""Contrato para consultar cuentas en el servicio de autenticación."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
)


@dataclass(frozen=True)
class AccountDescriptor:
    """Datos mínimos de una cuenta para verificar elegibilidad."""

    account_id: int
    has_patient_role: bool


class AccountDirectory(ABC):
    """Interfaz abstracta de consulta por lotes del directorio de cuentas."""

    @abstractmethod
    def lookup(self, account_ids: Sequence[int]) -> dict[int, AccountDescriptor]:
        """Devuelve las cuentas encontradas; las ausentes se omiten.

        Cualquier fallo de transporte o de protocolo debe lanzar
        AccountDirectoryUnavailableException.
        """
        raise AccountDirectoryUnavailableException
