"""create patients table

Revision ID: 0001
Revises:
Create Date: 2027-01-01

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "patients",
        sa.Column("id", sa.Integer(), sa.Identity(), nullable=False),
        sa.Column("first_name", sa.String(length=255), nullable=False),
        sa.Column("last_name", sa.String(length=255), nullable=False),
        sa.Column("dni", sa.String(length=7), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("phone", sa.String(length=10), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("address", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("linked_account_id", sa.Integer(), nullable=True),
        sa.Column("linked_account_ref", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dni", name="uq_patients_dni"),
        sa.UniqueConstraint(
            "linked_account_id", name="uq_patients_linked_account_id"
        ),
        sa.UniqueConstraint(
            "linked_account_ref", name="uq_patients_linked_account_ref"
        ),
        sa.CheckConstraint(
            "dni ~ '^[0-9]{7}$'", name="ck_patients_dni_format"
        ),
        sa.CheckConstraint(
            "phone ~ '^[0-9]{10}$'", name="ck_patients_phone_format"
        ),
        sa.CheckConstraint(
            "email = lower(email)", name="ck_patients_email_lowercase"
        ),
        sa.CheckConstraint(
            "length(btrim(first_name)) > 0 AND length(btrim(last_name)) > 0 "
            "AND length(btrim(address)) > 0",
            name="ck_patients_non_empty_text",
        ),
        sa.CheckConstraint(
            "(linked_account_id IS NULL) = (linked_account_ref IS NULL)",
            name="ck_patients_linked_account_pair",
        ),
        sa.CheckConstraint(
            "linked_account_id IS NULL OR linked_account_id > 0",
            name="ck_patients_linked_account_positive",
        ),
        sa.CheckConstraint(
            "(status = 'active' AND deactivated_at IS NULL) OR "
            "(status = 'inactive' AND deactivated_at IS NOT NULL)",
            name="ck_patients_status_deactivated",
        ),
        sa.CheckConstraint(
            "updated_at >= created_at AND "
            "(status = 'active' OR deactivated_at >= created_at)",
            name="ck_patients_timestamp_order",
        ),
    )
    op.create_index(
        "ix_patients_name_order",
        "patients",
        [
            sa.text("lower(last_name)"),
            sa.text("lower(first_name)"),
            sa.text("id"),
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_patients_name_order", table_name="patients")
    op.drop_table("patients")
