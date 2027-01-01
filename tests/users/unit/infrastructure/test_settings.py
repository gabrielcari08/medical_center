"""Pruebas unitarias de la configuración del servicio de usuarios."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from services.users.app.config import JWT_ALGORITHM, USERS_DATABASE_NAME, Settings

VALID_DB_USER = "users_service"
VALID_DB_PASSWORD = "db-password-canary-123"
VALID_JWT_SECRET = "jwt-secret-canary-with-at-least-32-characters"
VALID_INTERNAL_TOKEN = "internal-token-canary-with-at-least-32-chars"

ENVIRONMENT_VARIABLES = (
    "USERS_DB_USER",
    "USERS_DB_PASSWORD",
    "USERS_DB_HOST",
    "USERS_DB_PORT",
    "AUTH_JWT_SECRET",
    "INTERNAL_SERVICE_TOKEN",
    "USERS_AUTH_BASE_URL",
    "USERS_APPOINTMENTS_BASE_URL",
    "USERS_AUTH_TIMEOUT_SECONDS",
    "USERS_APPOINTMENTS_TIMEOUT_SECONDS",
    "USERS_RECONCILIATION_ENABLED",
    "USERS_RECONCILIATION_INTERVAL_SECONDS",
    "USERS_RECONCILIATION_BATCH_SIZE",
)


@pytest.fixture(autouse=True)
def clear_users_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in ENVIRONMENT_VARIABLES:
        monkeypatch.delenv(variable, raising=False)


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "db_user": VALID_DB_USER,
        "db_password": VALID_DB_PASSWORD,
        "jwt_secret": VALID_JWT_SECRET,
        "internal_service_token": VALID_INTERNAL_TOKEN,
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
    assert settings.internal_service_token.get_secret_value() == VALID_INTERNAL_TOKEN
    assert settings.auth_base_url == "http://auth:8001"
    assert settings.appointments_base_url is None
    assert settings.auth_timeout_seconds == 3.0
    assert settings.appointments_timeout_seconds == 3.0
    assert settings.reconciliation_enabled is True
    assert settings.reconciliation_interval_seconds == 60
    assert settings.reconciliation_batch_size == 200


def test_fixed_constants_are_not_configurable_through_settings() -> None:
    assert USERS_DATABASE_NAME == "users_db"
    assert JWT_ALGORITHM == "HS256"

    settings = make_settings()

    assert set(type(settings).model_fields) == {
        "db_user",
        "db_password",
        "db_host",
        "db_port",
        "jwt_secret",
        "internal_service_token",
        "auth_base_url",
        "appointments_base_url",
        "auth_timeout_seconds",
        "appointments_timeout_seconds",
        "reconciliation_enabled",
        "reconciliation_interval_seconds",
        "reconciliation_batch_size",
    }


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USERS_DB_USER", "env_user")
    monkeypatch.setenv("USERS_DB_PASSWORD", VALID_DB_PASSWORD)
    monkeypatch.setenv("USERS_DB_HOST", "db.internal")
    monkeypatch.setenv("USERS_DB_PORT", "6543")
    monkeypatch.setenv("AUTH_JWT_SECRET", VALID_JWT_SECRET)
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", VALID_INTERNAL_TOKEN)
    monkeypatch.setenv("USERS_AUTH_BASE_URL", "https://auth.internal:9000/")
    monkeypatch.setenv("USERS_APPOINTMENTS_BASE_URL", "http://appointments:8002/")
    monkeypatch.setenv("USERS_AUTH_TIMEOUT_SECONDS", "1.5")
    monkeypatch.setenv("USERS_APPOINTMENTS_TIMEOUT_SECONDS", "2.5")
    monkeypatch.setenv("USERS_RECONCILIATION_ENABLED", "false")
    monkeypatch.setenv("USERS_RECONCILIATION_INTERVAL_SECONDS", "120")
    monkeypatch.setenv("USERS_RECONCILIATION_BATCH_SIZE", "50")

    settings = Settings()

    assert settings.db_user == "env_user"
    assert settings.db_password.get_secret_value() == VALID_DB_PASSWORD
    assert settings.db_host == "db.internal"
    assert settings.db_port == 6543
    assert settings.jwt_secret.get_secret_value() == VALID_JWT_SECRET
    assert settings.internal_service_token.get_secret_value() == VALID_INTERNAL_TOKEN
    assert settings.auth_base_url == "https://auth.internal:9000"
    assert settings.appointments_base_url == "http://appointments:8002"
    assert settings.auth_timeout_seconds == 1.5
    assert settings.appointments_timeout_seconds == 2.5
    assert settings.reconciliation_enabled is False
    assert settings.reconciliation_interval_seconds == 120
    assert settings.reconciliation_batch_size == 50


def test_database_url_uses_psycopg_and_encodes_credentials() -> None:
    settings = make_settings(
        db_user="users user",
        db_password="p@ss/word+1",
        db_host="postgres",
        db_port=5432,
    )

    assert settings.database_url == (
        "postgresql+psycopg://users%20user:p%40ss%2Fword%2B1@postgres:5432/users_db"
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
        "internal_service_token": VALID_INTERNAL_TOKEN,
    }
    values.pop(missing_field)

    with pytest.raises(ValidationError) as error_info:
        Settings(**values)

    expected_loc = {
        "jwt_secret": "AUTH_JWT_SECRET",
        "internal_service_token": "INTERNAL_SERVICE_TOKEN",
    }.get(missing_field, missing_field)
    assert any(error["loc"] == (expected_loc,) for error in error_info.value.errors())


def test_missing_environment_variables_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("USERS_DB_USER", VALID_DB_USER)

    with pytest.raises(ValidationError) as error_info:
        Settings()

    error_fields = {error["loc"][0] for error in error_info.value.errors()}
    assert {
        "db_password",
        "AUTH_JWT_SECRET",
        "INTERNAL_SERVICE_TOKEN",
    }.issubset(error_fields)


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
        make_settings(db_password="change_me_users_db_password")


def test_placeholder_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(jwt_secret="change_me_auth_jwt_secret_minimum_32_characters")


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(jwt_secret="x" * 31)


def test_jwt_secret_with_exactly_32_characters_is_accepted() -> None:
    settings = make_settings(jwt_secret="x" * 32)

    assert settings.jwt_secret.get_secret_value() == "x" * 32


def test_placeholder_internal_service_token_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            internal_service_token="change_me_internal_service_token_minimum_32_characters"
        )


def test_short_internal_service_token_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(internal_service_token="x" * 31)


def test_internal_service_token_with_exactly_32_characters_is_accepted() -> None:
    settings = make_settings(internal_service_token="x" * 32)

    assert settings.internal_service_token.get_secret_value() == "x" * 32


@pytest.mark.parametrize("port", [0, -1, 65536, "not-a-port"])
def test_invalid_numeric_port_is_rejected(port: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(db_port=port)


@pytest.mark.parametrize("port", [1, 5432, 65535])
def test_valid_port_is_accepted(port: int) -> None:
    settings = make_settings(db_port=port)

    assert settings.db_port == port


@pytest.mark.parametrize("field_name", ["auth_base_url"])
@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "auth:8001",
        "ftp://auth:8001",
        "http://",
        "http:///path",
    ],
)
def test_invalid_auth_base_url_is_rejected(field_name: str, url: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{field_name: url})


@pytest.mark.parametrize(
    "url",
    [
        "",
        "appointments:8002",
        "ftp://appointments:8002",
        "http://",
    ],
)
def test_invalid_appointments_base_url_is_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(appointments_base_url=url)


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("http://auth:8001", "http://auth:8001"),
        ("http://auth:8001/", "http://auth:8001"),
        ("https://auth.internal/api###", "https://auth.internal/api###"),
        ("  https://auth.internal/  ", "https://auth.internal"),
    ],
)
def test_valid_auth_base_url_is_normalized(raw_url: str, expected: str) -> None:
    settings = make_settings(auth_base_url=raw_url)

    assert settings.auth_base_url == expected


def test_appointments_base_url_accepts_none_and_normalizes_trailing_slash() -> None:
    assert make_settings(appointments_base_url=None).appointments_base_url is None
    normalized = make_settings(appointments_base_url="http://appointments:8002/")
    assert normalized.appointments_base_url == "http://appointments:8002"


@pytest.mark.parametrize(
    "field_name",
    ["auth_timeout_seconds", "appointments_timeout_seconds"],
)
@pytest.mark.parametrize("timeout", [0, -1, 30.01, 31, "not-a-number"])
def test_invalid_timeout_is_rejected(field_name: str, timeout: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{field_name: timeout})


@pytest.mark.parametrize(
    "field_name",
    ["auth_timeout_seconds", "appointments_timeout_seconds"],
)
@pytest.mark.parametrize("timeout", [0.1, 3.0, 30.0])
def test_valid_timeout_is_accepted(field_name: str, timeout: float) -> None:
    settings = make_settings(**{field_name: timeout})

    assert getattr(settings, field_name) == timeout


@pytest.mark.parametrize("interval", [4, 0, -1, 3601, "not-a-number"])
def test_invalid_reconciliation_interval_is_rejected(interval: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(reconciliation_interval_seconds=interval)


@pytest.mark.parametrize("interval", [5, 60, 3600])
def test_valid_reconciliation_interval_is_accepted(interval: int) -> None:
    settings = make_settings(reconciliation_interval_seconds=interval)

    assert settings.reconciliation_interval_seconds == interval


@pytest.mark.parametrize("batch_size", [0, -1, 501, "not-a-number"])
def test_invalid_reconciliation_batch_size_is_rejected(batch_size: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(reconciliation_batch_size=batch_size)


@pytest.mark.parametrize("batch_size", [1, 200, 500])
def test_valid_reconciliation_batch_size_is_accepted(batch_size: int) -> None:
    settings = make_settings(reconciliation_batch_size=batch_size)

    assert settings.reconciliation_batch_size == batch_size


def test_settings_repr_and_serialization_redact_secrets() -> None:
    settings = make_settings()

    rendered = repr(settings)
    json_output = settings.model_dump_json()

    for canary in (VALID_DB_PASSWORD, VALID_JWT_SECRET, VALID_INTERNAL_TOKEN):
        assert canary not in rendered
        assert canary not in json_output
    assert "**********" in json_output
