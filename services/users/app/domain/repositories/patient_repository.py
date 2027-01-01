"""Contrato de persistencia para pacientes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from services.users.app.domain.entities.patient import Patient


@dataclass(frozen=True)
class AccountLinkBinding:
    """Par interno que relaciona un paciente con una cuenta vinculada."""

    patient_id: int
    account_id: int


class PatientRepository(ABC):
    """Interfaz abstracta de acceso y persistencia de pacientes."""

    @abstractmethod
    def get_by_id(self, patient_id: int) -> Patient | None:
        """Devuelve el paciente por identificador o None si no existe."""

    @abstractmethod
    def get_by_id_for_update(self, patient_id: int) -> Patient | None:
        """Devuelve el paciente bloqueando su fila en la transacción actual."""

    @abstractmethod
    def get_by_dni(self, dni: str) -> Patient | None:
        """Devuelve el paciente con el DNI exacto o None si no existe."""

    @abstractmethod
    def get_by_linked_account_id(self, account_id: int) -> Patient | None:
        """Devuelve el paciente que reserva la cuenta vinculada indicada."""

    @abstractmethod
    def list_all(self, include_inactive: bool) -> list[Patient]:
        """Devuelve pacientes ordenados, incluyendo inactivos si se solicita."""

    @abstractmethod
    def search(
        self,
        dni: str | None,
        first_name: str | None,
        last_name: str | None,
    ) -> list[Patient]:
        """Busca pacientes activos combinando los criterios indicados."""

    @abstractmethod
    def list_linked_accounts(self) -> list[AccountLinkBinding]:
        """Devuelve los vínculos de cuenta ordenados por paciente."""

    @abstractmethod
    def add(self, patient: Patient) -> Patient:
        """Persiste un paciente nuevo y devuelve la entidad guardada."""

    @abstractmethod
    def save(self, patient: Patient) -> Patient:
        """Actualiza un paciente persistido y devuelve la entidad guardada."""

    @abstractmethod
    def revoke_link_if_matches(
        self,
        patient_id: int,
        account_id: int,
        now: datetime,
    ) -> bool:
        """Limpia el vínculo solo si sigue apuntando a la cuenta indicada."""
