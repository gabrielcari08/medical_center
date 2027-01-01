"""Contrato para consultar citas de un paciente."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from services.users.app.domain.exceptions.integration_exceptions import (
    AppointmentsDirectoryUnavailableException,
)


class AppointmentOrder(StrEnum):
    """Orden admitido para los resúmenes de citas."""

    ASC = "asc"
    DESC = "desc"


@dataclass(frozen=True)
class AppointmentSummary:
    """Resumen validado de una cita devuelto por el directorio externo."""

    appointment_id: int
    scheduled_at: datetime
    status: str
    doctor_id: int
    doctor_full_name: str
    specialty_name: str
    patient_id: int


class AppointmentsDirectory(ABC):
    """Interfaz abstracta de consulta de citas por paciente."""

    @abstractmethod
    def list_for_patient(
        self,
        patient_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummary]:
        """Devuelve todas las citas del paciente en el orden indicado.

        Los fallos de transporte, protocolo o validación deben lanzar
        AppointmentsDirectoryUnavailableException.
        """
        raise AppointmentsDirectoryUnavailableException
