"""Caso de uso para consultar las citas de cualquier paciente."""

from __future__ import annotations

from services.users.app.application.dtos.appointment_dtos import (
    AppointmentSummaryOutput,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentsDirectory,
    AppointmentSummary,
)


def _sorted_outputs(
    items: list[AppointmentSummary],
    order: AppointmentOrder,
) -> list[AppointmentSummaryOutput]:
    sorted_items = sorted(
        items,
        key=lambda item: (item.scheduled_at, item.appointment_id),
        reverse=order == AppointmentOrder.DESC,
    )
    return [
        AppointmentSummaryOutput.model_validate(item) for item in sorted_items
    ]


class GetPatientAppointmentsUseCase:
    """Consulta las citas de un paciente existente, activo o inactivo."""

    def __init__(
        self,
        patient_repository: PatientRepository,
        appointments_directory: AppointmentsDirectory,
    ) -> None:
        self._patient_repository = patient_repository
        self._appointments_directory = appointments_directory

    def execute(
        self,
        patient_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummaryOutput]:
        """Verifica existencia local y devuelve las citas ordenadas."""
        patient = self._patient_repository.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundException

        items = self._appointments_directory.list_for_patient(patient_id, order)
        return _sorted_outputs(items, order)
