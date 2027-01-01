"""Motor y fábrica de sesiones de SQLAlchemy para users_db."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from services.users.app.config import Settings


def create_engine_and_session_factory(
    settings: Settings,
) -> tuple[Engine, sessionmaker[Session]]:
    """Crea el motor sincrónico y la fábrica de sesiones configurados."""
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    session_factory = sessionmaker(bind=engine, class_=Session)
    return engine, session_factory
