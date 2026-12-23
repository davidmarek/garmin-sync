"""Swimming in a pool or in open water."""

from __future__ import annotations

from typing import Any

from garmin_sync.activities.laps import general_laps
from garmin_sync.activities.sport import Cadence, Sport
from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, pace_per_100m, rounded

# What a rest at the wall still has in common with a lap that was swum.
REST_FIELDS = (
    "lap",
    "start_offset_s",
    "workout_step",
    "ended_by",
    "timer_duration_s",
    "avg_heart_rate_bpm",
    "max_heart_rate_bpm",
)


class Swimming(Sport):
    cadence = Cadence("cadence_strokes_per_min")
    distance_name = "distance_m"

    def matches(self, type_key: str, activity: Message) -> bool:
        return "swimming" in type_key

    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        return {f"{prefix}pace_min_per_100m": pace_per_100m(meters_per_second)}

    def list_row(self, row: dict[str, Any], activity: Message) -> dict[str, Any]:
        return row

    def details(self, details: dict[str, Any], activity: Message) -> dict[str, Any]:
        summary = activity.get("summaryDTO") or {}
        length = summary.get("poolLength")
        unit = (summary.get("unitOfPoolLength") or {}).get("unitKey")
        return details | {
            "max_speed_kmh": None,
            "pool_length": f"{length:g} {unit}" if length and unit else None,
            "pool_lengths_swum": summary.get("numberOfActiveLengths"),
            "strokes": summary.get("totalNumberOfStrokes"),
            "avg_swolf": rounded(summary.get("averageSWOLF")),
        }

    def laps(self, recording: Recording) -> dict[str, Any]:
        return {
            "laps": [
                _rest(shaped)
                if lap.get("num_active_lengths") == 0
                else compact(shaped | _swum(recording, lap))
                for shaped, lap in zip(general_laps(recording, self), recording.laps, strict=True)
            ]
        }


def _rest(lap: dict[str, Any]) -> dict[str, Any]:
    return {name: lap[name] for name in REST_FIELDS if name in lap} | {"intensity": "rest"}


def _swum(recording: Recording, lap: Message) -> dict[str, Any]:
    first, count = lap.get("first_length_index"), lap.get("num_lengths")
    lengths = (
        [
            length
            for length in recording.lengths
            if first <= length.get("message_index", -1) < first + count
            and length.get("length_type") == "active"
        ]
        if first is not None and count
        else []
    )
    return {
        "stroke": lap.get("swim_stroke"),
        "strokes": lap.get("total_strokes"),
        "seconds_per_length": [round(length["total_timer_time"]) for length in lengths] or None,
        "strokes_per_length": [length.get("total_strokes") for length in lengths] or None,
    }
