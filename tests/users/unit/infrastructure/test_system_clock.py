"""Pruebas unitarias del reloj del sistema."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from services.users.app.domain.services.clock import Clock
from services.users.app.infrastructure.services.system_clock import SystemClock


def test_clock_implements_clock_contract() -> None:
    assert isinstance(SystemClock(), Clock)


def test_now_returns_timezone_aware_utc_datetime() -> None:
    before = datetime.now(UTC)
    current = SystemClock().now()
    after = datetime.now(UTC)

    assert isinstance(current, datetime)
    assert current.tzinfo is UTC
    assert current.utcoffset() == timedelta(0)
    assert before <= current <= after


def test_now_advances_between_calls() -> None:
    clock = SystemClock()

    first = clock.now()
    second = clock.now()

    assert second >= first
