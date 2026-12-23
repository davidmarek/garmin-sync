"""Reads values that FIT files name or scale in more than one way."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from statistics import fmean

from garmin_sync.activities.sport import Cadence
from garmin_sync.fit import Message
from garmin_sync.units import rounded


def speed_of(values: Message, prefix: str = "") -> float | None:
    return values.get(f"enhanced_{prefix}speed", values.get(f"{prefix}speed"))


def cadence_of(values: Message, prefix: str, cadence: Cadence) -> int | None:
    for name in ("running_cadence", "cadence"):
        whole = values.get(f"{prefix}{name}")
        if whole is not None:
            total = whole + (values.get(f"{prefix}fractional_cadence") or 0)
            return round(total * cadence.factor)
    return None


def start_offset(message: Message, start: datetime | None) -> int | None:
    if start is None or "start_time" not in message:
        return None
    return round((message["start_time"] - start).total_seconds())


def average(samples: list[Message], read: Callable, digits: int = 0) -> float | int | None:
    values = [value for value in map(read, samples) if value is not None]
    return rounded(fmean(values), digits) if values else None
