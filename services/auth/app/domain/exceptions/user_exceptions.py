"""Excepciones de usuario y administración de roles."""


class DuplicateEmailException(Exception):
    """Ya existe una cuenta registrada con el email indicado."""


class UserNotFoundException(Exception):
    """No existe un usuario con el identificador indicado."""


class SelfRoleChangeException(Exception):
    """Un administrador no puede cambiar su propio rol."""


class LastAdminProtectionException(Exception):
    """La operación dejaría al sistema sin ningún administrador."""
