"""Small conversions shared by everything the tools return."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def compact(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def rounded(value: float | None, digits: int = 0) -> float | int | None:
    if value is None:
        return None
    return round(value, digits) if digits else round(value)


def kmh(meters_per_second: float | None) -> float | None:
    return None if meters_per_second is None else round(meters_per_second * 3.6, 2)


def pace(meters_per_second: float | None) -> str | None:
    """Minutes and seconds per kilometre, such as 5:45."""
    if not meters_per_second:
        return None
    return clock(1000 / meters_per_second)


def pace_per_100m(meters_per_second: float | None) -> str | None:
    return clock(100 / meters_per_second) if meters_per_second else None


def clock(seconds: float) -> str:
    whole_minutes, rest = divmod(round(seconds), 60)
    return f"{whole_minutes}:{rest:02}"


def minutes(seconds: float | None) -> int | None:
    return None if seconds is None else round(seconds / 60)


def local_time(epoch_ms: int | None) -> str | None:
    """Garmin's "local" timestamps are wall-clock time written as if it were UTC."""
    if epoch_ms is None:
        return None
    return datetime.fromtimestamp(epoch_ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M")


def to_second(timestamp: str | None) -> str | None:
    """Trim fractions from Garmin's timestamps and use the ISO separator."""
    return timestamp[:19].replace(" ", "T") if timestamp else None
