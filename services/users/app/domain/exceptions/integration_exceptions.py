"""Excepciones de dependencias externas del servicio de usuarios."""


class AccountDirectoryUnavailableException(Exception):
    """El directorio de cuentas de autenticación no está disponible."""


class AppointmentsDirectoryUnavailableException(Exception):
    """El directorio de citas no está disponible o devolvió datos inválidos."""
