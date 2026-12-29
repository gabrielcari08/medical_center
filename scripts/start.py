"""Validación y arranque opcional de la infraestructura base."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Mapping, Sequence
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


class BootstrapError(RuntimeError):
    """Error controlado del arranque con código de salida asociado."""

    exit_code: int = 1


class ConfigurationError(BootstrapError):
    """La configuración local no cumple el contrato del arranque."""

    exit_code = 2


class PrerequisiteError(BootstrapError):
    """Falta un requisito previo para ejecutar el arranque."""

    exit_code = 2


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
