"""Excepciones para la autenticación de servicios internos."""


class InvalidInternalServiceTokenException(Exception):
    """El token de servicio interno falta, está vacío o no es válido."""
