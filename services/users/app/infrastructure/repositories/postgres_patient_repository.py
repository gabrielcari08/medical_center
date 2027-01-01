"""Repositorio PostgreSQL para pacientes."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from services.users.app.domain.entities.patient import Patient, PatientStatus
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    DuplicateDniException,
    PatientNotFoundException,
)
from services.users.app.domain.repositories.patient_repository import (
    AccountLinkBinding,
    PatientRepository,
)
from services.users.app.infrastructure.db.models.patient_model import PatientModel


class PostgresPatientRepository(PatientRepository):
    """Implementa el contrato de pacientes sobre SQLAlchemy y PostgreSQL."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _to_entity(model: PatientModel) -> Patient:
        return Patient(
            id=model.id,
            first_name=model.first_name,
            last_name=model.last_name,
            dni=model.dni,
            date_of_birth=model.date_of_birth,
            phone=model.phone,
            email=model.email,
            address=model.address,
            status=PatientStatus(model.status),
            linked_account_id=model.linked_account_id,
            linked_account_ref=model.linked_account_ref,
            created_at=model.created_at,
            updated_at=model.updated_at,
            deactivated_at=model.deactivated_at,
        )

    @staticmethod
    def _escape_like(value: str) -> str:
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def get_by_id(self, patient_id: int) -> Patient | None:
        """Obtiene un paciente activo o inactivo por identificador."""
        model = self._session.get(PatientModel, patient_id)
        return None if model is None else self._to_entity(model)

    def get_by_id_for_update(self, patient_id: int) -> Patient | None:
        """Obtiene un paciente bloqueando su fila en la transacción actual."""
        statement = (
            select(PatientModel)
            .where(PatientModel.id == patient_id)
            .with_for_update()
        )
        model = self._session.execute(statement).scalar_one_or_none()
        return None if model is None else self._to_entity(model)

    def get_by_dni(self, dni: str) -> Patient | None:
        """Obtiene un paciente por DNI exacto en cualquier estado."""
        statement = select(PatientModel).where(PatientModel.dni == dni)
        model = self._session.execute(statement).scalar_one_or_none()
        return None if model is None else self._to_entity(model)

    def get_by_linked_account_id(self, account_id: int) -> Patient | None:
        """Obtiene el paciente que reserva la cuenta indicada."""
        statement = select(PatientModel).where(
            PatientModel.linked_account_id == account_id
        )
        model = self._session.execute(statement).scalar_one_or_none()
        return None if model is None else self._to_entity(model)

    def list_all(self, include_inactive: bool) -> list[Patient]:
        """Lista pacientes ordenados por nombre y luego por identificador."""
        statement = select(PatientModel)
        if not include_inactive:
            statement = statement.where(PatientModel.status == PatientStatus.ACTIVE.value)
        statement = statement.order_by(
            func.lower(PatientModel.last_name).asc(),
            func.lower(PatientModel.first_name).asc(),
            PatientModel.id.asc(),
        )
        models = self._session.execute(statement).scalars().all()
        return [self._to_entity(model) for model in models]

    def search(
        self,
        dni: str | None,
        first_name: str | None,
        last_name: str | None,
    ) -> list[Patient]:
        """Busca pacientes activos combinando criterios con AND."""
        statement = select(PatientModel).where(
            PatientModel.status == PatientStatus.ACTIVE.value
        )
        if dni is not None:
            statement = statement.where(PatientModel.dni == dni)
        if first_name is not None:
            pattern = f"%{self._escape_like(first_name)}%"
            statement = statement.where(
                func.lower(PatientModel.first_name).like(
                    func.lower(pattern),
                    escape="\\",
                )
            )
        if last_name is not None:
            pattern = f"%{self._escape_like(last_name)}%"
            statement = statement.where(
                func.lower(PatientModel.last_name).like(
                    func.lower(pattern),
                    escape="\\",
                )
            )
        statement = statement.order_by(
            func.lower(PatientModel.last_name).asc(),
            func.lower(PatientModel.first_name).asc(),
            PatientModel.id.asc(),
        )
        models = self._session.execute(statement).scalars().all()
        return [self._to_entity(model) for model in models]

    def list_linked_accounts(self) -> list[AccountLinkBinding]:
        """Devuelve los vínculos de cuenta ordenados por paciente."""
        statement = (
            select(PatientModel.id, PatientModel.linked_account_id)
            .where(PatientModel.linked_account_id.is_not(None))
            .order_by(PatientModel.id.asc())
        )
        rows = self._session.execute(statement).all()
        return [
            AccountLinkBinding(patient_id=patient_id, account_id=account_id)
            for patient_id, account_id in rows
            if account_id is not None
        ]

    @staticmethod
    def _constraint_name(error: IntegrityError) -> str | None:
        diagnostics = getattr(error.orig, "diag", None)
        name = getattr(diagnostics, "constraint_name", None)
        return None if name is None else str(name)

    @classmethod
    def _map_integrity_error(
        cls,
        error: IntegrityError,
    ) -> DuplicateDniException | AccountAlreadyLinkedException | None:
        constraint = cls._constraint_name(error)
        if constraint == "uq_patients_dni":
            return DuplicateDniException()
        if constraint == "uq_patients_linked_account_id":
            return AccountAlreadyLinkedException()
        return None

    @staticmethod
    def _apply_patient_fields(model: PatientModel, patient: Patient) -> None:
        model.first_name = patient.first_name
        model.last_name = patient.last_name
        model.dni = patient.dni
        model.date_of_birth = patient.date_of_birth
        model.phone = patient.phone
        model.email = patient.email
        model.address = patient.address
        model.status = patient.status.value
        model.linked_account_id = patient.linked_account_id
        model.linked_account_ref = patient.linked_account_ref

    def add(self, patient: Patient) -> Patient:
        """Persiste un paciente nuevo dejando el commit al llamador."""
        if (
            patient.id is not None
            or patient.created_at is not None
            or patient.updated_at is not None
        ):
            raise ValueError("a new patient must not have id or timestamps")

        model = PatientModel(
            first_name=patient.first_name,
            last_name=patient.last_name,
            dni=patient.dni,
            date_of_birth=patient.date_of_birth,
            phone=patient.phone,
            email=patient.email,
            address=patient.address,
            status=patient.status.value,
            linked_account_id=patient.linked_account_id,
            linked_account_ref=patient.linked_account_ref,
            deactivated_at=patient.deactivated_at,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as exc:
            mapped = self._map_integrity_error(exc)
            if mapped is not None:
                raise mapped from exc
            raise
        self._session.refresh(model)
        return self._to_entity(model)

    def save(self, patient: Patient) -> Patient:
        """Actualiza un paciente persistido sin hacer commit."""
        if patient.id is None:
            raise PatientNotFoundException

        model = self._session.get(PatientModel, patient.id)
        if model is None:
            raise PatientNotFoundException

        self._apply_patient_fields(model, patient)
        model.updated_at = patient.updated_at
        model.deactivated_at = patient.deactivated_at
        try:
            self._session.flush()
        except IntegrityError as exc:
            mapped = self._map_integrity_error(exc)
            if mapped is not None:
                raise mapped from exc
            raise
        self._session.refresh(model)
        return self._to_entity(model)

    def revoke_link_if_matches(
        self,
        patient_id: int,
        account_id: int,
        now: datetime,
    ) -> bool:
        """Limpia el vínculo solo si sigue apuntando a la cuenta indicada."""
        statement = (
            update(PatientModel)
            .where(PatientModel.id == patient_id)
            .where(PatientModel.linked_account_id == account_id)
            .values(
                linked_account_id=None,
                linked_account_ref=None,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        result = self._session.execute(statement)
        return result.rowcount > 0
