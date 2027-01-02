"""Pruebas unitarias del motor y la fábrica de sesiones."""

from __future__ import annotations

from app.config import Settings
from app.infrastructure.db.session import create_engine_and_session_factory
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from tests.auth.conftest import TEST_INTERNAL_SERVICE_TOKEN

DB_PASSWORD = "S3cret!Passw0rd?#"
JWT_SECRET = "test-jwt-secret-with-at-least-32-characters"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "db_user": "auth_service",
        "db_password": DB_PASSWORD,
        "db_host": "postgres",
        "db_port": 5432,
        "jwt_secret": JWT_SECRET,
        "internal_service_token": TEST_INTERNAL_SERVICE_TOKEN,
    }
    values.update(overrides)
    return Settings(**values)


def test_create_engine_uses_psycopg_sync_dialect_and_auth_db() -> None:
    settings = make_settings(db_host="db.internal", db_port=6543)

    engine, _ = create_engine_and_session_factory(settings)
    try:
        assert isinstance(engine, Engine)
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
        assert engine.dialect.is_async is False
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.username == "auth_service"
        assert engine.url.host == "db.internal"
        assert engine.url.port == 6543
        assert engine.url.database == "auth_db"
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
    engine, session_factory = create_engine_and_session_factory(make_settings())

    try:
        assert DB_PASSWORD not in repr(engine)
        assert DB_PASSWORD not in str(engine.url)
        assert DB_PASSWORD not in repr(engine.url)
        assert DB_PASSWORD not in repr(session_factory)
        assert DB_PASSWORD not in engine.url.render_as_string(hide_password=True)
    finally:
        engine.dispose()
