"""Excepciones del dominio de pacientes."""


class InvalidPatientDataException(Exception):
    """Los datos del paciente incumplen las invariantes del dominio."""


class PatientAlreadyInactiveException(Exception):
    """El paciente ya se encuentra inactivo."""


class PatientAlreadyActiveException(Exception):
    """El paciente ya se encuentra activo."""


class PatientInactiveException(Exception):
    """El paciente inactivo no admite modificaciones estándar."""


class DuplicateDniException(Exception):
    """Ya existe un paciente registrado con el DNI indicado."""


class PatientNotFoundException(Exception):
    """No existe un paciente con el identificador indicado."""


class AccountAlreadyLinkedException(Exception):
    """La cuenta indicada ya está vinculada a otro paciente."""


class LinkedAccountConflictException(Exception):
    """La cuenta vinculada está reservada por otro registro."""


class AccountNotEligibleException(Exception):
    """La cuenta no existe o no tiene rol de paciente."""


class PatientNotLinkedException(Exception):
    """La cuenta autenticada no tiene un paciente vinculado."""


class PatientAccessRevokedException(Exception):
    """La cuenta perdió la elegibilidad de paciente."""
