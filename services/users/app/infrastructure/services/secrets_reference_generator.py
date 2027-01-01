"""Generador de referencias opacas seguras para URL."""

from __future__ import annotations

import secrets

from services.users.app.domain.services.reference_generator import OpaqueReferenceGenerator


class SecretsReferenceGenerator(OpaqueReferenceGenerator):
    """Genera referencias aleatorias sin derivarse de datos personales."""

    def generate(self) -> str:
        """Devuelve una referencia aleatoria URL-safe de 32 caracteres."""
        return secrets.token_urlsafe(24)
