"""Excepciones del dominio de autenticación."""

from app.domain.exceptions.internal_exceptions import (
    InvalidInternalServiceTokenException,
)

__all__ = ["InvalidInternalServiceTokenException"]
