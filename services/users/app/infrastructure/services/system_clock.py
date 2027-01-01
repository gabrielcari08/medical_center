"""Reloj del sistema basado en la hora UTC actual."""

from __future__ import annotations

from datetime import UTC, datetime

from services.users.app.domain.services.clock import Clock


class SystemClock(Clock):
    """Reloj inyectable que devuelve la hora actual en UTC."""

    def now(self) -> datetime:
        """Devuelve la fecha y hora actual con zona horaria UTC."""
        return datetime.now(UTC)
