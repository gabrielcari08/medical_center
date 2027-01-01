"""Caso de uso para el cambio administrativo de DNI."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import PatientOutput
from services.users.app.domain.exceptions.patient_exceptions import (
    DuplicateDniException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.clock import Clock


class ChangePatientDniUseCase:
    """Cambia el DNI de un paciente activo o inactivo."""

    def __init__(self, patient_repository: PatientRepository, clock: Clock) -> None:
        self._patient_repository = patient_repository
        self._clock = clock

    def execute(self, patient_id: int, new_dni: str) -> PatientOutput:
        """Valida duplicados y aplica el nuevo DNI refrescando updated_at."""
        patient = self._patient_repository.get_by_id_for_update(patient_id)
        if patient is None:
            raise PatientNotFoundException

        if new_dni == patient.dni:
            return PatientOutput.model_validate(patient)

        if self._patient_repository.get_by_dni(new_dni) is not None:
            raise DuplicateDniException

        patient.change_dni(new_dni, self._clock.now())
        saved = self._patient_repository.save(patient)
        return PatientOutput.model_validate(saved)
