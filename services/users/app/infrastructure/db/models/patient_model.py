"""Modelo ORM de la tabla de pacientes."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Identity,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from services.users.app.infrastructure.db.base import Base


class PatientModel(Base):
    """Tabla `patients` con datos personales, estado y vínculo opcional."""

    __tablename__ = "patients"
    __table_args__ = (
        UniqueConstraint("dni", name="uq_patients_dni"),
        UniqueConstraint("linked_account_id", name="uq_patients_linked_account_id"),
        UniqueConstraint("linked_account_ref", name="uq_patients_linked_account_ref"),
        CheckConstraint("dni ~ '^[0-9]{7}$'", name="ck_patients_dni_format"),
        CheckConstraint("phone ~ '^[0-9]{10}$'", name="ck_patients_phone_format"),
        CheckConstraint("email = lower(email)", name="ck_patients_email_lowercase"),
        CheckConstraint(
            "length(btrim(first_name)) > 0 AND length(btrim(last_name)) > 0 "
            "AND length(btrim(address)) > 0",
            name="ck_patients_non_empty_text",
        ),
        CheckConstraint(
            "(linked_account_id IS NULL) = (linked_account_ref IS NULL)",
            name="ck_patients_linked_account_pair",
        ),
        CheckConstraint(
            "linked_account_id IS NULL OR linked_account_id > 0",
            name="ck_patients_linked_account_positive",
        ),
        CheckConstraint(
            "(status = 'active' AND deactivated_at IS NULL) OR "
            "(status = 'inactive' AND deactivated_at IS NOT NULL)",
            name="ck_patients_status_deactivated",
        ),
        CheckConstraint(
            "updated_at >= created_at AND "
            "(status = 'active' OR deactivated_at >= created_at)",
            name="ck_patients_timestamp_order",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dni: Mapped[str] = mapped_column(String(7), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    phone: Mapped[str] = mapped_column(String(10), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    linked_account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    linked_account_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    deactivated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


Index(
    "ix_patients_name_order",
    func.lower(PatientModel.last_name),
    func.lower(PatientModel.first_name),
    PatientModel.id,
)
