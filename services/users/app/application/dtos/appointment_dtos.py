"""DTOs de citas y elegibilidad de pacientes."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from services.users.app.domain.services.appointments_directory import AppointmentOrder


class AppointmentListQuery(BaseModel):
    """Consulta de citas con orden opcional usando el enum de dominio."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    order: AppointmentOrder = AppointmentOrder.DESC


class AppointmentSummaryOutput(BaseModel):
    """Resumen público de una cita de un paciente."""

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    appointment_id: int = Field(alias="appointmentId")
    scheduled_at: datetime = Field(alias="scheduledAt")
    status: str
    doctor_id: int = Field(alias="doctorId")
    doctor_full_name: str = Field(alias="doctorFullName")
    specialty_name: str = Field(alias="specialtyName")
    patient_id: int = Field(alias="patientId")

    @field_validator("scheduled_at")
    @classmethod
    def normalize_utc_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("scheduled_at must be timezone-aware")
        return value.astimezone(UTC)

    @field_validator("status", "doctor_full_name", "specialty_name")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be empty")
        return value


class PatientEligibilityOutput(BaseModel):
    """Respuesta interna con el estado de elegibilidad de un paciente."""

    model_config = ConfigDict(populate_by_name=True)

    patient_id: int = Field(alias="patientId")
    is_active: bool = Field(alias="isActive")
