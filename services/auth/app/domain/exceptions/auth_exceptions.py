"""Excepciones de autenticación y autorización."""


class InvalidCredentialsException(Exception):
    """Las credenciales de inicio de sesión no son válidas."""


class InvalidTokenException(Exception):
    """El token no está presente, está mal formado o no es válido."""


class TokenExpiredException(Exception):
    """El token de acceso ha expirado."""


class ForbiddenException(Exception):
    """El rol autenticado no tiene permiso para la operación."""
