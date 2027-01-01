"""Caso de uso para desactivar un paciente."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.entities.patient import PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientAlreadyInactiveException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.clock import Clock


class DeactivatePatientUseCase:
    """Desactiva un paciente activo sin eliminar sus datos."""

    def __init__(self, patient_repository: PatientRepository, clock: Clock) -> None:
        self._patient_repository = patient_repository
        self._clock = clock

    def execute(self, patient_id: int) -> PatientOutput:
        """Bloquea, valida estado, desactiva y persiste al paciente."""
        patient = self._patient_repository.get_by_id_for_update(patient_id)
        if patient is None:
            raise PatientNotFoundException

        if patient.status is PatientStatus.INACTIVE:
            raise PatientAlreadyInactiveException

        patient.deactivate(self._clock.now())
        saved = self._patient_repository.save(patient)
        return PatientOutput.model_validate(saved)
