"""Excepciones de acceso y autenticación del servicio de usuarios."""


class InvalidTokenException(Exception):
    """El token no está presente, está mal formado o no es válido."""


class TokenExpiredException(Exception):
    """El token de acceso ha expirado."""


class ForbiddenException(Exception):
    """El rol autenticado no tiene permiso para la operación."""


class InvalidInternalServiceTokenException(Exception):
    """El token de servicio interno falta o no coincide."""
