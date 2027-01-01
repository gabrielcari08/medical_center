"""Caso de uso para consultar las citas del paciente autenticado."""

from __future__ import annotations

from services.users.app.application.dtos.appointment_dtos import (
    AppointmentSummaryOutput,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    PatientAccessRevokedException,
    PatientNotLinkedException,
)
from services.users.app.domain.repositories.patient_repository import PatientRepository
from services.users.app.domain.services.account_directory import AccountDirectory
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


class GetOwnAppointmentsUseCase:
    """Resuelve el paciente vinculado y consulta sus citas."""

    def __init__(
        self,
        patient_repository: PatientRepository,
        account_directory: AccountDirectory,
        appointments_directory: AppointmentsDirectory,
    ) -> None:
        self._patient_repository = patient_repository
        self._account_directory = account_directory
        self._appointments_directory = appointments_directory

    def execute(
        self,
        account_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummaryOutput]:
        """Verifica vínculo y rol vivo antes de consultar las citas propias."""
        patient = self._patient_repository.get_by_linked_account_id(account_id)
        if patient is None:
            raise PatientNotLinkedException

        accounts = self._account_directory.lookup([account_id])
        descriptor = accounts.get(account_id)
        if descriptor is None or not descriptor.has_patient_role:
            raise PatientAccessRevokedException

        items = self._appointments_directory.list_for_patient(patient.id, order)
        return _sorted_outputs(items, order)
