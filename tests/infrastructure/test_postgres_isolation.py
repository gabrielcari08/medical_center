"""Pruebas de contrato e integración de la infraestructura PostgreSQL."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MAIN_PROJECT_NAME = "medical-center"
ISOLATED_PROJECT_PREFIX = "medical-center-test-"
SERVICE_DATABASES = ("auth_db", "users_db", "doctors_db")
SERVICE_CREDENTIALS = (
    ("auth_db", "AUTH_DB_USER", "AUTH_DB_PASSWORD"),
    ("users_db", "USERS_DB_USER", "USERS_DB_PASSWORD"),
    ("doctors_db", "DOCTORS_DB_USER", "DOCTORS_DB_PASSWORD"),
)

pytestmark = pytest.mark.integration


@dataclass
class IsolatedEnvironment:
    project_name: str
    env_file: Path
    values: dict[str, str] = field(repr=False)


def build_test_env() -> dict[str, str]:
    passwords: list[str] = []
    while len(passwords) < 4:
        candidate = secrets.token_urlsafe(24)
        if candidate not in passwords:
            passwords.append(candidate)

    return {
        "POSTGRES_USER": "medical_admin",
        "POSTGRES_PASSWORD": passwords[0],
        "POSTGRES_DB": "postgres",
        "AUTH_DB_USER": "auth_service",
        "AUTH_DB_PASSWORD": passwords[1],
        "USERS_DB_USER": "users_service",
        "USERS_DB_PASSWORD": passwords[2],
        "DOCTORS_DB_USER": "doctors_service",
        "DOCTORS_DB_PASSWORD": passwords[3],
    }


def write_env_file(path: Path, values: Mapping[str, str]) -> Path:
    """Escribe variables KEY=VALUE sin expandir el shell."""
    path.write_text(
        "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
        encoding="utf-8",
    )
    return path


def write_test_env(path: Path) -> Path:
    return write_env_file(path, build_test_env())


def docker_executable() -> str:
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("docker is not available")
    return docker


def docker_compose_executable() -> str:
    docker = docker_executable()
    result = subprocess.run(
        [docker, "compose", "version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip("docker compose is not available")
    return docker


def run_compose(
    project_name: str,
    env_file: Path,
    *arguments: str,
    process_env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    docker = docker_compose_executable()
    return subprocess.run(
        [
            docker,
            "compose",
            "--project-name",
            project_name,
            "--project-directory",
            str(REPO_ROOT),
            "--env-file",
            str(env_file),
            *arguments,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=process_env,
    )


def run_compose_for(
    environment: IsolatedEnvironment,
    *arguments: str,
    process_env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return run_compose(
        environment.project_name,
        environment.env_file,
        *arguments,
        process_env=process_env,
    )


def assert_isolated_project_name(project_name: str) -> None:
    """Impide operar sobre el proyecto principal o nombres no aislados."""
    if project_name == MAIN_PROJECT_NAME or not project_name.startswith(ISOLATED_PROJECT_PREFIX):
        raise ValueError("Refusing to operate on a non-isolated Compose project")
    if not project_name.removeprefix(ISOLATED_PROJECT_PREFIX):
        raise ValueError("Isolated Compose project name requires a unique suffix")


def create_isolated_environment(
    tmp_path: Path,
    label: str = "run",
) -> IsolatedEnvironment:
    values = build_test_env()
    env_file = write_env_file(tmp_path / f"{label}.env", values)
    project_name = f"{ISOLATED_PROJECT_PREFIX}{label}-{uuid.uuid4().hex[:8]}"
    assert_isolated_project_name(project_name)
    return IsolatedEnvironment(
        project_name=project_name,
        env_file=env_file,
        values=values,
    )


def start_postgres(environment: IsolatedEnvironment) -> None:
    """Inicia únicamente el servicio PostgreSQL del proyecto aislado."""
    result = run_compose_for(environment, "up", "-d", "postgres")
    assert result.returncode == 0, f"docker compose up failed: {result.stderr.strip()}"


def postgres_container_id(environment: IsolatedEnvironment) -> str | None:
    result = run_compose_for(environment, "ps", "-q", "postgres")
    assert result.returncode == 0, f"docker compose ps failed: {result.stderr.strip()}"
    lines = result.stdout.strip().splitlines()
    return lines[0] if lines else None


def postgres_container_state(container_id: str) -> str | None:
    result = subprocess.run(
        [
            docker_executable(),
            "inspect",
            "--format",
            "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}",
            container_id,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def wait_for_postgres_healthy(
    environment: IsolatedEnvironment,
    *,
    timeout_seconds: float = 60,
    poll_interval_seconds: float = 0.5,
) -> None:
    """Espera hasta 60 segundos a que PostgreSQL reporte estado healthy."""
    deadline = time.monotonic() + timeout_seconds
    last_state = "not created"

    while True:
        container_id = postgres_container_id(environment)
        if container_id is not None:
            state = postgres_container_state(container_id)
            if state == "running|healthy":
                return
            if state:
                last_state = state
                status, _, health = state.partition("|")
                if status in {"exited", "dead"} or health == "unhealthy":
                    pytest.fail(f"PostgreSQL entered terminal state: {state}")

        if time.monotonic() >= deadline:
            pytest.fail(
                f"PostgreSQL did not become healthy within {timeout_seconds} seconds "
                f"(last state: {last_state})"
            )
        time.sleep(poll_interval_seconds)


def stop_postgres(environment: IsolatedEnvironment) -> None:
    """Detiene PostgreSQL sin eliminar el contenedor ni los datos."""
    result = run_compose_for(environment, "stop", "postgres")
    assert result.returncode == 0, f"docker compose stop failed: {result.stderr.strip()}"


def cleanup_isolated_environment(environment: IsolatedEnvironment) -> None:
    """Elimina únicamente los recursos del proyecto Compose aislado."""
    assert_isolated_project_name(environment.project_name)
    result = run_compose_for(environment, "down", "--volumes", "--remove-orphans")
    if result.returncode != 0:
        raise AssertionError(f"docker compose down failed: {result.stderr.strip()}")


def run_psql(
    environment: IsolatedEnvironment,
    *,
    user: str,
    password: str,
    database: str,
    sql: str,
) -> subprocess.CompletedProcess[str]:
    """Ejecuta psql dentro del contenedor sin exponer la contraseña en argumentos."""
    process_env = os.environ.copy()
    process_env["PGPASSWORD"] = password
    return run_compose_for(
        environment,
        "exec",
        "-T",
        "-e",
        "PGPASSWORD",
        "postgres",
        "psql",
        "-h",
        "127.0.0.1",
        "-p",
        "5432",
        "-U",
        user,
        "-d",
        database,
        "-v",
        "ON_ERROR_STOP=1",
        "-At",
        "-c",
        sql,
        process_env=process_env,
    )


@pytest.fixture
def compose_model(tmp_path: Path) -> dict[str, Any]:
    env_file = write_test_env(tmp_path / "compose-contract.env")
    project_name = f"medical-center-compose-contract-{uuid.uuid4().hex[:8]}"
    result = run_compose(project_name, env_file, "config", "--format", "json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def running_postgres(tmp_path: Path) -> Iterator[IsolatedEnvironment]:
    docker_compose_executable()
    environment = create_isolated_environment(tmp_path, label="smoke")
    try:
        start_postgres(environment)
        wait_for_postgres_healthy(environment)
        yield environment
    finally:
        cleanup_isolated_environment(environment)


def test_compose_defines_only_postgres(compose_model: dict[str, Any]) -> None:
    assert set(compose_model["services"]) == {"postgres"}


def test_compose_publishes_no_host_ports(compose_model: dict[str, Any]) -> None:
    service = compose_model["services"]["postgres"]
    assert not service.get("ports")


def test_compose_uses_internal_network(compose_model: dict[str, Any]) -> None:
    service = compose_model["services"]["postgres"]
    networks = compose_model["networks"]
    assert "medical-center-internal" in service["networks"]
    assert networks["medical-center-internal"]["internal"] is True


def test_compose_uses_named_volume_and_read_only_init_mount(
    compose_model: dict[str, Any],
) -> None:
    service = compose_model["services"]["postgres"]
    volume_mounts = service["volumes"]
    data_mounts = [
        mount
        for mount in volume_mounts
        if mount["type"] == "volume" and mount["target"] == "/var/lib/postgresql/data"
    ]
    assert len(data_mounts) == 1
    assert data_mounts[0]["source"] == "postgres_data"
    assert "postgres_data" in compose_model["volumes"]

    init_mounts = [
        mount for mount in volume_mounts if mount["target"] == "/docker-entrypoint-initdb.d"
    ]
    assert len(init_mounts) == 1
    assert init_mounts[0]["type"] == "bind"
    assert init_mounts[0]["read_only"] is True
    assert (
        Path(init_mounts[0]["source"]).resolve()
        == (REPO_ROOT / "infra" / "postgres" / "init").resolve()
    )


def test_compose_pins_image_and_healthcheck(compose_model: dict[str, Any]) -> None:
    service = compose_model["services"]["postgres"]
    assert service["image"] == "postgres:17-alpine"

    healthcheck = service["healthcheck"]
    assert healthcheck["test"][0] == "CMD-SHELL"
    assert "pg_isready" in healthcheck["test"][1]
    assert "-h 127.0.0.1" in healthcheck["test"][1]
    assert healthcheck["interval"] == "2s"
    assert healthcheck["timeout"] == "2s"
    assert healthcheck["retries"] == 25
    assert healthcheck["start_period"] == "5s"


def test_isolated_environment_uses_dedicated_project_and_credentials(
    tmp_path: Path,
) -> None:
    environment = create_isolated_environment(tmp_path, label="guard")
    assert environment.project_name != MAIN_PROJECT_NAME
    assert environment.project_name.startswith(ISOLATED_PROJECT_PREFIX)
    passwords = [value for key, value in environment.values.items() if key.endswith("_PASSWORD")]
    assert all(passwords)
    assert all(not value.startswith("change_me_") for value in passwords)
    assert len(set(passwords)) == len(passwords)


def test_cleanup_refuses_non_isolated_project(tmp_path: Path) -> None:
    environment = IsolatedEnvironment(
        project_name=MAIN_PROJECT_NAME,
        env_file=tmp_path / "main.env",
        values={},
    )
    with pytest.raises(ValueError):
        cleanup_isolated_environment(environment)


def test_isolated_postgres_starts_and_becomes_healthy(
    running_postgres: IsolatedEnvironment,
) -> None:
    result = run_psql(
        running_postgres,
        user=running_postgres.values["POSTGRES_USER"],
        password=running_postgres.values["POSTGRES_PASSWORD"],
        database=running_postgres.values["POSTGRES_DB"],
        sql="SELECT 1",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"


def test_databases_and_roles_are_provisioned(
    running_postgres: IsolatedEnvironment,
) -> None:
    def admin_query(sql: str) -> subprocess.CompletedProcess[str]:
        return run_psql(
            running_postgres,
            user=running_postgres.values["POSTGRES_USER"],
            password=running_postgres.values["POSTGRES_PASSWORD"],
            database=running_postgres.values["POSTGRES_DB"],
            sql=sql,
        )

    databases = admin_query(
        "SELECT datname FROM pg_database "
        "WHERE datname IN ('auth_db', 'users_db', 'doctors_db') "
        "ORDER BY datname"
    )
    assert databases.returncode == 0, databases.stderr
    assert databases.stdout.strip().splitlines() == [
        "auth_db",
        "doctors_db",
        "users_db",
    ]

    roles = admin_query(
        "SELECT rolname || '|' || rolcanlogin::text || '|' || rolsuper::text || '|' "
        "|| rolcreatedb::text || '|' || rolcreaterole::text || '|' "
        "|| rolreplication::text || '|' || rolbypassrls::text "
        "FROM pg_roles "
        "WHERE rolname IN ('auth_service', 'users_service', 'doctors_service') "
        "ORDER BY rolname"
    )
    assert roles.returncode == 0, roles.stderr
    assert roles.stdout.strip().splitlines() == [
        "auth_service|true|false|false|false|false|false",
        "doctors_service|true|false|false|false|false|false",
        "users_service|true|false|false|false|false|false",
    ]

    owners = admin_query(
        "SELECT d.datname || '|' || pg_get_userbyid(d.datdba) "
        "FROM pg_database d "
        "WHERE d.datname IN ('auth_db', 'users_db', 'doctors_db') "
        "ORDER BY d.datname"
    )
    assert owners.returncode == 0, owners.stderr
    assert owners.stdout.strip().splitlines() == [
        "auth_db|auth_service",
        "doctors_db|doctors_service",
        "users_db|users_service",
    ]


def test_service_role_isolation(running_postgres: IsolatedEnvironment) -> None:
    maintenance_database = running_postgres.values["POSTGRES_DB"]

    for own_database, user_key, password_key in SERVICE_CREDENTIALS:
        user = running_postgres.values[user_key]
        password = running_postgres.values[password_key]

        own_connection = run_psql(
            running_postgres,
            user=user,
            password=password,
            database=own_database,
            sql="SELECT current_database()",
        )
        assert own_connection.returncode == 0, own_connection.stderr
        assert own_connection.stdout.strip() == own_database

        attributes = run_psql(
            running_postgres,
            user=user,
            password=password,
            database=own_database,
            sql=(
                "SELECT rolsuper::text || '|' || rolcreatedb::text "
                "FROM pg_roles WHERE rolname = current_user"
            ),
        )
        assert attributes.returncode == 0, attributes.stderr
        assert attributes.stdout.strip() == "false|false"

        denied_databases = [database for database in SERVICE_DATABASES if database != own_database]
        denied_databases.append(maintenance_database)

        for denied_database in denied_databases:
            denied = run_psql(
                running_postgres,
                user=user,
                password=password,
                database=denied_database,
                sql="SELECT 1",
            )
            assert denied.returncode != 0, f"{user} must not connect to {denied_database}"
            assert "permission denied for database" in denied.stderr.lower()


def test_restart_preserves_marker_and_provisioning_is_idempotent(
    running_postgres: IsolatedEnvironment,
) -> None:
    probe_table = "restart_persistence_probe"
    probe_marker = uuid.uuid4().hex

    def service_psql(sql: str) -> subprocess.CompletedProcess[str]:
        return run_psql(
            running_postgres,
            user=running_postgres.values["AUTH_DB_USER"],
            password=running_postgres.values["AUTH_DB_PASSWORD"],
            database="auth_db",
            sql=sql,
        )

    def admin_query(sql: str) -> subprocess.CompletedProcess[str]:
        return run_psql(
            running_postgres,
            user=running_postgres.values["POSTGRES_USER"],
            password=running_postgres.values["POSTGRES_PASSWORD"],
            database=running_postgres.values["POSTGRES_DB"],
            sql=sql,
        )

    def assert_single_provisioned_objects() -> None:
        databases = admin_query(
            "SELECT datname FROM pg_database "
            "WHERE datname IN ('auth_db', 'users_db', 'doctors_db') "
            "ORDER BY datname"
        )
        assert databases.returncode == 0, databases.stderr
        assert databases.stdout.strip().splitlines() == [
            "auth_db",
            "doctors_db",
            "users_db",
        ]

        roles = admin_query(
            "SELECT rolname FROM pg_roles "
            "WHERE rolname IN ('auth_service', 'users_service', 'doctors_service') "
            "ORDER BY rolname"
        )
        assert roles.returncode == 0, roles.stderr
        assert roles.stdout.strip().splitlines() == [
            "auth_service",
            "doctors_service",
            "users_service",
        ]

        owners = admin_query(
            "SELECT d.datname || '|' || pg_get_userbyid(d.datdba) "
            "FROM pg_database d "
            "WHERE d.datname IN ('auth_db', 'users_db', 'doctors_db') "
            "ORDER BY d.datname"
        )
        assert owners.returncode == 0, owners.stderr
        assert owners.stdout.strip().splitlines() == [
            "auth_db|auth_service",
            "doctors_db|doctors_service",
            "users_db|users_service",
        ]

    drop_result: subprocess.CompletedProcess[str] | None = None
    try:
        assert_single_provisioned_objects()

        create = service_psql(
            f"CREATE TABLE {probe_table} (id integer PRIMARY KEY, marker text NOT NULL)"
        )
        assert create.returncode == 0, create.stderr
        insert = service_psql(
            f"INSERT INTO {probe_table} (id, marker) VALUES (1, '{probe_marker}')"
        )
        assert insert.returncode == 0, insert.stderr

        restart = run_compose_for(running_postgres, "restart", "postgres")
        assert restart.returncode == 0, restart.stderr
        wait_for_postgres_healthy(running_postgres)

        marker_after_restart = service_psql(f"SELECT marker FROM {probe_table} WHERE id = 1")
        assert marker_after_restart.returncode == 0, marker_after_restart.stderr
        assert marker_after_restart.stdout.strip() == probe_marker

        provisioning = run_compose_for(
            running_postgres,
            "exec",
            "-T",
            "postgres",
            "sh",
            "/docker-entrypoint-initdb.d/create-service-databases.sh",
        )
        assert provisioning.returncode == 0, provisioning.stderr

        assert_single_provisioned_objects()
        marker_after_provisioning = service_psql(f"SELECT marker FROM {probe_table} WHERE id = 1")
        assert marker_after_provisioning.returncode == 0, marker_after_provisioning.stderr
        assert marker_after_provisioning.stdout.strip() == probe_marker
    finally:
        drop_result = service_psql(f"DROP TABLE IF EXISTS {probe_table}")

    assert drop_result is not None
    assert drop_result.returncode == 0, drop_result.stderr
    table_absent = service_psql(f"SELECT to_regclass('public.{probe_table}') IS NULL")
    assert table_absent.returncode == 0, table_absent.stderr
    assert table_absent.stdout.strip() == "t"
