"""Caso de uso para reactivar un paciente inactivo."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.entities.patient import PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    LinkedAccountConflictException,
    PatientAlreadyActiveException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.clock import Clock


class ReactivatePatientUseCase:
    """Reactiva un paciente inactivo comprobando conflictos de vínculo."""

    def __init__(self, patient_repository: PatientRepository, clock: Clock) -> None:
        self._patient_repository = patient_repository
        self._clock = clock

    def execute(self, patient_id: int) -> PatientOutput:
        """Bloquea, valida estado y vínculo, reactiva y persiste al paciente."""
        patient = self._patient_repository.get_by_id_for_update(patient_id)
        if patient is None:
            raise PatientNotFoundException

        if patient.status is PatientStatus.ACTIVE:
            raise PatientAlreadyActiveException

        if patient.linked_account_id is not None:
            owner = self._patient_repository.get_by_linked_account_id(
                patient.linked_account_id
            )
            if owner is not None and owner.id != patient.id:
                raise LinkedAccountConflictException

        patient.reactivate(self._clock.now())
        saved = self._patient_repository.save(patient)
        return PatientOutput.model_validate(saved)
