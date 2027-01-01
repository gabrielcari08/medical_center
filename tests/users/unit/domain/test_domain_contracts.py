"""Pruebas de contrato de las excepciones del dominio de usuarios."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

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
