"""Fixtures de integración con PostgreSQL aislado en Docker para usuarios."""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from services.users.app.config import Settings
from services.users.app.infrastructure.db.session import create_engine_and_session_factory

REPO_ROOT = Path(__file__).resolve().parents[3]
USERS_ALEMBIC_INI = REPO_ROOT / "services" / "users" / "alembic.ini"
POSTGRES_IMAGE = "postgres:17-alpine"
TEST_DB_USER = "users_service"
TEST_DB_NAME = "users_db"
TEST_JWT_SECRET = "integration-test-jwt-secret-with-at-least-32-characters"
TEST_INTERNAL_TOKEN = "integration-test-internal-token-with-at-least-32-characters"
READY_TIMEOUT_SECONDS = 60.0

MigrationCommand = Callable[[str, str], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class TestDatabase:
    """Datos de conexión del contenedor PostgreSQL desechable de usuarios."""

    host: str
    port: int
    user: str
    database: str
    password: str = field(repr=False)


def _redact(text: str, *secrets_to_hide: str) -> str:
    for secret in secrets_to_hide:
        if secret:
            text = text.replace(secret, "***")
    return text


def _run_docker(docker: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [docker, *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def _require_available_docker() -> str:
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("Docker executable is not available")

    info = _run_docker(docker, "info")
    if info.returncode != 0:
        pytest.skip("Docker daemon is not available")
    return docker


def _published_loopback_port(docker: str, container_name: str) -> int:
    result = _run_docker(docker, "port", container_name, "5432/tcp")
    if result.returncode != 0:
        raise RuntimeError(
            f"Could not resolve PostgreSQL port mapping: {_redact(result.stderr.strip(), '')}"
        )

    mappings = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    loopback = next(
        (mapping for mapping in mappings if mapping.startswith("127.0.0.1:")),
        None,
    )
    if loopback is None:
        raise RuntimeError("PostgreSQL port is not bound to 127.0.0.1")

    port_text = loopback.rsplit(":", 1)[1]
    return int(port_text)


def _container_status(docker: str, container_name: str) -> str:
    result = _run_docker(
        docker,
        "inspect",
        "--format",
        "{{.State.Status}}",
        container_name,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not inspect PostgreSQL test container")
    return result.stdout.strip()


def _wait_until_ready(docker: str, container_name: str, database: TestDatabase) -> None:
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    last_error = "no connection attempt completed"

    while time.monotonic() < deadline:
        state = _container_status(docker, container_name)
        if state in {"exited", "dead"}:
            raise RuntimeError(
                f"PostgreSQL test container stopped before becoming ready ({state})"
            )

        try:
            with psycopg.connect(
                host=database.host,
                port=database.port,
                user=database.user,
                password=database.password,
                dbname=database.database,
                connect_timeout=1,
            ) as connection:
                connection.execute("SELECT 1")
            return
        except psycopg.Error as exc:
            last_error = type(exc).__name__

        time.sleep(0.5)

    raise RuntimeError(
        "PostgreSQL test container did not become ready within "
        f"{READY_TIMEOUT_SECONDS:.0f} seconds ({last_error})"
    )


def _cleanup_container_and_volume(
    docker: str,
    container_name: str,
    volume_name: str,
    env_file: Path,
) -> None:
    _run_docker(docker, "rm", "--force", container_name)
    _run_docker(docker, "volume", "rm", volume_name)
    env_file.unlink(missing_ok=True)


@pytest.fixture(scope="session")
def integration_postgres(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestDatabase]:
    """Arranca un PostgreSQL desechable en loopback y lo elimina al finalizar."""
    docker = _require_available_docker()
    suffix = uuid.uuid4().hex[:12]
    container_name = f"medical-center-users-it-{suffix}"
    volume_name = f"medical-center-users-it-{suffix}-data"
    password = secrets.token_urlsafe(24)
    workdir = tmp_path_factory.mktemp(f"users-integration-{suffix}")
    env_file = workdir / "postgres.env"
    env_file.write_text(
        "\n".join(
            [
                f"POSTGRES_USER={TEST_DB_USER}",
                f"POSTGRES_PASSWORD={password}",
                f"POSTGRES_DB={TEST_DB_NAME}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    try:
        start = _run_docker(
            docker,
            "run",
            "--detach",
            "--name",
            container_name,
            "--label",
            f"medical-center.users.integration.run={suffix}",
            "--publish",
            "127.0.0.1::5432",
            "--env-file",
            str(env_file),
            "--volume",
            f"{volume_name}:/var/lib/postgresql/data",
            POSTGRES_IMAGE,
        )
        if start.returncode != 0:
            raise RuntimeError(
                "Could not start PostgreSQL test container: "
                f"{_redact(start.stderr.strip(), password)}"
            )

        port = _published_loopback_port(docker, container_name)
        database = TestDatabase(
            host="127.0.0.1",
            port=port,
            user=TEST_DB_USER,
            database=TEST_DB_NAME,
            password=password,
        )
        _wait_until_ready(docker, container_name, database)
        yield database
    finally:
        _cleanup_container_and_volume(docker, container_name, volume_name, env_file)


@pytest.fixture(scope="session")
def integration_settings(integration_postgres: TestDatabase) -> Settings:
    """Configuración de la aplicación apuntando al PostgreSQL desechable."""
    return Settings(
        db_user=integration_postgres.user,
        db_password=integration_postgres.password,
        db_host=integration_postgres.host,
        db_port=integration_postgres.port,
        jwt_secret=TEST_JWT_SECRET,
        internal_service_token=TEST_INTERNAL_TOKEN,
    )


@pytest.fixture(scope="session")
def database_url(integration_settings: Settings) -> str:
    """URL SQLAlchemy de la base de datos de integración."""
    return integration_settings.database_url


@pytest.fixture(scope="session")
def _engine_and_factory(
    integration_settings: Settings,
) -> Iterator[tuple[Engine, sessionmaker[Session]]]:
    engine, session_factory = create_engine_and_session_factory(integration_settings)
    try:
        yield engine, session_factory
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def engine(_engine_and_factory: tuple[Engine, sessionmaker[Session]]) -> Engine:
    """Motor SQLAlchemy conectado a la base de datos de integración."""
    return _engine_and_factory[0]


@pytest.fixture(scope="session")
def session_factory(
    _engine_and_factory: tuple[Engine, sessionmaker[Session]],
) -> sessionmaker[Session]:
    """Fábrica de sesiones SQLAlchemy de integración."""
    return _engine_and_factory[1]


def _reset_public_schema(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))


@pytest.fixture
def fresh_database(engine: Engine) -> Iterator[None]:
    """Deja el esquema público vacío antes y después de cada prueba."""
    _reset_public_schema(engine)
    try:
        yield
    finally:
        _reset_public_schema(engine)


def _run_alembic(
    database: TestDatabase,
    command: str,
    revision: str,
) -> subprocess.CompletedProcess[str]:
    process_env = os.environ.copy()
    process_env.update(
        {
            "USERS_DB_USER": database.user,
            "USERS_DB_PASSWORD": database.password,
            "USERS_DB_HOST": database.host,
            "USERS_DB_PORT": str(database.port),
            "AUTH_JWT_SECRET": TEST_JWT_SECRET,
            "INTERNAL_SERVICE_TOKEN": TEST_INTERNAL_TOKEN,
        }
    )
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(USERS_ALEMBIC_INI),
            command,
            revision,
        ],
        cwd=REPO_ROOT,
        env=process_env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="session")
def migration_runner(integration_postgres: TestDatabase) -> MigrationCommand:
    """Ejecuta comandos Alembic contra la base de datos desechable."""

    def run(command: str, revision: str = "head") -> subprocess.CompletedProcess[str]:
        result = _run_alembic(integration_postgres, command, revision)
        if result.returncode != 0:
            output = result.stderr.strip() or result.stdout.strip()
            raise AssertionError(
                f"alembic {command} {revision} failed: "
                f"{_redact(output, integration_postgres.password)}"
            )
        return result

    return run


@pytest.fixture
def run_migrations(
    fresh_database: None,
    migration_runner: MigrationCommand,
) -> None:
    """Aplica `alembic upgrade head` sobre un esquema público vacío."""
    del fresh_database
    migration_runner("upgrade", "head")
