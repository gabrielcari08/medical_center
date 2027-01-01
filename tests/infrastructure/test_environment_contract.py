"""Pruebas de contrato para la plantilla de entorno y las exclusiones de Git."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO_ROOT / ".env.example"

REQUIRED_VARIABLES = {
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "AUTH_DB_USER",
    "AUTH_DB_PASSWORD",
    "AUTH_JWT_SECRET",
    "AUTH_BOOTSTRAP_ADMIN_EMAIL",
    "AUTH_BOOTSTRAP_ADMIN_PASSWORD",
    "INTERNAL_SERVICE_TOKEN",
    "USERS_DB_USER",
    "USERS_DB_PASSWORD",
    "DOCTORS_DB_USER",
    "DOCTORS_DB_PASSWORD",
}

SECRET_VARIABLES = [
    "POSTGRES_PASSWORD",
    "AUTH_DB_PASSWORD",
    "AUTH_JWT_SECRET",
    "AUTH_BOOTSTRAP_ADMIN_PASSWORD",
    "INTERNAL_SERVICE_TOKEN",
    "USERS_DB_PASSWORD",
    "DOCTORS_DB_PASSWORD",
]

EXPECTED_NON_SECRET_DEFAULTS = {
    "POSTGRES_USER": "medical_admin",
    "POSTGRES_DB": "postgres",
    "AUTH_DB_USER": "auth_service",
    "AUTH_BOOTSTRAP_ADMIN_EMAIL": "admin@medical-center.example",
    "USERS_DB_USER": "users_service",
    "DOCTORS_DB_USER": "doctors_service",
}

LOCAL_ENV_FILES = [
    ".env",
    ".env.local",
    ".env.development.local",
]


def read_env_example() -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        ENV_EXAMPLE.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        assert separator == "=", f"Malformed environment line {line_number}"
        assert key, f"Missing variable name on line {line_number}"
        assert key not in values, f"Duplicate variable: {key}"
        values[key] = value
    return values


def git_check_ignore(path: str) -> subprocess.CompletedProcess[str]:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not available")
    return subprocess.run(
        [git, "check-ignore", "-q", path],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_env_example_defines_exactly_the_required_variables() -> None:
    assert set(read_env_example()) == REQUIRED_VARIABLES


@pytest.mark.parametrize("variable", SECRET_VARIABLES)
def test_secret_values_are_placeholders(variable: str) -> None:
    value = read_env_example()[variable]
    assert value.startswith("change_me_")
    assert len(value) > len("change_me_")


def test_jwt_secret_placeholder_is_at_least_32_characters() -> None:
    assert len(read_env_example()["AUTH_JWT_SECRET"]) >= 32


def test_internal_service_token_placeholder_is_at_least_32_characters() -> None:
    assert len(read_env_example()["INTERNAL_SERVICE_TOKEN"]) >= 32


def test_non_secret_defaults_match_contract() -> None:
    values = read_env_example()
    actual_defaults = {key: values[key] for key in EXPECTED_NON_SECRET_DEFAULTS}
    assert actual_defaults == EXPECTED_NON_SECRET_DEFAULTS


@pytest.mark.parametrize("path", LOCAL_ENV_FILES)
def test_local_environment_files_are_ignored(path: str) -> None:
    result = git_check_ignore(path)
    assert result.returncode == 0, f"{path} must be ignored by Git"


def test_env_example_is_not_ignored() -> None:
    result = git_check_ignore(".env.example")
    assert result.returncode == 1, ".env.example must remain trackable"
