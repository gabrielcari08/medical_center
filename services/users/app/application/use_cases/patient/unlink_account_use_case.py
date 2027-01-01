"""Caso de uso para desvincular la cuenta de un paciente."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.clock import Clock


class UnlinkAccountUseCase:
    """Elimina el vínculo de cuenta de un paciente sin tocar sus datos."""

    def __init__(self, patient_repository: PatientRepository, clock: Clock) -> None:
        self._patient_repository = patient_repository
        self._clock = clock

    def execute(self, patient_id: int) -> PatientOutput:
        """Desvincula si existe un vínculo o devuelve sin cambios si no existe."""
        patient = self._patient_repository.get_by_id_for_update(patient_id)
        if patient is None:
            raise PatientNotFoundException

        if patient.linked_account_id is not None:
            patient.unlink_account(self._clock.now())
            saved = self._patient_repository.save(patient)
            return PatientOutput.model_validate(saved)
        return PatientOutput.model_validate(patient)
