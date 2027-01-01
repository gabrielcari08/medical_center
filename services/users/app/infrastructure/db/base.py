"""Clase base declarativa de SQLAlchemy 2.0 para usuarios."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base declarativa compartida por los modelos ORM de usuarios."""
