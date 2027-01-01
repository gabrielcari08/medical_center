"""Pruebas de contrato de las excepciones del dominio de usuarios."""

from __future__ import annotations

import ast
import sys
from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime
from pathlib import Path

import pytest

from services.users.app.domain.entities.patient import Role
from services.users.app.domain.exceptions.access_exceptions import (
    ForbiddenException,
    InvalidInternalServiceTokenException,
    InvalidTokenException,
    TokenExpiredException,
)
from services.users.app.domain.exceptions.integration_exceptions import (
    AccountDirectoryUnavailableException,
    AppointmentsDirectoryUnavailableException,
)
from services.users.app.domain.exceptions.patient_exceptions import (
    AccountAlreadyLinkedException,
    AccountNotEligibleException,
    DuplicateDniException,
    InvalidPatientDataException,
    LinkedAccountConflictException,
    PatientAccessRevokedException,
    PatientAlreadyActiveException,
    PatientAlreadyInactiveException,
    PatientInactiveException,
    PatientNotFoundException,
    PatientNotLinkedException,
)
from services.users.app.domain.repositories.patient_repository import (
    AccountLinkBinding,
    PatientRepository,
)
from services.users.app.domain.services.account_directory import (
    AccountDescriptor,
    AccountDirectory,
)
from services.users.app.domain.services.appointments_directory import (
    AppointmentOrder,
    AppointmentsDirectory,
    AppointmentSummary,
)
from services.users.app.domain.services.clock import Clock
from services.users.app.domain.services.reference_generator import OpaqueReferenceGenerator
from services.users.app.domain.services.token_verifier import TokenPayload, TokenVerifier

DOMAIN_EXCEPTIONS = [
    InvalidPatientDataException,
    PatientAlreadyInactiveException,
    PatientAlreadyActiveException,
    PatientInactiveException,
    DuplicateDniException,
    PatientNotFoundException,
    AccountAlreadyLinkedException,
    LinkedAccountConflictException,
    AccountNotEligibleException,
    PatientNotLinkedException,
    PatientAccessRevokedException,
    InvalidTokenException,
    TokenExpiredException,
    ForbiddenException,
    InvalidInternalServiceTokenException,
    AccountDirectoryUnavailableException,
    AppointmentsDirectoryUnavailableException,
]

EXCEPTIONS_DIRECTORY = (
    Path(__file__).resolve().parents[4] / "services" / "users" / "app" / "domain" / "exceptions"
)
SERVICES_DIRECTORY = (
    Path(__file__).resolve().parents[4] / "services" / "users" / "app" / "domain" / "services"
)
ABSTRACT_PORTS = [
    PatientRepository,
    AccountDirectory,
    AppointmentsDirectory,
    TokenVerifier,
    OpaqueReferenceGenerator,
    Clock,
]


@pytest.mark.parametrize("exception_class", DOMAIN_EXCEPTIONS)
def test_domain_exceptions_inherit_from_exception(exception_class: type[Exception]) -> None:
    assert issubclass(exception_class, Exception)
    assert exception_class is not Exception


def test_domain_exceptions_are_distinct_classes() -> None:
    assert len(set(DOMAIN_EXCEPTIONS)) == len(DOMAIN_EXCEPTIONS)
    for exception_class in DOMAIN_EXCEPTIONS:
        for other_class in DOMAIN_EXCEPTIONS:
            if exception_class is not other_class:
                assert not issubclass(exception_class, other_class)


@pytest.mark.parametrize(
    "exception_module",
    [
        "patient_exceptions.py",
        "access_exceptions.py",
        "integration_exceptions.py",
    ],
)
def test_domain_exception_modules_import_only_standard_library(
    exception_module: str,
) -> None:
    source = (EXCEPTIONS_DIRECTORY / exception_module).read_text(encoding="utf-8")
    tree = ast.parse(source)

    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise AssertionError(f"Relative imports are not allowed: {exception_module}")
            assert node.module is not None
            imported_roots.add(node.module.split(".")[0])

    assert imported_roots <= set(sys.stdlib_module_names)


@pytest.mark.parametrize("abstract_class", ABSTRACT_PORTS)
def test_domain_ports_cannot_be_instantiated(abstract_class: type[object]) -> None:
    with pytest.raises(TypeError):
        abstract_class()


@pytest.mark.parametrize(
    ("port", "expected_methods"),
    [
        (
            PatientRepository,
            {
                "get_by_id",
                "get_by_id_for_update",
                "get_by_dni",
                "get_by_linked_account_id",
                "list_all",
                "search",
                "list_linked_accounts",
                "add",
                "save",
                "revoke_link_if_matches",
            },
        ),
        (AccountDirectory, {"lookup"}),
        (AppointmentsDirectory, {"list_for_patient"}),
        (TokenVerifier, {"verify"}),
        (OpaqueReferenceGenerator, {"generate"}),
        (Clock, {"now"}),
    ],
)
def test_domain_port_contracts_define_expected_abstract_methods(
    port: type[object],
    expected_methods: set[str],
) -> None:
    assert port.__abstractmethods__ == expected_methods


def test_repository_has_no_delete_method() -> None:
    assert not hasattr(PatientRepository, "delete")
    assert not hasattr(PatientRepository, "remove")


@pytest.mark.parametrize(
    ("dataclass_type", "expected_fields"),
    [
        (AccountLinkBinding, ("patient_id", "account_id")),
        (AccountDescriptor, ("account_id", "has_patient_role")),
        (
            AppointmentSummary,
            (
                "appointment_id",
                "scheduled_at",
                "status",
                "doctor_id",
                "doctor_full_name",
                "specialty_name",
                "patient_id",
            ),
        ),
        (TokenPayload, ("account_id", "role", "expires_at")),
    ],
)
def test_port_dataclasses_expose_expected_fields(
    dataclass_type: type[object],
    expected_fields: tuple[str, ...],
) -> None:
    assert tuple(field.name for field in fields(dataclass_type)) == expected_fields


@pytest.mark.parametrize(
    "instance",
    [
        AccountLinkBinding(patient_id=1, account_id=2),
        AccountDescriptor(account_id=2, has_patient_role=True),
        AppointmentSummary(
            appointment_id=10,
            scheduled_at=datetime(2026, 1, 1, tzinfo=UTC),
            status="scheduled",
            doctor_id=3,
            doctor_full_name="Dr. House",
            specialty_name="Diagnostico",
            patient_id=1,
        ),
        TokenPayload(
            account_id=2,
            role=Role.PATIENT,
            expires_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
    ],
)
def test_port_dataclasses_are_frozen(instance: object) -> None:
    field_name = fields(instance)[0].name
    with pytest.raises(FrozenInstanceError):
        setattr(instance, field_name, "changed")


def test_appointment_order_exposes_exact_values() -> None:
    assert AppointmentOrder.ASC.value == "asc"
    assert AppointmentOrder.DESC.value == "desc"
    assert {order.value for order in AppointmentOrder} == {"asc", "desc"}


def test_domain_services_import_no_external_frameworks() -> None:
    allowed_roots = set(sys.stdlib_module_names) | {"services"}
    for module_path in SERVICES_DIRECTORY.glob("*.py"):
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                assert not node.level, f"Relative imports are not allowed: {module_path.name}"
                assert node.module is not None
                imported_roots.add(node.module.split(".")[0])
        assert imported_roots <= allowed_roots, module_path.name
