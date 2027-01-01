"""Pruebas unitarias del motor y la fábrica de sesiones de usuarios."""

from __future__ import annotations

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from services.users.app.config import Settings
from services.users.app.infrastructure.db import session as session_module
from services.users.app.infrastructure.db.session import create_engine_and_session_factory

DB_USER = "users_service"
DB_PASSWORD = "S3cret!Passw0rd?#"
JWT_SECRET = "test-users-jwt-secret-with-at-least-32-characters"
INTERNAL_TOKEN = "test-internal-service-token-with-at-least-32-characters"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "db_user": DB_USER,
        "db_password": DB_PASSWORD,
        "db_host": "postgres",
        "db_port": 5432,
        "jwt_secret": JWT_SECRET,
        "internal_service_token": INTERNAL_TOKEN,
    }
    values.update(overrides)
    return Settings(**values)


def test_create_engine_uses_psycopg_sync_dialect_and_users_db() -> None:
    settings = make_settings(db_host="db.internal", db_port=6543)

    engine, _ = create_engine_and_session_factory(settings)
    try:
        assert isinstance(engine, Engine)
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
        assert engine.dialect.is_async is False
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.username == DB_USER
        assert engine.url.host == "db.internal"
        assert engine.url.port == 6543
        assert engine.url.database == "users_db"
    finally:
        engine.dispose()


def test_engine_url_percent_encodes_credentials_without_connecting() -> None:
    settings = make_settings(db_user="users service@corp", db_password=DB_PASSWORD)

    engine, _ = create_engine_and_session_factory(settings)
    try:
        assert "users%20service%40corp" in settings.database_url
        assert "S3cret%21Passw0rd%3F%23" in settings.database_url
        assert settings.database_url.endswith("@postgres:5432/users_db")

        rendered = engine.url.render_as_string(hide_password=False)
        assert engine.url.username == "users service@corp"
        assert "S3cret%21Passw0rd%3F%23" in rendered
        assert rendered.endswith("@postgres:5432/users_db")
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()


def test_create_engine_enables_pool_pre_ping() -> None:
    engine, _ = create_engine_and_session_factory(make_settings())
    try:
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


def test_session_factory_creates_bound_sessions_without_connecting() -> None:
    engine, session_factory = create_engine_and_session_factory(make_settings())
    try:
        assert session_factory.kw["bind"] is engine
        assert issubclass(session_factory.class_, Session)

        session = session_factory()
        try:
            assert isinstance(session, Session)
            assert session.bind is engine
            assert engine.pool.checkedout() == 0
        finally:
            session.close()
    finally:
        engine.dispose()


def test_engine_and_session_factory_repr_do_not_expose_password() -> None:
    settings = make_settings()
    engine, session_factory = create_engine_and_session_factory(settings)

    try:
        assert DB_PASSWORD not in repr(settings)
        assert DB_PASSWORD not in repr(engine)
        assert DB_PASSWORD not in str(engine.url)
        assert DB_PASSWORD not in repr(engine.url)
        assert DB_PASSWORD not in repr(session_factory)
        assert DB_PASSWORD not in engine.url.render_as_string(hide_password=True)
        assert "S3cret" not in str(engine.url)
    finally:
        engine.dispose()


def test_engine_creation_error_does_not_add_credentials_or_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def failing_create_engine(url: str, **kwargs: object) -> Engine:
        raise RuntimeError("engine creation failed")

    monkeypatch.setattr(session_module, "create_engine", failing_create_engine)
    settings = make_settings()

    with caplog.at_level("DEBUG"), pytest.raises(RuntimeError) as exc_info:
        session_module.create_engine_and_session_factory(settings)

    message = str(exc_info.value)
    assert message == "engine creation failed"
    assert DB_PASSWORD not in message
    assert JWT_SECRET not in message
    assert INTERNAL_TOKEN not in message
    assert not caplog.records
