"""Validación y arranque opcional de la infraestructura base."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

REQUIRED_VARIABLES = (
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "AUTH_DB_USER",
    "AUTH_DB_PASSWORD",
    "USERS_DB_USER",
    "USERS_DB_PASSWORD",
    "DOCTORS_DB_USER",
    "DOCTORS_DB_PASSWORD",
)

SECRET_VARIABLES = (
    "POSTGRES_PASSWORD",
    "AUTH_DB_PASSWORD",
    "USERS_DB_PASSWORD",
    "DOCTORS_DB_PASSWORD",
)

USERNAME_VARIABLES = (
    "POSTGRES_USER",
    "AUTH_DB_USER",
    "USERS_DB_USER",
    "DOCTORS_DB_USER",
)

IDENTIFIER_VARIABLES = ("POSTGRES_DB", *USERNAME_VARIABLES)

ENV_KEY_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")
POSTGRES_IDENTIFIER_PATTERN = re.compile(r"^[a-z_][a-z0-9_]*$")
PLACEHOLDER_PREFIX = "change_me"
MAX_IDENTIFIER_LENGTH = 63

DOCKER_CLI_CHECK_COMMAND = ("docker", "--version")
DOCKER_DAEMON_CHECK_COMMAND = ("docker", "version", "--format", "{{.Server.Version}}")
DOCKER_COMPOSE_CHECK_COMMAND = ("docker", "compose", "version", "--short")

REPO_ROOT = Path(__file__).resolve().parents[1]


class BootstrapError(RuntimeError):
    """Error controlado del arranque con código de salida asociado."""

    exit_code: int = 1


class ConfigurationError(BootstrapError):
    """La configuración local no cumple el contrato del arranque."""

    exit_code = 2


class PrerequisiteError(BootstrapError):
    """Falta un requisito previo para ejecutar el arranque."""

    exit_code = 2


class StartupError(BootstrapError):
    """Docker Compose no pudo iniciar el servicio solicitado."""

    exit_code = 3


class ReadinessError(BootstrapError):
    """PostgreSQL no alcanzó el estado healthy dentro del límite."""

    exit_code = 3


@dataclass(frozen=True)
class CommandResult:
    """Resultado capturado de un comando externo."""

    return_code: int
    stdout: str
    stderr: str


class CommandRunner(Protocol):
    """Contrato mínimo para ejecutar comandos del sistema."""

    def run(
        self,
        command: Sequence[str],
        *,
        cwd: Path | None = None,
    ) -> CommandResult:
        """Ejecuta un comando y devuelve su resultado sin lanzar por código de salida."""
        ...


class SubprocessCommandRunner:
    """Implementación real basada en subprocess."""

    def run(
        self,
        command: Sequence[str],
        *,
        cwd: Path | None = None,
    ) -> CommandResult:
        executable = command[0] if command else ""
        try:
            completed = subprocess.run(
                list(command),
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except FileNotFoundError:
            return CommandResult(
                return_code=127,
                stdout="",
                stderr=f"command not found: {executable}",
            )
        except OSError as error:
            return CommandResult(
                return_code=126,
                stdout="",
                stderr=f"unable to execute command: {error.strerror or error}",
            )
        return CommandResult(
            return_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )


@dataclass(frozen=True)
class BootstrapConfig:
    """Configuración validada del entorno local."""

    env_file: Path
    postgres_user: str
    postgres_password: str = field(repr=False)
    postgres_db: str
    auth_db_user: str
    auth_db_password: str = field(repr=False)
    users_db_user: str
    users_db_password: str = field(repr=False)
    doctors_db_user: str
    doctors_db_password: str = field(repr=False)


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def _parse_env_file(env_file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        env_file.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "=" not in line:
            raise ConfigurationError(
                f"malformed environment line {line_number}: expected KEY=VALUE"
            )

        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not ENV_KEY_PATTERN.fullmatch(key):
            raise ConfigurationError(
                f"malformed environment line {line_number}: invalid variable name"
            )
        if key in values:
            raise ConfigurationError(f"duplicate variable: {key}")

        values[key] = _unquote(raw_value.strip())

    return values


def _validate_identifier(variable_name: str, value: str) -> None:
    if len(value) > MAX_IDENTIFIER_LENGTH:
        raise ConfigurationError(
            f"invalid identifier for {variable_name}: maximum length is "
            f"{MAX_IDENTIFIER_LENGTH} characters"
        )
    if not POSTGRES_IDENTIFIER_PATTERN.fullmatch(value):
        raise ConfigurationError(
            f"invalid identifier for {variable_name}: must match ^[a-z_][a-z0-9_]*$"
        )


def _validate_duplicates(
    variable_names: tuple[str, ...],
    kind: str,
    values: Mapping[str, str],
) -> None:
    seen: dict[str, str] = {}
    for variable_name in variable_names:
        value = values[variable_name]
        previous = seen.get(value)
        if previous is not None:
            raise ConfigurationError(f"duplicate {kind}: {previous} and {variable_name}")
        seen[value] = variable_name


def validate_config(
    values: Mapping[str, str],
    env_file: Path,
) -> BootstrapConfig:
    """Valida las variables obligatorias y construye la configuración inmutable."""
    for variable_name in REQUIRED_VARIABLES:
        value = values.get(variable_name)
        if value is None or value == "":
            raise ConfigurationError(f"missing required variable: {variable_name}")

    for variable_name in SECRET_VARIABLES:
        if values[variable_name].startswith(PLACEHOLDER_PREFIX):
            raise ConfigurationError(f"placeholder secret must be replaced: {variable_name}")

    for variable_name in IDENTIFIER_VARIABLES:
        _validate_identifier(variable_name, values[variable_name])

    _validate_duplicates(USERNAME_VARIABLES, "database username", values)
    _validate_duplicates(SECRET_VARIABLES, "database password", values)

    return BootstrapConfig(
        env_file=env_file,
        postgres_user=values["POSTGRES_USER"],
        postgres_password=values["POSTGRES_PASSWORD"],
        postgres_db=values["POSTGRES_DB"],
        auth_db_user=values["AUTH_DB_USER"],
        auth_db_password=values["AUTH_DB_PASSWORD"],
        users_db_user=values["USERS_DB_USER"],
        users_db_password=values["USERS_DB_PASSWORD"],
        doctors_db_user=values["DOCTORS_DB_USER"],
        doctors_db_password=values["DOCTORS_DB_PASSWORD"],
    )


def load_config(env_file: Path) -> BootstrapConfig:
    """Lee y valida el archivo de entorno local sin expansión de shell."""
    env_file = Path(env_file)
    if not env_file.is_file():
        raise ConfigurationError(f"environment file not found: {env_file}")
    try:
        values = _parse_env_file(env_file)
    except OSError as error:
        raise ConfigurationError(f"cannot read environment file: {env_file}") from error
    return validate_config(values, env_file)


def ensure_prerequisites(config: BootstrapConfig, runner: CommandRunner) -> None:
    """Comprueba Docker, el daemon y Docker Compose v2 antes de mutar recursos."""
    cli_result = runner.run(DOCKER_CLI_CHECK_COMMAND)
    if cli_result.return_code == 127:
        raise PrerequisiteError(
            f"Docker executable not found; cannot start environment from {config.env_file}"
        )
    if cli_result.return_code != 0:
        raise PrerequisiteError(
            "Docker executable is not available; verify the Docker CLI installation"
        )

    daemon_result = runner.run(DOCKER_DAEMON_CHECK_COMMAND)
    if daemon_result.return_code != 0:
        raise PrerequisiteError(
            "Docker daemon is not available or not responding; start Docker and retry"
        )

    compose_result = runner.run(DOCKER_COMPOSE_CHECK_COMMAND)
    if compose_result.return_code != 0:
        raise PrerequisiteError(
            "Docker Compose v2 is not available; install or enable the Compose v2 plugin"
        )

    compose_version = compose_result.stdout.strip().removeprefix("v")
    major_version = compose_version.split(".", 1)[0]
    if not major_version.isdigit() or int(major_version) < 2:
        raise PrerequisiteError(
            "Docker Compose v2 is required; the detected version is not compatible"
        )


def _compose_command(config: BootstrapConfig, *arguments: str) -> tuple[str, ...]:
    return (
        "docker",
        "compose",
        "--project-directory",
        str(REPO_ROOT),
        "--env-file",
        str(config.env_file.resolve()),
        *arguments,
    )


def compose_up_postgres(config: BootstrapConfig, runner: CommandRunner) -> None:
    """Inicia únicamente el servicio postgres en segundo plano."""
    command = _compose_command(config, "up", "-d", "postgres")
    result = runner.run(command)
    if result.return_code != 0:
        raise StartupError(
            f"Docker Compose failed to start PostgreSQL (exit code {result.return_code})"
        )


def _parse_compose_ps_output(output: str) -> list[dict[str, object]]:
    text = output.strip()
    if not text:
        return []

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        entries: list[dict[str, object]] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as error:
                raise ReadinessError("unable to parse PostgreSQL health status") from error
            if isinstance(entry, dict):
                entries.append(entry)
        return entries

    if isinstance(parsed, list):
        return [entry for entry in parsed if isinstance(entry, dict)]
    if isinstance(parsed, dict):
        return [parsed]
    raise ReadinessError("unable to parse PostgreSQL health status")


def _postgres_health_state(
    entries: Sequence[Mapping[str, object]],
) -> tuple[str, str]:
    labeled_entries = [entry for entry in entries if "Service" in entry]
    if labeled_entries:
        postgres_entries = [
            entry
            for entry in labeled_entries
            if str(entry.get("Service", "")).strip().lower() == "postgres"
        ]
    else:
        postgres_entries = list(entries)

    if not postgres_entries:
        return "missing", ""

    entry = postgres_entries[0]
    state = str(entry.get("State", "")).strip().lower()
    health = str(entry.get("Health", "")).strip().lower()
    status = str(entry.get("Status", "")).strip().lower()

    if not state:
        if status.startswith("up"):
            state = "running"
        elif status.startswith("exited"):
            state = "exited"
        elif status.startswith("created"):
            state = "created"
        elif status.startswith("restarting"):
            state = "restarting"
        elif status.startswith("dead"):
            state = "dead"

    if not health:
        if "(healthy)" in status:
            health = "healthy"
        elif "(unhealthy)" in status:
            health = "unhealthy"
        elif "health: starting" in status or "(starting)" in status:
            health = "starting"

    return state, health


def wait_for_postgres_healthy(
    config: BootstrapConfig,
    runner: CommandRunner,
    timeout_seconds: float = 60,
    poll_interval_seconds: float = 1,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Espera hasta el límite indicado a que PostgreSQL reporte healthy."""
    deadline = clock() + timeout_seconds
    command = _compose_command(
        config,
        "ps",
        "--all",
        "--format",
        "json",
        "postgres",
    )

    while True:
        if clock() >= deadline:
            raise ReadinessError(
                f"PostgreSQL did not become healthy within {timeout_seconds:g} seconds"
            )

        result = runner.run(command)
        if result.return_code != 0:
            raise ReadinessError("PostgreSQL health check failed: unable to query container status")

        entries = _parse_compose_ps_output(result.stdout)
        state, health = _postgres_health_state(entries)

        if state == "missing":
            raise ReadinessError("PostgreSQL container was not found after startup")
        if state in {"exited", "dead"}:
            raise ReadinessError(
                f"PostgreSQL container exited before becoming healthy (state: {state})"
            )
        if health == "unhealthy":
            raise ReadinessError("PostgreSQL became unhealthy before becoming ready")
        if health == "healthy":
            return

        remaining = deadline - clock()
        if remaining <= 0:
            raise ReadinessError(
                f"PostgreSQL did not become healthy within {timeout_seconds:g} seconds"
            )
        sleep(min(poll_interval_seconds, remaining))


def cleanup_failed_attempt(config: BootstrapConfig, runner: CommandRunner) -> None:
    """Detiene los recursos del intento sin eliminar el volumen persistente."""
    command = _compose_command(config, "down")
    try:
        result = runner.run(command)
    except Exception as error:
        print(
            f"Warning: cleanup failed ({type(error).__name__}); PostgreSQL resources may remain",
            file=sys.stderr,
        )
        return

    if result.return_code != 0:
        print(
            f"Warning: cleanup failed with exit code {result.return_code}; "
            "PostgreSQL resources may remain",
            file=sys.stderr,
        )


def start_base_environment(
    config: BootstrapConfig,
    runner: CommandRunner,
    timeout_seconds: float = 60,
    poll_interval_seconds: float = 1,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Ejecuta el arranque completo y devuelve el código de salida documentado."""
    compose_attempted = False
    try:
        print("Checking Docker prerequisites...")
        ensure_prerequisites(config, runner)
        print("Starting PostgreSQL service...")
        compose_attempted = True
        compose_up_postgres(config, runner)
        print("Waiting for PostgreSQL to become healthy...")
        wait_for_postgres_healthy(
            config,
            runner,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
            clock=clock,
            sleep=sleep,
        )
        print("PostgreSQL is healthy.")
        return 0
    except BootstrapError as error:
        print(f"Error: {error}", file=sys.stderr)
        if compose_attempted:
            cleanup_failed_attempt(config, runner)
        return error.exit_code
    except Exception as error:
        print(
            f"Unexpected startup error: {type(error).__name__}",
            file=sys.stderr,
        )
        if compose_attempted:
            cleanup_failed_attempt(config, runner)
        return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts/start.py",
        description="Validate local configuration and start only the PostgreSQL base service.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="Path to the local environment file (default: repository-root .env).",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: CommandRunner | None = None,
) -> int:
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    env_file: Path = arguments.env_file

    try:
        config = load_config(env_file)
    except BootstrapError as error:
        print(f"Error: {error}", file=sys.stderr)
        return error.exit_code
    except Exception as error:
        print(f"Unexpected startup error: {type(error).__name__}", file=sys.stderr)
        return 1

    print("Configuration validated.")
    active_runner = runner if runner is not None else SubprocessCommandRunner()
    return start_base_environment(config, active_runner)


if __name__ == "__main__":
    raise SystemExit(main())
