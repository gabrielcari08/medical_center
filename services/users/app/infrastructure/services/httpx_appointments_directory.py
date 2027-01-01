"""Adaptador HTTP para consultar citas de un paciente en el servicio externo."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from services.users.app.domain.exceptions.integration_exceptions import (
    AppointmentsDirectoryUnavailableException,
)
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentsDirectory,
    AppointmentSummary,
)

_UNAVAILABLE_MESSAGE = "Appointments directory is unavailable"


class HttpxAppointmentsDirectory(AppointmentsDirectory):
    """Cliente HTTP del directorio interno de citas."""

    def __init__(
        self,
        base_url: str | None,
        service_token: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = (
            None
            if base_url is None or not base_url.strip()
            else base_url.rstrip("/")
        )
        self._service_token = service_token
        self._timeout_seconds = timeout_seconds
        self._client = client

    def list_for_patient(
        self,
        patient_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummary]:
        """Consulta y valida todas las citas de un paciente."""
        if self._base_url is None:
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        if self._client is not None:
            return self._list_with_client(self._client, patient_id, order)
        with httpx.Client(timeout=self._timeout_seconds) as client:
            return self._list_with_client(client, patient_id, order)

    def _list_with_client(
        self,
        client: httpx.Client,
        patient_id: int,
        order: AppointmentOrder,
    ) -> list[AppointmentSummary]:
        url = (
            f"{self._base_url}/api/v1/appointments/internal/patients/"
            f"{patient_id}"
        )
        try:
            response = client.get(
                url,
                params={"order": order.value},
                headers={"X-Internal-Service-Token": self._service_token},
                timeout=self._timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise AppointmentsDirectoryUnavailableException(
                _UNAVAILABLE_MESSAGE
            ) from exc

        if not response.is_success:
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)

        try:
            payload = response.json()
        except ValueError as exc:
            raise AppointmentsDirectoryUnavailableException(
                _UNAVAILABLE_MESSAGE
            ) from exc

        return self._parse_payload(payload, patient_id)

    def _parse_payload(
        self,
        payload: object,
        patient_id: int,
    ) -> list[AppointmentSummary]:
        if not isinstance(payload, dict):
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        items = payload.get("appointments")
        if not isinstance(items, list):
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)

        summaries: list[AppointmentSummary] = []
        for item in items:
            summaries.append(self._parse_item(item, patient_id))
        return summaries

    def _parse_item(self, item: object, patient_id: int) -> AppointmentSummary:
        if not isinstance(item, dict):
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)

        appointment_id = self._positive_int(item.get("appointmentId"))
        doctor_id = self._positive_int(item.get("doctorId"))
        item_patient_id = self._positive_int(item.get("patientId"))
        if item_patient_id != patient_id:
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)

        scheduled_at = self._parse_scheduled_at(item.get("scheduledAt"))
        status = self._required_text(item.get("status"))
        doctor_full_name = self._required_text(item.get("doctorFullName"))
        specialty_name = self._required_text(item.get("specialtyName"))

        return AppointmentSummary(
            appointment_id=appointment_id,
            scheduled_at=scheduled_at,
            status=status,
            doctor_id=doctor_id,
            doctor_full_name=doctor_full_name,
            specialty_name=specialty_name,
            patient_id=item_patient_id,
        )

    @staticmethod
    def _positive_int(value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        return value

    @staticmethod
    def _required_text(value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        return value

    @staticmethod
    def _parse_scheduled_at(value: object) -> datetime:
        if not isinstance(value, str):
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        try:
            scheduled_at = datetime.fromisoformat(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise AppointmentsDirectoryUnavailableException(
                _UNAVAILABLE_MESSAGE
            ) from exc
        if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
            raise AppointmentsDirectoryUnavailableException(_UNAVAILABLE_MESSAGE)
        return scheduled_at.astimezone(UTC)
