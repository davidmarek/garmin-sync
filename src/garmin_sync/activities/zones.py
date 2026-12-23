"""Time in heart rate and power zones."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from garmin_sync.fit import Message, Recording
from garmin_sync.units import minutes


def _zone_times(recording: Recording, reference: str, index: int = 0) -> Message:
    return next(
        (
            times
            for times in recording.times_in_zones
            if times.get("reference_mesg") == reference and times.get("reference_index", 0) == index
        ),
        {},
    )


def _five_zones(values: tuple | None, convert: Callable) -> list | None:
    """FIT lists the time below zone 1 first, then zones 1 to 5."""
    zones = [value or 0 for value in (values or ())[1:6]]
    return [convert(zone) for zone in zones] if any(zones) else None


def zone_totals(recording: Recording) -> dict[str, Any]:
    times = _zone_times(recording, "session")
    heart_rate, power = times.get("time_in_hr_zone"), times.get("time_in_power_zone")

    def starts(boundaries: tuple | None) -> list | None:
        # The top of "below zone 1" is where zone 1 starts, and so on.
        found = [boundary for boundary in (boundaries or ())[:5] if boundary]
        return found if len(found) == 5 else None

    zones: dict[str, Any] = {}
    if heart_rate and any(heart_rate):
        zones |= {
            "minutes_below_heart_rate_zone_1": minutes(heart_rate[0]),
            "minutes_in_heart_rate_zones_1_to_5": _five_zones(heart_rate, minutes),
            "heart_rate_zones_1_to_5_start_bpm": starts(times.get("hr_zone_high_boundary")),
        }
    if power and any(power) and starts(times.get("power_zone_high_boundary")):
        zones |= {
            "minutes_in_power_zones_1_to_5": _five_zones(power, minutes),
            "power_zones_1_to_5_start_w": starts(times.get("power_zone_high_boundary")),
            "threshold_power_w": times.get("functional_threshold_power"),
        }
    return zones


def lap_zone_seconds(recording: Recording, lap_index: int) -> list[int] | None:
    return _five_zones(_zone_times(recording, "lap", lap_index).get("time_in_hr_zone"), round)
