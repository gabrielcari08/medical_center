"""Pruebas unitarias del arranque opcional de infraestructura."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.start import (
    REQUIRED_VARIABLES,
    SECRET_VARIABLES,
    BootstrapConfig,
    ConfigurationError,
    load_config,
    validate_config,
)

VALID_VALUES = {
    "POSTGRES_USER": "medical_admin",
    "POSTGRES_PASSWORD": "postgres-test-password",
    "POSTGRES_DB": "postgres",
    "AUTH_DB_USER": "auth_service",
    "AUTH_DB_PASSWORD": "auth-test-password",
    "USERS_DB_USER": "users_service",
    "USERS_DB_PASSWORD": "users-test-password",
    "DOCTORS_DB_USER": "doctors_service",
    "DOCTORS_DB_PASSWORD": "doctors-test-password",
}


def write_env_file(path: Path, values: dict[str, str]) -> Path:
    path.write_text(
        "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
        encoding="utf-8",
    )
    return path


def load_values(tmp_path: Path, values: dict[str, str]) -> BootstrapConfig:
    return load_config(write_env_file(tmp_path / "local.env", values))


def assert_no_secret_values_in(message: str) -> None:
    for variable_name in SECRET_VARIABLES:
        assert VALID_VALUES[variable_name] not in message


def test_config_loads_valid_environment_and_hides_secrets(tmp_path: Path) -> None:
    config = load_values(tmp_path, dict(VALID_VALUES))

    assert config.env_file == tmp_path / "local.env"
    assert config.postgres_user == "medical_admin"
    assert config.postgres_password == "postgres-test-password"
    assert config.postgres_db == "postgres"
    assert config.auth_db_user == "auth_service"
    assert config.auth_db_password == "auth-test-password"
    assert config.users_db_user == "users_service"
    assert config.users_db_password == "users-test-password"
    assert config.doctors_db_user == "doctors_service"
    assert config.doctors_db_password == "doctors-test-password"

    rendered = repr(config)
    assert_no_secret_values_in(rendered)
    for secret_field in (
        "postgres_password=",
        "auth_db_password=",
        "users_db_password=",
        "doctors_db_password=",
    ):
        assert secret_field not in rendered


def test_config_accepts_mapping_through_validate_config(tmp_path: Path) -> None:
    config = validate_config(dict(VALID_VALUES), tmp_path / "direct.env")
    assert config.postgres_db == "postgres"
    assert config.doctors_db_user == "doctors_service"


def test_config_ignores_comments_and_blank_lines(tmp_path: Path) -> None:
    lines = ["# local configuration", ""]
    lines.extend(f"{key}={value}" for key, value in VALID_VALUES.items())
    env_file = tmp_path / "commented.env"
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    config = load_config(env_file)
    assert config.users_db_password == "users-test-password"


def test_config_preserves_literal_values_without_shell_expansion(tmp_path: Path) -> None:
    values = dict(VALID_VALUES)
    values["POSTGRES_PASSWORD"] = "literal-$HOME-${USER}-value"
    config = load_values(tmp_path, values)
    assert config.postgres_password == "literal-$HOME-${USER}-value"


def test_config_unquotes_environment_values(tmp_path: Path) -> None:
    values = dict(VALID_VALUES)
    values["POSTGRES_PASSWORD"] = '"quoted-test-password"'
    values["AUTH_DB_PASSWORD"] = "'single-quoted-test-password'"
    config = load_values(tmp_path, values)
    assert config.postgres_password == "quoted-test-password"
    assert config.auth_db_password == "single-quoted-test-password"


def test_config_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="environment file not found"):
        load_config(tmp_path / "missing.env")


@pytest.mark.parametrize(
    "line",
    [
        "POSTGRES_USER",
        "=value",
        "bad key=value",
        "1BAD=value",
    ],
)
def test_config_rejects_malformed_lines(tmp_path: Path, line: str) -> None:
    lines = [f"{key}={value}" for key, value in VALID_VALUES.items()]
    lines.append(line)
    env_file = tmp_path / "malformed.env"
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="malformed environment line"):
        load_config(env_file)


def test_config_rejects_duplicate_keys(tmp_path: Path) -> None:
    lines = [f"{key}={value}" for key, value in VALID_VALUES.items()]
    lines.append("POSTGRES_USER=medical_admin")
    env_file = tmp_path / "duplicate.env"
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="duplicate variable: POSTGRES_USER"):
        load_config(env_file)


@pytest.mark.parametrize("variable_name", REQUIRED_VARIABLES)
@pytest.mark.parametrize("broken_value", [None, ""], ids=["missing", "empty"])
def test_config_rejects_missing_or_empty_required_values(
    tmp_path: Path,
    variable_name: str,
    broken_value: str | None,
) -> None:
    values = dict(VALID_VALUES)
    if broken_value is None:
        del values[variable_name]
    else:
        values[variable_name] = broken_value

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    message = str(error_info.value)
    assert "missing required variable" in message
    assert variable_name in message
    assert_no_secret_values_in(message)


@pytest.mark.parametrize("variable_name", SECRET_VARIABLES)
def test_config_rejects_placeholder_secrets(tmp_path: Path, variable_name: str) -> None:
    values = dict(VALID_VALUES)
    placeholder = "change_me_canary_secret"
    values[variable_name] = placeholder

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    message = str(error_info.value)
    assert "placeholder secret must be replaced" in message
    assert variable_name in message
    assert placeholder not in message
    assert_no_secret_values_in(message)


def test_config_rejects_quoted_placeholder_secret(tmp_path: Path) -> None:
    values = dict(VALID_VALUES)
    values["AUTH_DB_PASSWORD"] = '"change_me_auth_password"'

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    message = str(error_info.value)
    assert "placeholder secret must be replaced" in message
    assert "AUTH_DB_PASSWORD" in message
    assert "change_me_auth_password" not in message


def test_config_rejects_duplicate_passwords(tmp_path: Path) -> None:
    values = dict(VALID_VALUES)
    values["AUTH_DB_PASSWORD"] = values["POSTGRES_PASSWORD"]

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    message = str(error_info.value)
    assert "duplicate database password" in message
    assert "POSTGRES_PASSWORD" in message
    assert "AUTH_DB_PASSWORD" in message
    assert_no_secret_values_in(message)


def test_config_rejects_duplicate_usernames(tmp_path: Path) -> None:
    values = dict(VALID_VALUES)
    values["AUTH_DB_USER"] = values["POSTGRES_USER"]

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    message = str(error_info.value)
    assert "duplicate database username" in message
    assert "POSTGRES_USER" in message
    assert "AUTH_DB_USER" in message
    assert_no_secret_values_in(message)


@pytest.mark.parametrize(
    ("variable_name", "invalid_value"),
    [
        ("POSTGRES_USER", "MedicalAdmin"),
        ("POSTGRES_DB", "bad-db"),
        ("AUTH_DB_USER", "1auth"),
        ("USERS_DB_USER", "user name"),
        ("DOCTORS_DB_USER", "a" * 64),
    ],
)
def test_config_rejects_invalid_identifiers(
    tmp_path: Path,
    variable_name: str,
    invalid_value: str,
) -> None:
    values = dict(VALID_VALUES)
    values[variable_name] = invalid_value

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    message = str(error_info.value)
    assert f"invalid identifier for {variable_name}" in message
    assert invalid_value not in message
    assert_no_secret_values_in(message)
