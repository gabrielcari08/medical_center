"""Pruebas unitarias del arranque opcional de infraestructura."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from scripts.start import (
    DOCKER_CLI_CHECK_COMMAND,
    DOCKER_COMPOSE_CHECK_COMMAND,
    DOCKER_DAEMON_CHECK_COMMAND,
    REQUIRED_VARIABLES,
    SECRET_VARIABLES,
    BootstrapConfig,
    CommandResult,
    ConfigurationError,
    PrerequisiteError,
    SubprocessCommandRunner,
    ensure_prerequisites,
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


@dataclass
class FakeCommandRunner:
    responses: dict[tuple[str, ...], CommandResult]
    calls: list[tuple[str, ...]] = field(default_factory=list)

    def run(
        self,
        command: Sequence[str],
        *,
        cwd: Path | None = None,
    ) -> CommandResult:
        del cwd
        key = tuple(command)
        self.calls.append(key)
        return self.responses.get(key, CommandResult(1, "", "unexpected command"))


def healthy_prerequisite_responses() -> dict[tuple[str, ...], CommandResult]:
    return {
        DOCKER_CLI_CHECK_COMMAND: CommandResult(0, "Docker version 27.0.0\n", ""),
        DOCKER_DAEMON_CHECK_COMMAND: CommandResult(0, "27.0.0\n", ""),
        DOCKER_COMPOSE_CHECK_COMMAND: CommandResult(0, "2.34.0\n", ""),
    }


def make_config(tmp_path: Path) -> BootstrapConfig:
    return validate_config(dict(VALID_VALUES), tmp_path / "local.env")


def assert_no_compose_mutation(runner: FakeCommandRunner) -> None:
    for command in runner.calls:
        assert "up" not in command
        assert "down" not in command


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


def test_prerequisite_checks_pass_in_order(tmp_path: Path) -> None:
    runner = FakeCommandRunner(healthy_prerequisite_responses())
    ensure_prerequisites(make_config(tmp_path), runner)

    assert runner.calls == [
        DOCKER_CLI_CHECK_COMMAND,
        DOCKER_DAEMON_CHECK_COMMAND,
        DOCKER_COMPOSE_CHECK_COMMAND,
    ]
    assert_no_compose_mutation(runner)


def test_prerequisite_missing_docker_executable(tmp_path: Path) -> None:
    responses = healthy_prerequisite_responses()
    responses[DOCKER_CLI_CHECK_COMMAND] = CommandResult(127, "", "command not found")
    runner = FakeCommandRunner(responses)

    with pytest.raises(PrerequisiteError) as error_info:
        ensure_prerequisites(make_config(tmp_path), runner)

    assert error_info.value.exit_code == 2
    assert "Docker executable not found" in str(error_info.value)
    assert runner.calls == [DOCKER_CLI_CHECK_COMMAND]
    assert_no_compose_mutation(runner)


def test_prerequisite_docker_cli_failure(tmp_path: Path) -> None:
    responses = healthy_prerequisite_responses()
    responses[DOCKER_CLI_CHECK_COMMAND] = CommandResult(1, "", "unexpected failure")
    runner = FakeCommandRunner(responses)

    with pytest.raises(PrerequisiteError) as error_info:
        ensure_prerequisites(make_config(tmp_path), runner)

    assert error_info.value.exit_code == 2
    assert "Docker executable is not available" in str(error_info.value)
    assert runner.calls == [DOCKER_CLI_CHECK_COMMAND]
    assert_no_compose_mutation(runner)


def test_prerequisite_docker_daemon_unavailable(tmp_path: Path) -> None:
    responses = healthy_prerequisite_responses()
    responses[DOCKER_DAEMON_CHECK_COMMAND] = CommandResult(
        1,
        "",
        "Cannot connect to the Docker daemon",
    )
    runner = FakeCommandRunner(responses)

    with pytest.raises(PrerequisiteError) as error_info:
        ensure_prerequisites(make_config(tmp_path), runner)

    assert error_info.value.exit_code == 2
    assert "Docker daemon is not available" in str(error_info.value)
    assert runner.calls == [
        DOCKER_CLI_CHECK_COMMAND,
        DOCKER_DAEMON_CHECK_COMMAND,
    ]
    assert_no_compose_mutation(runner)


def test_prerequisite_docker_compose_unavailable(tmp_path: Path) -> None:
    responses = healthy_prerequisite_responses()
    responses[DOCKER_COMPOSE_CHECK_COMMAND] = CommandResult(
        1,
        "",
        "docker: unknown command: compose",
    )
    runner = FakeCommandRunner(responses)

    with pytest.raises(PrerequisiteError) as error_info:
        ensure_prerequisites(make_config(tmp_path), runner)

    assert error_info.value.exit_code == 2
    assert "Docker Compose v2 is not available" in str(error_info.value)
    assert runner.calls == [
        DOCKER_CLI_CHECK_COMMAND,
        DOCKER_DAEMON_CHECK_COMMAND,
        DOCKER_COMPOSE_CHECK_COMMAND,
    ]
    assert_no_compose_mutation(runner)


def test_prerequisite_docker_compose_v1_is_rejected(tmp_path: Path) -> None:
    responses = healthy_prerequisite_responses()
    responses[DOCKER_COMPOSE_CHECK_COMMAND] = CommandResult(0, "1.29.2\n", "")
    runner = FakeCommandRunner(responses)

    with pytest.raises(PrerequisiteError) as error_info:
        ensure_prerequisites(make_config(tmp_path), runner)

    assert error_info.value.exit_code == 2
    assert "Docker Compose v2 is required" in str(error_info.value)
    assert_no_compose_mutation(runner)


def test_prerequisite_docker_compose_invalid_version_is_rejected(tmp_path: Path) -> None:
    responses = healthy_prerequisite_responses()
    responses[DOCKER_COMPOSE_CHECK_COMMAND] = CommandResult(0, "unknown\n", "")
    runner = FakeCommandRunner(responses)

    with pytest.raises(PrerequisiteError) as error_info:
        ensure_prerequisites(make_config(tmp_path), runner)

    assert error_info.value.exit_code == 2
    assert "Docker Compose v2 is required" in str(error_info.value)
    assert_no_compose_mutation(runner)


def test_prerequisite_subprocess_runner_captures_output_and_exit_code(
    tmp_path: Path,
) -> None:
    runner = SubprocessCommandRunner()

    success = runner.run((sys.executable, "-c", "print('ready')"))
    assert success.return_code == 0
    assert success.stdout.strip() == "ready"
    assert success.stderr == ""

    failure = runner.run((sys.executable, "-c", "raise SystemExit(7)"))
    assert failure.return_code == 7

    current_directory = runner.run(
        (sys.executable, "-c", "import os; print(os.getcwd())"),
        cwd=tmp_path,
    )
    assert current_directory.return_code == 0
    assert Path(current_directory.stdout.strip()).resolve() == tmp_path.resolve()


def test_prerequisite_subprocess_runner_reports_missing_executable(tmp_path: Path) -> None:
    missing_executable = tmp_path / "missing-docker-executable"
    result = SubprocessCommandRunner().run((str(missing_executable),))

    assert result.return_code == 127
    assert "command not found" in result.stderr
