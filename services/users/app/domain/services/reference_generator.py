"""Contrato para generar referencias opacas de vínculo."""

from __future__ import annotations

from abc import ABC, abstractmethod


class OpaqueReferenceGenerator(ABC):
    """Interfaz abstracta de generación de referencias opacas aleatorias."""

    @abstractmethod
    def generate(self) -> str:
        """Devuelve una referencia impredecible y segura para URL."""
