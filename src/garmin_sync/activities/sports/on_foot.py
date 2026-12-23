"""Running, walking and hiking."""

from __future__ import annotations

from typing import Any

from garmin_sync.activities.laps import general_laps
from garmin_sync.activities.splits import split_summary
from garmin_sync.activities.sport import Cadence, Sport
from garmin_sync.fit import Message, Recording
from garmin_sync.units import kmh, pace, rounded

# Garmin's types of running, walking and hiking. Most contain one of the first three.
TYPES = (
    "running",
    "walking",
    "hiking",
    "canicross",
    "obstacle_run",
    "rucking",
    "ultra_run",
    "virtual_run",
)


class OnFoot(Sport):
    # The watch counts one foot.
    cadence = Cadence("cadence_steps_per_min", factor=2)
    distance_name = "distance_m"

    def matches(self, type_key: str, activity: Message) -> bool:
        return any(name in type_key for name in TYPES)

    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        return {
            f"{prefix}pace_min_per_km": pace(meters_per_second),
            f"{prefix}speed_kmh": kmh(meters_per_second),
        }

    def list_row(self, row: dict[str, Any], activity: Message) -> dict[str, Any]:
        return row

    def details(self, details: dict[str, Any], activity: Message) -> dict[str, Any]:
        summary = activity.get("summaryDTO") or {}

        def duration(movement: str) -> int | None:
            return rounded((split_summary(activity, movement) or {}).get("duration"))

        return details | {
            "grade_adjusted_pace_min_per_km": pace(summary.get("avgGradeAdjustedSpeed")),
            "running_duration_s": duration("RWD_RUN"),
            "walking_duration_s": duration("RWD_WALK"),
            "standing_duration_s": duration("RWD_STAND"),
        }

    def laps(self, recording: Recording) -> dict[str, Any]:
        return {"laps": general_laps(recording, self)}
