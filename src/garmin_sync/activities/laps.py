"""Laps as any sport has them."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from garmin_sync.activities.samples import cadence_of, speed_of, start_offset
from garmin_sync.activities.sport import Sport
from garmin_sync.activities.zones import lap_zone_seconds
from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, rounded


def general_laps(recording: Recording, sport: Sport) -> list[dict[str, Any]]:
    start = next((lap["start_time"] for lap in recording.laps if "start_time" in lap), None)
    return [
        _lap(recording, position, lap, start, sport) for position, lap in enumerate(recording.laps)
    ]


def _lap(
    recording: Recording, position: int, lap: Message, start: datetime | None, sport: Sport
) -> dict[str, Any]:
    ended_by = lap.get("lap_trigger")
    step = lap.get("wkt_step_index")
    return compact(
        {
            "lap": position + 1,
            "start_offset_s": start_offset(lap, start),
            "workout_step": None if step is None else step + 1,
            "intensity": lap.get("intensity"),
            # A number is a trigger that the public FIT profile does not name.
            "ended_by": ended_by if isinstance(ended_by, str) else None,
            "timer_duration_s": rounded(lap.get("total_timer_time")),
            "avg_heart_rate_bpm": lap.get("avg_heart_rate"),
            "max_heart_rate_bpm": lap.get("max_heart_rate"),
            "distance_m": rounded(lap.get("total_distance")),
            **sport.speed("avg_", speed_of(lap, "avg_")),
            "seconds_in_heart_rate_zones_1_to_5": lap_zone_seconds(
                recording, lap.get("message_index", position)
            ),
            f"avg_{sport.cadence.name}": cadence_of(lap, "avg_", sport.cadence),
            "avg_power_w": lap.get("avg_power"),
            "avg_ground_contact_ms": rounded(lap.get("avg_stance_time")),
            "avg_stride_length_cm": _tenth(lap.get("avg_step_length")),
            "avg_respiration_breaths_per_min": rounded(lap.get("enhanced_avg_respiration_rate")),
            "ascent_m": lap.get("total_ascent"),
            "descent_m": lap.get("total_descent"),
        }
    )


def _tenth(value: float | None) -> int | None:
    return None if value is None else round(value / 10)
