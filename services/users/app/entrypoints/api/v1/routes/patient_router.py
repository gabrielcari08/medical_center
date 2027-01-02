"""Endpoints de gestión de pacientes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from services.users.app.application.dtos.patient_dtos import (
    PatientOutput,
    RegisterPatientInput,
)
from services.users.app.application.use_cases.patient.register_patient_use_case import (
    RegisterPatientUseCase,
)
from services.users.app.domain.services.token_verifier import TokenPayload
from services.users.app.entrypoints.api.v1.dependencies import (
    get_register_patient_use_case,
    require_mutation_staff,
)

router = APIRouter(prefix="/api/v1/users/patients", tags=["patients"])
patient_router = router


@router.post("", response_model=PatientOutput, status_code=status.HTTP_201_CREATED)
def register_patient(
    payload: RegisterPatientInput,
    _staff_payload: Annotated[TokenPayload, Depends(require_mutation_staff)],
    use_case: Annotated[
        RegisterPatientUseCase,
        Depends(get_register_patient_use_case),
    ],
) -> PatientOutput:
    """Registra un paciente y devuelve su representación pública."""
    return use_case.execute(payload)
