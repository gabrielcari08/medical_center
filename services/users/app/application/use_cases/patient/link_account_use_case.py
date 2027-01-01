"""Caso de uso para vincular o reemplazar la cuenta de un paciente."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    AccountNotEligibleException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.account_directory import AccountDirectory
from services.users.app.domain.services.clock import Clock
from services.users.app.domain.services.reference_generator import (
    OpaqueReferenceGenerator,
)


class LinkAccountUseCase:
    """Verifica la cuenta externa y la vincula a un paciente."""

    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        reference_generator: OpaqueReferenceGenerator,
        clock: Clock,
    ) -> None:
        self._patient_repository = patient_repository
        self._account_directory = account_directory
        self._reference_generator = reference_generator
        self._clock = clock

    def execute(self, patient_id: int, account_id: int) -> PatientOutput:
        """Vincula una cuenta elegible, de forma idempotente si ya coincide."""
        if self._patient_repository.get_by_id(patient_id) is None:
            raise PatientNotFoundException

        accounts = self._account_directory.lookup([account_id])
        descriptor = accounts.get(account_id)
        if descriptor is None or not descriptor.has_patient_role:
            raise AccountNotEligibleException

        patient = self._patient_repository.get_by_id_for_update(patient_id)
        if patient is None:
            raise PatientNotFoundException

        if patient.linked_account_id == account_id:
            return PatientOutput.model_validate(patient)

        owner = self._patient_repository.get_by_linked_account_id(account_id)
        if owner is not None and owner.id != patient.id:
            raise AccountAlreadyLinkedException

        patient.link_account(
            account_id,
            self._reference_generator.generate(),
            self._clock.now(),
        )
        saved = self._patient_repository.save(patient)
        return PatientOutput.model_validate(saved)
