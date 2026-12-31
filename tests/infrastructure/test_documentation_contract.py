"""Pruebas de contrato de la documentación de infraestructura."""

from __future__ import annotations

from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DOCUMENT_PATHS = (
    "README.md",
    "docs/configuracion.md",
    "docs/arquitectura.md",
    "docs/operacion.md",
)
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
AUTH_SERVICE_VARIABLES = (
    "AUTH_DB_USER",
    "AUTH_DB_PASSWORD",
    "AUTH_DB_HOST",
    "AUTH_DB_PORT",
    "AUTH_JWT_SECRET",
    "AUTH_BOOTSTRAP_ADMIN_EMAIL",
    "AUTH_BOOTSTRAP_ADMIN_PASSWORD",
)


def read_document(relative_path: str) -> str:
    path = REPOSITORY_ROOT / relative_path
    assert path.is_file(), f"Falta el documento requerido: {relative_path}"
    return path.read_text(encoding="utf-8")


def normalize(text: str) -> str:
    return " ".join(text.replace("**", "").replace("`", "").split()).casefold()


@pytest.mark.parametrize("relative_path", DOCUMENT_PATHS)
def test_required_documentation_files_exist(relative_path: str) -> None:
    content = read_document(relative_path)

    assert content.strip()


def test_readme_links_configuration_architecture_and_operations() -> None:
    readme = read_document("README.md")

    assert "[Configuración](docs/configuracion.md)" in readme
    assert "[Arquitectura](docs/arquitectura.md)" in readme
    assert "[Operación](docs/operacion.md)" in readme


def test_readme_states_current_scope_and_later_components() -> None:
    readme = read_document("README.md")
    normalized = normalize(readme)

    assert "# Medical Center" in readme
    assert "## Alcance de esta fase" in readme
    assert "## Orden obligatorio de activación futura" in readme
    assert "solo se inicia y valida la red interna y la base postgresql compartida" in normalized
    assert "ramas posteriores" in normalized
    for component in ("autenticación", "usuarios", "doctores", "gateway", "frontend"):
        assert component in normalized
    assert "sin exposición al host; no se publican puertos al host" in normalized
    assert "aislamiento lógico" in normalized


def test_architecture_documents_scope_isolation_and_no_host_ports() -> None:
    architecture = read_document("docs/arquitectura.md")
    normalized = normalize(architecture)

    assert "# Arquitectura de la base de infraestructura" in architecture
    assert "## Alcance actual" in architecture
    assert "## Aislamiento lógico en un servidor compartido" in architecture
    assert "## Sin exposición al host" in architecture
    assert "## Componentes planificados para ramas posteriores" in architecture
    assert "solo se inicia y valida la red interna y la base postgresql" in normalized
    assert "internal: true" in normalized
    assert "no se publican puertos al host" in normalized
    assert "aislamiento lógico" in normalized
    assert "ramas posteriores" in normalized
    for component in ("autenticación", "usuarios", "doctores", "gateway", "frontend"):
        assert component in normalized
    assert "no se crean directorios services/, gateway/ ni frontend/" in normalized


@pytest.mark.parametrize("document_path", ["README.md", "docs/arquitectura.md"])
def test_documents_preserve_mandatory_activation_order(document_path: str) -> None:
    content = read_document(document_path)
    normalized = normalize(content)

    ordered_markers = (
        "1. Base de datos",
        "2. Servicios internos",
        "3. Gateway",
        "4. Frontend",
    )
    positions = []
    for marker in ordered_markers:
        assert marker.casefold() in normalized
        positions.append(normalized.index(marker.casefold()))

    assert positions == sorted(positions)
    assert "60 segundos" in normalized


@pytest.mark.parametrize("variable_name", REQUIRED_VARIABLES)
def test_configuration_documents_every_required_variable(variable_name: str) -> None:
    configuration = read_document("docs/configuracion.md")

    assert variable_name in configuration


def test_configuration_documents_validation_rules() -> None:
    configuration = read_document("docs/configuracion.md")
    normalized = normalize(configuration)

    assert "# Configuración local" in configuration
    assert "## Variables de entorno requeridas" in configuration
    assert "## Reglas de validación" in configuration
    assert "change_me" in normalized
    assert "las cuatro contraseñas deben ser diferentes" in normalized
    assert "los cuatro usuarios deben ser diferentes" in normalized
    assert "^[a-z_][a-z0-9_]*$" in normalized
    assert "63 caracteres" in normalized


@pytest.mark.parametrize("variable_name", AUTH_SERVICE_VARIABLES)
def test_configuration_documents_auth_service_variables(variable_name: str) -> None:
    configuration = read_document("docs/configuracion.md")

    assert variable_name in configuration


def test_configuration_documents_auth_database_reuse_and_optional_defaults() -> None:
    configuration = read_document("docs/configuracion.md")
    normalized = normalize(configuration)

    assert "## configuración del servicio de autenticación" in normalized
    assert "reutiliza auth_db_user y auth_db_password" in normalized
    assert "postgres_user" in normalized
    assert "auth_db_host" in normalized
    assert "auth_db_port" in normalized
    assert "postgres" in normalized
    assert "5432" in normalized
    assert "1 y 65535" in normalized
    assert "el nombre de la base auth_db es fijo" in normalized
    assert "no se configura mediante variables de entorno" in normalized


def test_configuration_documents_auth_jwt_secret_and_fixed_constants() -> None:
    configuration = read_document("docs/configuracion.md")
    normalized = normalize(configuration)

    assert "### firma de tokens jwt" in normalized
    assert "AUTH_JWT_SECRET" in configuration
    assert "al menos 32 caracteres" in normalized
    assert "rechaza valores que empiecen por change_me" in normalized
    assert "hs256" in normalized
    assert "60 minutos" in normalized
    assert "expiresin=3600" in normalized
    assert "auth_db" in normalized
    assert "no se configuran mediante variables de entorno" in normalized


def test_configuration_documents_bootstrap_admin_variables_and_cli_procedure() -> None:
    configuration = read_document("docs/configuracion.md")
    normalized = normalize(configuration)

    assert "### bootstrap del administrador inicial" in normalized
    assert "AUTH_BOOTSTRAP_ADMIN_EMAIL" in configuration
    assert "AUTH_BOOTSTRAP_ADMIN_PASSWORD" in configuration
    assert "solo para la cli" in normalized
    assert "al menos 8 caracteres" in normalized
    assert "al menos una letra y un número" in normalized
    assert "códigos de salida" in normalized
    assert "0 cuando" in normalized
    assert "2 ante" in normalized
    assert "3 cuando" in normalized
    assert "1 ante" in normalized
    assert "cd services/auth" in configuration
    assert "python -m app.entrypoints.cli.bootstrap_admin" in configuration
    assert "no imprime contraseñas, hashes ni secretos" in normalized


def test_configuration_documents_first_initialization_and_manual_rotation() -> None:
    configuration = read_document("docs/configuracion.md")
    normalized = normalize(configuration)

    assert "## Provisión en la primera inicialización" in configuration
    assert "## Rotación explícita de contraseñas" in configuration
    assert "volumen de datos está vacío" in normalized
    assert "no vuelve a ejecutarse" in normalized
    assert "no se modifican las contraseñas de forma automática" in normalized
    assert "rotación explícita de contraseñas" in normalized
    assert "administrador" in normalized
    assert r"\password" in configuration
    assert "alter role" in normalized


def test_configuration_documents_destructive_volume_warning() -> None:
    configuration = read_document("docs/configuracion.md")
    normalized = normalize(configuration)

    assert "## Volumen persistente y eliminación destructiva" in configuration
    assert "eliminación del volumen es una acción destructiva" in normalized
    assert "apagado normal" in normalized
    assert "postgres_data" in normalized
    assert (
        "no usar --volumes en la limpieza rutinaria ni como parte del reinicio normal" in normalized
    )
    assert "down --volumes" in normalized


def test_operation_documents_preflight_and_only_postgres_manual_startup() -> None:
    operation = read_document("docs/operacion.md")
    normalized = normalize(operation)

    assert "# Operación y arranque manual" in operation
    assert "## Verificación previa (preflight)" in operation
    assert "## Arranque manual de PostgreSQL" in operation
    assert "docker --version" in normalized
    assert "docker version" in normalized
    assert "docker compose version" in normalized
    assert "compose v2" in normalized
    assert "únicamente el servicio postgres" in normalized
    assert "docker compose --project-directory . --env-file .env up -d postgres" in operation


def test_operation_documents_health_limit_and_manual_health_command() -> None:
    operation = read_document("docs/operacion.md")
    normalized = normalize(operation)

    assert "## Verificación de salud y límite de 60 segundos" in operation
    assert (
        "docker compose --project-directory . --env-file .env ps --all --format json postgres"
        in operation
    )
    assert "límite máximo es de 60 segundos" in normalized
    assert "healthy" in normalized
    assert "no reintenta automáticamente" in normalized


def test_operation_documents_normal_shutdown_and_restart_preserving_volume() -> None:
    operation = read_document("docs/operacion.md")
    normalized = normalize(operation)

    assert "## Apagado normal y reinicio sin eliminar datos" in operation
    assert "docker compose --project-directory . --env-file .env down" in operation
    assert "restart postgres" in normalized
    assert "conserva el volumen persistente" in normalized
    assert "sin eliminar datos" in normalized
    assert "el apagado normal nunca debe usar --volumes" in normalized


def test_operation_documents_failure_cleanup_and_troubleshooting() -> None:
    operation = read_document("docs/operacion.md")
    normalized = normalize(operation)

    assert "## Limpieza tras un fallo" in operation
    assert "## Diagnóstico de fallos" in operation
    assert "limpieza por fallo" in normalized
    assert "conserva el volumen postgres_data" in normalized
    assert "no debe usar --volumes ni -v" in normalized
    assert "regla general: los comandos de limpieza no deben usar --volumes" in normalized
    assert "la única excepción es un reinicio destructivo" in normalized
    for failure_category in ("configuración", "requisitos previos", "readiness"):
        assert failure_category in normalized
    for exit_code in ("0", "1", "2", "3"):
        assert f"| {exit_code} |" in normalized


def test_operation_documents_explicit_destructive_reset_warning() -> None:
    operation = read_document("docs/operacion.md")
    normalized = normalize(operation)

    assert "## Reinicio destructivo y eliminación del volumen" in operation
    assert "docker compose --project-directory . --env-file .env down --volumes" in operation
    assert "advertencia destructiva" in normalized
    assert "solo cuando se solicite explícitamente" in normalized
    assert "pérdida total de datos" in normalized
    assert "no debe usarse en la limpieza rutinaria" in normalized


def test_operation_documents_script_and_manual_equivalence() -> None:
    operation = read_document("docs/operacion.md")
    normalized = normalize(operation)

    assert "## Equivalencia entre el script y el camino manual" in operation
    assert "script opcional" in normalized
    assert "camino manual" in normalized
    assert "--project-directory" in normalized
    assert "--env-file" in normalized
    assert "up -d postgres" in normalized
    assert "ps --all --format json postgres" in normalized


def test_document_set_states_cross_cutting_contract() -> None:
    combined = normalize(
        "\n".join(read_document(relative_path) for relative_path in DOCUMENT_PATHS)
    )

    assert "solo se inicia y valida la red interna y la base postgresql" in combined
    assert "ramas posteriores" in combined
    assert "servicios internos" in combined
    assert "gateway" in combined
    assert "frontend" in combined
    assert "60 segundos" in combined
    assert "limpieza" in combined
    assert "no deben usar --volumes" in combined
    assert "equivalencia entre el script y el camino manual" in combined
