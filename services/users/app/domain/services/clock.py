"""Contrato para obtener la hora actual del sistema."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime


class Clock(ABC):
    """Interfaz abstracta de reloj inyectable."""

    @abstractmethod
    def now(self) -> datetime:
        """Devuelve la fecha y hora actual con zona horaria UTC."""
