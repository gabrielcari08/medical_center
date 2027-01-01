"""Caso de uso para registrar un paciente."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import (
    PatientOutput,
    RegisterPatientInput,
)
from services.users.app.domain.entities.patient import Patient
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    AccountNotEligibleException,
    DuplicateDniException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.account_directory import AccountDirectory
from services.users.app.domain.services.reference_generator import OpaqueReferenceGenerator


class RegisterPatientUseCase:
    """Registra un paciente y, si se solicita, verifica y vincula su cuenta."""

    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        reference_generator: OpaqueReferenceGenerator,
    ) -> None:
        self._patient_repository = patient_repository
        self._account_directory = account_directory
        self._reference_generator = reference_generator

    def execute(self, data: RegisterPatientInput) -> PatientOutput:
        """Crea el paciente tras validar duplicados y elegibilidad del vínculo."""
        if self._patient_repository.get_by_dni(data.dni) is not None:
            raise DuplicateDniException

        linked_account_id = data.linked_account_id
        linked_account_ref: str | None = None
        if linked_account_id is not None:
            if (
                self._patient_repository.get_by_linked_account_id(linked_account_id)
                is not None
            ):
                raise AccountAlreadyLinkedException

            accounts = self._account_directory.lookup([linked_account_id])
            descriptor = accounts.get(linked_account_id)
            if descriptor is None or not descriptor.has_patient_role:
                raise AccountNotEligibleException

            linked_account_ref = self._reference_generator.generate()

        patient = Patient.create_new(
            first_name=data.first_name,
            last_name=data.last_name,
            dni=data.dni,
            date_of_birth=data.date_of_birth,
            phone=data.phone,
            email=data.email,
            address=data.address,
            linked_account_id=linked_account_id,
            linked_account_ref=linked_account_ref,
        )
        persisted = self._patient_repository.add(patient)
        return PatientOutput.model_validate(persisted)
