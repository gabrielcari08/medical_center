"""Caso de uso para modificar parcialmente un paciente activo."""

from __future__ import annotations

from services.users.app.application.dtos.patient_dtos import (
    PatientOutput,
    UpdatePatientInput,
)
from services.users.app.domain.entities.patient import PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientInactiveException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.clock import Clock


class UpdatePatientUseCase:
    """Actualiza solo los campos personales enviados de un paciente activo."""

    def __init__(self, patient_repository: PatientRepository, clock: Clock) -> None:
        self._patient_repository = patient_repository
        self._clock = clock

    def execute(self, patient_id: int, data: UpdatePatientInput) -> PatientOutput:
        """Modifica los campos enviados y refresca updated_at."""
        patient = self._patient_repository.get_by_id_for_update(patient_id)
        if patient is None:
            raise PatientNotFoundException

        if patient.status is PatientStatus.INACTIVE:
            raise PatientInactiveException

        supplied = data.model_fields_set
        patient.update_personal_info(
            first_name=(
                data.first_name if "first_name" in supplied else patient.first_name
            ),
            last_name=(
                data.last_name if "last_name" in supplied else patient.last_name
            ),
            date_of_birth=(
                data.date_of_birth
                if "date_of_birth" in supplied
                else patient.date_of_birth
            ),
            phone=data.phone if "phone" in supplied else patient.phone,
            email=data.email if "email" in supplied else patient.email,
            address=data.address if "address" in supplied else patient.address,
            now=self._clock.now(),
        )
        saved = self._patient_repository.save(patient)
        return PatientOutput.model_validate(saved)
