"""Pruebas unitarias del arranque opcional de infraestructura."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from scripts.start import (
    DOCKER_CLI_CHECK_COMMAND,
    DOCKER_COMPOSE_CHECK_COMMAND,
    DOCKER_DAEMON_CHECK_COMMAND,
    REPO_ROOT,
    REQUIRED_VARIABLES,
    SECRET_VARIABLES,
    BootstrapConfig,
    CommandResult,
    ConfigurationError,
    PrerequisiteError,
    ReadinessError,
    StartupError,
    SubprocessCommandRunner,
    cleanup_failed_attempt,
    compose_up_postgres,
    ensure_prerequisites,
    load_config,
    main,
    start_base_environment,
    validate_config,
    wait_for_postgres_healthy,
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

CANARY_PLACEHOLDER = "change_me_canary_secret"
CANARY_VALUES = {
    **VALID_VALUES,
    "POSTGRES_PASSWORD": "canary-postgres-password-9f3a",
    "AUTH_DB_PASSWORD": "canary-auth-password-4c7e",
    "USERS_DB_PASSWORD": "canary-users-password-2d8b",
    "DOCTORS_DB_PASSWORD": "canary-doctors-password-6a1f",
}
CANARY_SECRETS = tuple(CANARY_VALUES[variable_name] for variable_name in SECRET_VARIABLES)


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


@dataclass
class SequenceCommandRunner:
    responses: dict[tuple[str, ...], list[CommandResult]]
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
        results = self.responses.get(key)
        if not results:
            return CommandResult(1, "", "unexpected command")
        if len(results) > 1:
            return results.pop(0)
        return results[0]


@dataclass
class FakeClock:
    now: float = 0.0
    sleeps: list[float] = field(default_factory=list)

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def compose_ps_output(
    *,
    state: str = "running",
    health: str = "starting",
    service: str = "postgres",
) -> str:
    payload = {
        "Service": service,
        "State": state,
        "Health": health,
        "Status": "Up 1 second",
    }
    return json.dumps(payload) + "\n"


def expected_compose_command(
    config: BootstrapConfig,
    *arguments: str,
) -> tuple[str, ...]:
    return (
        "docker",
        "compose",
        "--project-directory",
        str(REPO_ROOT),
        "--env-file",
        str(config.env_file.resolve()),
        *arguments,
    )


def base_start_responses(
    config: BootstrapConfig,
    *,
    health_results: list[CommandResult],
    up_result: CommandResult | None = None,
    down_result: CommandResult | None = None,
) -> dict[tuple[str, ...], list[CommandResult]]:
    responses = {command: [result] for command, result in healthy_prerequisite_responses().items()}
    responses[expected_compose_command(config, "up", "-d", "postgres")] = [
        up_result if up_result is not None else CommandResult(0, "", "")
    ]
    responses[expected_compose_command(config, "ps", "--all", "--format", "json", "postgres")] = (
        health_results
    )
    responses[expected_compose_command(config, "down")] = [
        down_result if down_result is not None else CommandResult(0, "", "")
    ]
    return responses


def assert_down_without_volumes(command: tuple[str, ...]) -> None:
    assert command[-1] == "down"
    assert "--volumes" not in command
    assert "-v" not in command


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


def assert_no_canary_values_in(message: str) -> None:
    for secret in CANARY_SECRETS:
        assert secret not in message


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


def test_compose_up_postgres_uses_explicit_compose_context(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    runner = FakeCommandRunner({up_command: CommandResult(0, "", "")})

    compose_up_postgres(config, runner)

    assert runner.calls == [up_command]
    assert up_command[-3:] == ("up", "-d", "postgres")
    assert "--project-directory" in up_command
    assert str(REPO_ROOT) in up_command
    assert "--env-file" in up_command
    assert str(config.env_file.resolve()) in up_command


def test_compose_up_failure_raises_startup_error_without_retry(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    runner = FakeCommandRunner({up_command: CommandResult(1, "", "compose failed")})

    with pytest.raises(StartupError) as error_info:
        compose_up_postgres(config, runner)

    assert error_info.value.exit_code == 3
    assert "PostgreSQL" in str(error_info.value)
    assert runner.calls == [up_command]


def test_health_poll_command_uses_explicit_compose_context(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        {
            health_command: [
                CommandResult(0, compose_ps_output(health="healthy"), ""),
            ],
        },
    )
    clock = FakeClock()

    wait_for_postgres_healthy(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert runner.calls == [health_command]
    assert clock.sleeps == []
    assert clock.now == 0.0


def test_health_polls_until_healthy_with_one_second_interval(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        {
            health_command: [
                CommandResult(0, compose_ps_output(), ""),
                CommandResult(0, compose_ps_output(), ""),
                CommandResult(0, compose_ps_output(health="healthy"), ""),
            ],
        },
    )
    clock = FakeClock()

    wait_for_postgres_healthy(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert runner.calls == [health_command, health_command, health_command]
    assert clock.sleeps == [1.0, 1.0]
    assert clock.now == 2.0


def test_health_timeout_raises_readiness_error_after_sixty_seconds(
    tmp_path: Path,
) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        {health_command: [CommandResult(0, compose_ps_output(), "")]},
    )
    clock = FakeClock()

    with pytest.raises(ReadinessError) as error_info:
        wait_for_postgres_healthy(
            config,
            runner,
            clock=clock.clock,
            sleep=clock.sleep,
        )

    assert error_info.value.exit_code == 3
    assert "within 60 seconds" in str(error_info.value)
    assert clock.now == 60.0
    assert clock.sleeps == [1.0] * 60
    assert runner.calls == [health_command] * 60


def test_health_fails_promptly_when_container_exits_before_healthy(
    tmp_path: Path,
) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        {
            health_command: [
                CommandResult(0, compose_ps_output(state="exited", health=""), ""),
            ],
        },
    )
    clock = FakeClock()

    with pytest.raises(ReadinessError) as error_info:
        wait_for_postgres_healthy(
            config,
            runner,
            clock=clock.clock,
            sleep=clock.sleep,
        )

    assert error_info.value.exit_code == 3
    assert "exited before becoming healthy" in str(error_info.value)
    assert runner.calls == [health_command]
    assert clock.sleeps == []
    assert clock.now == 0.0


def test_health_fails_promptly_when_container_is_unhealthy(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        {
            health_command: [
                CommandResult(0, compose_ps_output(health="unhealthy"), ""),
            ],
        },
    )
    clock = FakeClock()

    with pytest.raises(ReadinessError) as error_info:
        wait_for_postgres_healthy(
            config,
            runner,
            clock=clock.clock,
            sleep=clock.sleep,
        )

    assert error_info.value.exit_code == 3
    assert "unhealthy" in str(error_info.value)
    assert runner.calls == [health_command]
    assert clock.sleeps == []


def test_health_query_failure_raises_readiness_error(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        {health_command: [CommandResult(1, "", "compose ps failed")]},
    )
    clock = FakeClock()

    with pytest.raises(ReadinessError) as error_info:
        wait_for_postgres_healthy(
            config,
            runner,
            clock=clock.clock,
            sleep=clock.sleep,
        )

    assert error_info.value.exit_code == 3
    assert "health check failed" in str(error_info.value)
    assert runner.calls == [health_command]
    assert clock.sleeps == []


def test_health_accepts_json_array_output(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    entries = [
        {"Service": "postgres", "State": "running", "Health": "healthy"},
    ]
    runner = SequenceCommandRunner(
        {health_command: [CommandResult(0, json.dumps(entries), "")]},
    )
    clock = FakeClock()

    wait_for_postgres_healthy(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert runner.calls == [health_command]
    assert clock.sleeps == []


def test_cleanup_not_called_when_base_environment_becomes_healthy(
    tmp_path: Path,
) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    health_results = [CommandResult(0, compose_ps_output(health="healthy"), "")]
    runner = SequenceCommandRunner(
        base_start_responses(config, health_results=health_results),
    )
    clock = FakeClock()

    exit_code = start_base_environment(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert exit_code == 0
    assert runner.calls.count(up_command) == 1
    assert down_command not in runner.calls
    assert clock.sleeps == []


def test_timeout_cleanup_runs_down_without_volumes_after_one_up_attempt(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[CommandResult(0, compose_ps_output(), "")],
        ),
    )
    clock = FakeClock()

    exit_code = start_base_environment(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert exit_code == 3
    assert clock.now == 60.0
    assert clock.sleeps == [1.0] * 60
    assert runner.calls.count(up_command) == 1
    assert runner.calls.count(health_command) == 60
    assert runner.calls.count(down_command) == 1
    assert runner.calls[-1] == down_command
    assert_down_without_volumes(down_command)
    assert "within 60 seconds" in capsys.readouterr().err


def test_early_exit_cleanup_runs_down_without_volumes_after_one_up_attempt(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[
                CommandResult(0, compose_ps_output(state="exited", health=""), ""),
            ],
        ),
    )
    clock = FakeClock()

    exit_code = start_base_environment(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert exit_code == 3
    assert runner.calls.count(up_command) == 1
    assert runner.calls.count(down_command) == 1
    assert runner.calls[-1] == down_command
    assert_down_without_volumes(down_command)
    assert clock.sleeps == []
    assert "exited before becoming healthy" in capsys.readouterr().err


def test_cleanup_failure_does_not_mask_early_exit_exit_code(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[
                CommandResult(0, compose_ps_output(state="exited", health=""), ""),
            ],
            down_result=CommandResult(1, "", "down failed"),
        ),
    )
    clock = FakeClock()

    exit_code = start_base_environment(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert exit_code == 3
    assert runner.calls.count(up_command) == 1
    assert runner.calls.count(down_command) == 1
    assert runner.calls[-1] == down_command
    assert_down_without_volumes(down_command)
    error_output = capsys.readouterr().err
    assert "exited before becoming healthy" in error_output
    assert "cleanup failed with exit code 1" in error_output


def test_cleanup_after_compose_up_failure_returns_3(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[CommandResult(0, compose_ps_output(health="healthy"), "")],
            up_result=CommandResult(1, "", "compose failed"),
        ),
    )
    clock = FakeClock()

    exit_code = start_base_environment(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert exit_code == 3
    assert runner.calls.count(up_command) == 1
    assert runner.calls.count(down_command) == 1
    assert runner.calls[-1] == down_command
    assert_down_without_volumes(down_command)
    assert health_command not in runner.calls
    assert "Docker Compose failed to start PostgreSQL" in capsys.readouterr().err


def test_cleanup_not_called_when_preflight_fails(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    responses = base_start_responses(
        config,
        health_results=[CommandResult(0, compose_ps_output(health="healthy"), "")],
    )
    responses[DOCKER_COMPOSE_CHECK_COMMAND] = [
        CommandResult(1, "", "compose unavailable"),
    ]
    runner = SequenceCommandRunner(responses)
    clock = FakeClock()

    exit_code = start_base_environment(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    assert exit_code == 2
    assert up_command not in runner.calls
    assert down_command not in runner.calls
    assert runner.calls == [
        DOCKER_CLI_CHECK_COMMAND,
        DOCKER_DAEMON_CHECK_COMMAND,
        DOCKER_COMPOSE_CHECK_COMMAND,
    ]


def test_cleanup_after_unexpected_failure_returns_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = make_config(tmp_path)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[CommandResult(0, compose_ps_output(health="healthy"), "")],
        ),
    )

    def raise_unexpected(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise RuntimeError("canary-unexpected-secret")

    monkeypatch.setattr("scripts.start.wait_for_postgres_healthy", raise_unexpected)

    exit_code = start_base_environment(config, runner)

    assert exit_code == 1
    assert runner.calls.count(up_command) == 1
    assert runner.calls.count(down_command) == 1
    assert runner.calls[-1] == down_command
    assert_down_without_volumes(down_command)
    error_output = capsys.readouterr().err
    assert "Unexpected startup error: RuntimeError" in error_output
    assert "canary-unexpected-secret" not in error_output


def test_configuration_exception_hides_secret_canaries(tmp_path: Path) -> None:
    values = dict(CANARY_VALUES)
    values["AUTH_DB_PASSWORD"] = values["POSTGRES_PASSWORD"]

    with pytest.raises(ConfigurationError) as error_info:
        load_values(tmp_path, values)

    assert_no_canary_values_in(str(error_info.value))


@pytest.mark.parametrize(
    "scenario",
    [
        "missing_file",
        "malformed_line",
        "duplicate_key",
        "missing_required_value",
        "empty_required_value",
        "placeholder_secret",
        "duplicate_password",
        "duplicate_username",
        "invalid_identifier",
    ],
)
def test_main_config_preflight_failures_start_nothing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    scenario: str,
) -> None:
    env_file = tmp_path / "local.env"
    values = dict(CANARY_VALUES)
    placeholder_used = False

    if scenario == "missing_file":
        env_file = tmp_path / "missing.env"
    else:
        if scenario == "missing_required_value":
            del values["POSTGRES_DB"]
        elif scenario == "empty_required_value":
            values["POSTGRES_DB"] = ""
        elif scenario == "placeholder_secret":
            values["AUTH_DB_PASSWORD"] = CANARY_PLACEHOLDER
            placeholder_used = True
        elif scenario == "duplicate_password":
            values["USERS_DB_PASSWORD"] = values["POSTGRES_PASSWORD"]
        elif scenario == "duplicate_username":
            values["AUTH_DB_USER"] = values["POSTGRES_USER"]
        elif scenario == "invalid_identifier":
            values["USERS_DB_USER"] = "Bad-Identifier"

        if scenario in {"malformed_line", "duplicate_key"}:
            lines = [f"{key}={value}" for key, value in values.items()]
            if scenario == "malformed_line":
                lines.append("POSTGRES_USER")
            else:
                lines.append(f"POSTGRES_USER={values['POSTGRES_USER']}")
            env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            write_env_file(env_file, values)

    runner = FakeCommandRunner({})
    exit_code = main(["--env-file", str(env_file)], runner=runner)

    assert exit_code == 2
    assert runner.calls == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Error:" in captured.err
    assert_no_canary_values_in(captured.out + captured.err)
    if placeholder_used:
        assert CANARY_PLACEHOLDER not in captured.err


@pytest.mark.parametrize(
    ("failed_command", "result", "error_fragment"),
    [
        (
            DOCKER_CLI_CHECK_COMMAND,
            CommandResult(127, "", f"missing {CANARY_SECRETS[0]}"),
            "Docker executable not found",
        ),
        (
            DOCKER_CLI_CHECK_COMMAND,
            CommandResult(1, "", f"failure {CANARY_SECRETS[0]}"),
            "Docker executable is not available",
        ),
        (
            DOCKER_DAEMON_CHECK_COMMAND,
            CommandResult(1, "", f"failure {CANARY_SECRETS[1]}"),
            "Docker daemon is not available",
        ),
        (
            DOCKER_COMPOSE_CHECK_COMMAND,
            CommandResult(1, "", f"failure {CANARY_SECRETS[2]}"),
            "Docker Compose v2 is not available",
        ),
        (
            DOCKER_COMPOSE_CHECK_COMMAND,
            CommandResult(0, "1.29.2\n", f"failure {CANARY_SECRETS[3]}"),
            "Docker Compose v2 is required",
        ),
        (
            DOCKER_COMPOSE_CHECK_COMMAND,
            CommandResult(0, "not-a-version\n", f"failure {CANARY_SECRETS[0]}"),
            "Docker Compose v2 is required",
        ),
    ],
    ids=[
        "missing_docker_executable",
        "docker_cli_failure",
        "docker_daemon_unavailable",
        "docker_compose_unavailable",
        "docker_compose_v1",
        "docker_compose_invalid_version",
    ],
)
def test_main_prerequisite_preflight_failures_start_nothing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    failed_command: tuple[str, ...],
    result: CommandResult,
    error_fragment: str,
) -> None:
    env_file = write_env_file(tmp_path / "local.env", CANARY_VALUES)
    responses = healthy_prerequisite_responses()
    responses[failed_command] = result
    runner = FakeCommandRunner(responses)

    exit_code = main(["--env-file", str(env_file)], runner=runner)

    assert exit_code == 2
    assert_no_compose_mutation(runner)
    assert all(
        command
        in {
            DOCKER_CLI_CHECK_COMMAND,
            DOCKER_DAEMON_CHECK_COMMAND,
            DOCKER_COMPOSE_CHECK_COMMAND,
        }
        for command in runner.calls
    )
    captured = capsys.readouterr()
    assert "Configuration validated." in captured.out
    assert error_fragment in captured.err
    assert_no_canary_values_in(captured.out + captured.err)


def test_main_success_path_from_configuration_to_healthy_postgres(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = write_env_file(tmp_path / "local.env", CANARY_VALUES)
    config = load_config(env_file)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    health_command = expected_compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )
    down_command = expected_compose_command(config, "down")
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[CommandResult(0, compose_ps_output(health="healthy"), "")],
        ),
    )

    exit_code = main(["--env-file", str(env_file)], runner=runner)

    assert exit_code == 0
    assert runner.calls == [
        DOCKER_CLI_CHECK_COMMAND,
        DOCKER_DAEMON_CHECK_COMMAND,
        DOCKER_COMPOSE_CHECK_COMMAND,
        up_command,
        health_command,
    ]
    assert runner.calls.count(up_command) == 1
    assert down_command not in runner.calls

    captured = capsys.readouterr()
    assert captured.err == ""
    for message in (
        "Configuration validated.",
        "Checking Docker prerequisites...",
        "Starting PostgreSQL service...",
        "Waiting for PostgreSQL to become healthy...",
        "PostgreSQL is healthy.",
    ):
        assert message in captured.out
    assert_no_canary_values_in(captured.out + captured.err)
    assert_no_canary_values_in(repr(config))


def test_main_early_exit_returns_3_cleans_up_and_hides_secrets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = write_env_file(tmp_path / "local.env", CANARY_VALUES)
    config = load_config(env_file)
    up_command = expected_compose_command(config, "up", "-d", "postgres")
    down_command = expected_compose_command(config, "down")
    runner = SequenceCommandRunner(
        base_start_responses(
            config,
            health_results=[
                CommandResult(0, compose_ps_output(state="exited", health=""), ""),
            ],
        ),
    )

    exit_code = main(["--env-file", str(env_file)], runner=runner)

    assert exit_code == 3
    assert runner.calls.count(up_command) == 1
    assert runner.calls.count(down_command) == 1
    assert runner.calls[-1] == down_command
    assert_down_without_volumes(down_command)

    captured = capsys.readouterr()
    assert "PostgreSQL is healthy." not in captured.out
    assert "exited before becoming healthy" in captured.err
    assert_no_canary_values_in(captured.out + captured.err)


def test_compose_commands_match_manual_command_contract(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manual_prefix = (
        "docker",
        "compose",
        "--project-directory",
        str(REPO_ROOT),
        "--env-file",
        str(config.env_file.resolve()),
    )
    manual_up = (*manual_prefix, "up", "-d", "postgres")
    manual_health = (*manual_prefix, "ps", "--all", "--format", "json", "postgres")
    manual_down = (*manual_prefix, "down")
    runner = SequenceCommandRunner(
        {
            manual_up: [CommandResult(0, "", "")],
            manual_health: [
                CommandResult(0, compose_ps_output(health="healthy"), ""),
            ],
            manual_down: [CommandResult(0, "", "")],
        },
    )
    clock = FakeClock()

    compose_up_postgres(config, runner)
    wait_for_postgres_healthy(
        config,
        runner,
        clock=clock.clock,
        sleep=clock.sleep,
    )
    cleanup_failed_attempt(config, runner)

    assert runner.calls == [manual_up, manual_health, manual_down]
    assert manual_up[-3:] == ("up", "-d", "postgres")
    assert_down_without_volumes(manual_down)
    assert "--project-directory" in manual_prefix
    assert "--env-file" in manual_prefix
