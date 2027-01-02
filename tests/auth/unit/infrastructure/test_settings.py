"""Pruebas unitarias de la configuración del servicio de autenticación."""

from __future__ import annotations

import pytest
from app.config import (
    ACCESS_TOKEN_TTL_MINUTES,
    AUTH_DATABASE_NAME,
    DEFAULT_USER_ROLE,
    JWT_ALGORITHM,
    BootstrapAdminSettings,
    Settings,
)
from app.domain.entities.user import Role
from pydantic import ValidationError

VALID_DB_USER = "auth_service"
VALID_DB_PASSWORD = "db-secret-canary-123"
VALID_JWT_SECRET = "jwt-secret-canary-with-at-least-32-characters"
VALID_INTERNAL_SERVICE_TOKEN = "internal-token-canary-with-at-least-32-characters"
VALID_ADMIN_EMAIL = "admin@medical-center.example"
VALID_ADMIN_PASSWORD = "AdminPass1"


@pytest.fixture(autouse=True)
def clear_auth_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in (
        "AUTH_DB_USER",
        "AUTH_DB_PASSWORD",
        "AUTH_DB_HOST",
        "AUTH_DB_PORT",
        "AUTH_JWT_SECRET",
        "AUTH_BOOTSTRAP_ADMIN_EMAIL",
        "AUTH_BOOTSTRAP_ADMIN_PASSWORD",
        "INTERNAL_SERVICE_TOKEN",
    ):
        monkeypatch.delenv(variable, raising=False)


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "db_user": VALID_DB_USER,
        "db_password": VALID_DB_PASSWORD,
        "jwt_secret": VALID_JWT_SECRET,
        "internal_service_token": VALID_INTERNAL_SERVICE_TOKEN,
    }
    values.update(overrides)
    return Settings(**values)


def test_valid_settings_use_documented_defaults() -> None:
    settings = make_settings()

    assert settings.db_user == VALID_DB_USER
    assert settings.db_password.get_secret_value() == VALID_DB_PASSWORD
    assert settings.db_host == "postgres"
    assert settings.db_port == 5432
    assert settings.jwt_secret.get_secret_value() == VALID_JWT_SECRET
    assert (
        settings.internal_service_token.get_secret_value()
        == VALID_INTERNAL_SERVICE_TOKEN
    )


def test_fixed_constants_are_not_configurable_through_settings() -> None:
    assert AUTH_DATABASE_NAME == "auth_db"
    assert JWT_ALGORITHM == "HS256"
    assert ACCESS_TOKEN_TTL_MINUTES == 60
    assert DEFAULT_USER_ROLE is Role.PATIENT

    settings = make_settings()

    assert set(type(settings).model_fields) == {
        "db_user",
        "db_password",
        "db_host",
        "db_port",
        "jwt_secret",
        "internal_service_token",
    }


def test_internal_service_token_uses_explicit_alias() -> None:
    settings = make_settings()

    assert type(settings).model_fields["internal_service_token"].alias == (
        "INTERNAL_SERVICE_TOKEN"
    )


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_DB_USER", "env_user")
    monkeypatch.setenv("AUTH_DB_PASSWORD", "env-db-password")
    monkeypatch.setenv("AUTH_DB_HOST", "db.internal")
    monkeypatch.setenv("AUTH_DB_PORT", "6543")
    monkeypatch.setenv("AUTH_JWT_SECRET", "env-jwt-secret-that-is-long-enough-1234")
    monkeypatch.setenv(
        "INTERNAL_SERVICE_TOKEN",
        "env-internal-token-that-is-long-enough-1234",
    )

    settings = Settings()

    assert settings.db_user == "env_user"
    assert settings.db_password.get_secret_value() == "env-db-password"
    assert settings.db_host == "db.internal"
    assert settings.db_port == 6543
    assert settings.jwt_secret.get_secret_value() == "env-jwt-secret-that-is-long-enough-1234"
    assert (
        settings.internal_service_token.get_secret_value()
        == "env-internal-token-that-is-long-enough-1234"
    )


def test_database_url_uses_psycopg_and_encodes_credentials() -> None:
    settings = make_settings(
        db_user="auth user",
        db_password="p@ss/word+1",
        db_host="postgres",
        db_port=5432,
    )

    assert settings.database_url == (
        "postgresql+psycopg://auth%20user:p%40ss%2Fword%2B1@postgres:5432/auth_db"
    )


@pytest.mark.parametrize(
    "missing_field",
    ["db_user", "db_password", "jwt_secret", "internal_service_token"],
)
def test_missing_required_field_is_rejected(missing_field: str) -> None:
    values: dict[str, object] = {
        "db_user": VALID_DB_USER,
        "db_password": VALID_DB_PASSWORD,
        "jwt_secret": VALID_JWT_SECRET,
        "internal_service_token": VALID_INTERNAL_SERVICE_TOKEN,
    }
    values.pop(missing_field)

    with pytest.raises(ValidationError) as error_info:
        Settings(**values)

    expected_loc = {
        "internal_service_token": "INTERNAL_SERVICE_TOKEN",
    }.get(missing_field, missing_field)
    assert any(error["loc"] == (expected_loc,) for error in error_info.value.errors())


def test_missing_environment_variables_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_DB_USER", VALID_DB_USER)

    with pytest.raises(ValidationError) as error_info:
        Settings()

    error_fields = {error["loc"][0] for error in error_info.value.errors()}
    assert {"db_password", "jwt_secret", "INTERNAL_SERVICE_TOKEN"}.issubset(
        error_fields
    )


@pytest.mark.parametrize("field_name", ["db_user", "db_host"])
def test_blank_string_fields_are_rejected(field_name: str) -> None:
    with pytest.raises(ValidationError) as error_info:
        make_settings(**{field_name: "   "})

    assert any(error["loc"] == (field_name,) for error in error_info.value.errors())


def test_empty_db_password_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(db_password="")


def test_placeholder_db_password_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(db_password="change_me_auth_db_password")


def test_placeholder_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(jwt_secret="change_me_auth_jwt_secret_minimum_32_characters")


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(jwt_secret="x" * 31)


def test_jwt_secret_with_exactly_32_characters_is_accepted() -> None:
    settings = make_settings(jwt_secret="x" * 32)

    assert settings.jwt_secret.get_secret_value() == "x" * 32


def test_short_internal_service_token_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(internal_service_token="x" * 31)


def test_placeholder_internal_service_token_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            internal_service_token="change_me_internal_service_token_minimum_32_characters"
        )


def test_internal_service_token_with_exactly_32_characters_is_accepted() -> None:
    settings = make_settings(internal_service_token="y" * 32)

    assert settings.internal_service_token.get_secret_value() == "y" * 32


@pytest.mark.parametrize("port", [0, -1, 65536, "not-a-port"])
def test_invalid_numeric_port_is_rejected(port: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(db_port=port)


@pytest.mark.parametrize("port", [1, 5432, 65535])
def test_valid_port_is_accepted(port: int) -> None:
    settings = make_settings(db_port=port)

    assert settings.db_port == port


def test_settings_repr_and_serialization_redact_secrets() -> None:
    settings = make_settings()

    rendered = repr(settings)
    json_output = settings.model_dump_json()

    assert VALID_DB_PASSWORD not in rendered
    assert VALID_JWT_SECRET not in rendered
    assert VALID_INTERNAL_SERVICE_TOKEN not in rendered
    assert VALID_DB_PASSWORD not in json_output
    assert VALID_JWT_SECRET not in json_output
    assert VALID_INTERNAL_SERVICE_TOKEN not in json_output
    assert "**********" in json_output


def test_valid_bootstrap_admin_settings_are_loaded_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", "  Admin@Medical-Center.Example ")
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", VALID_ADMIN_PASSWORD)

    settings = BootstrapAdminSettings()

    assert settings.bootstrap_admin_email == "admin@medical-center.example"
    assert settings.bootstrap_admin_password.get_secret_value() == VALID_ADMIN_PASSWORD


def test_bootstrap_admin_settings_are_optional_for_service_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = make_settings()

    assert settings is not None
    assert "AUTH_BOOTSTRAP_ADMIN_EMAIL" not in repr(settings)


def test_bootstrap_admin_settings_require_both_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValidationError) as error_info:
        BootstrapAdminSettings()

    error_fields = {error["loc"][0] for error in error_info.value.errors()}
    assert error_fields == {"bootstrap_admin_email", "bootstrap_admin_password"}

    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", VALID_ADMIN_EMAIL)
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", VALID_ADMIN_PASSWORD)
    assert BootstrapAdminSettings().bootstrap_admin_email == VALID_ADMIN_EMAIL


def test_bootstrap_admin_settings_validate_email() -> None:
    with pytest.raises(ValidationError):
        BootstrapAdminSettings(
            bootstrap_admin_email="not-an-email",
            bootstrap_admin_password=VALID_ADMIN_PASSWORD,
        )


@pytest.mark.parametrize(
    "password",
    [
        "change_me_auth_bootstrap_admin_password",
        "Short1",
        "abcdefgh",
        "12345678",
        "!@#$%^&*",
    ],
)
def test_bootstrap_admin_settings_reject_invalid_passwords(password: str) -> None:
    with pytest.raises(ValidationError):
        BootstrapAdminSettings(
            bootstrap_admin_email=VALID_ADMIN_EMAIL,
            bootstrap_admin_password=password,
        )


def test_bootstrap_admin_settings_repr_redacts_password() -> None:
    settings = BootstrapAdminSettings(
        bootstrap_admin_email=VALID_ADMIN_EMAIL,
        bootstrap_admin_password=VALID_ADMIN_PASSWORD,
    )

    assert VALID_ADMIN_PASSWORD not in repr(settings)
    assert VALID_ADMIN_PASSWORD not in settings.model_dump_json()
