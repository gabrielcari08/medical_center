"""Caso de uso para el cierre de sesión sin estado en servidor."""

from __future__ import annotations


class LogoutUseCase:
    """Acepta el cierre de sesión sin revocar ni modificar tokens."""

    def execute(self) -> None:
        """No realiza cambios de estado; el cliente descarta el token."""
        return None
