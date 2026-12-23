"""Skiing or snowboarding with lifts, where Garmin counts riding the lifts as part of it."""

from __future__ import annotations

from typing import Any

from garmin_sync.activities.laps import general_laps
from garmin_sync.activities.samples import average, start_offset
from garmin_sync.activities.splits import split_summary
from garmin_sync.activities.sport import Cadence, Sport
from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, kmh, rounded

# Garmin's totals that include the lifts.
MISLEADING = (
    "distance_m",
    "avg_speed_kmh",
    "avg_moving_speed_kmh",
    "elevation_gain_m",
    "elevation_loss_m",
    "moving_duration_s",
)

# Garmin's distance per run is about 20 m short of the track recorded during that run, for a reason
# it doesn't give. Its total for all runs does match the track, so that is the one to trust.
SKI_RUNS_NOTE = (
    "Ski runs, without the lifts. Garmin measures single runs slightly short, so they "
    "can add up to a little less than skied_distance_m, which is the more accurate total."
)


class LiftSkiing(Sport):
    cadence = Cadence("cadence_rpm")
    distance_name = "distance_including_lifts_m"

    def matches(self, type_key: str, activity: Message) -> bool:
        """Go by what was recorded: not every ski type has lifts, and snowboarding can."""
        return bool(
            split_summary(activity, "SKI_RUN_SPLIT") and split_summary(activity, "SKI_LIFT_SPLIT")
        )

    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        return {f"{prefix}speed_kmh": kmh(meters_per_second)}

    def list_row(self, row: dict[str, Any], activity: Message) -> dict[str, Any]:
        return _with_lifts_apart(row, activity)

    def details(self, details: dict[str, Any], activity: Message) -> dict[str, Any]:
        return _with_lifts_apart(details, activity)

    def laps(self, recording: Recording) -> dict[str, Any]:
        # Garmin's own laps mix runs with lifts.
        runs = _ski_runs(recording)
        if not runs:
            return {"laps": general_laps(recording, self)}
        return {"laps_are": SKI_RUNS_NOTE, "laps": runs}


def _with_lifts_apart(shaped: dict[str, Any], activity: Message) -> dict[str, Any]:
    runs = split_summary(activity, "SKI_RUN_SPLIT") or {}
    lifts = split_summary(activity, "SKI_LIFT_SPLIT") or {}
    return {key: value for key, value in shaped.items() if key not in MISLEADING} | {
        "ski_runs": runs.get("noOfSplits"),
        "skied_distance_m": rounded(runs.get("distance")),
        "skied_descent_m": rounded(runs.get("elevationLoss")),
        "skiing_timer_duration_s": rounded(runs.get("duration")),
        # Garmin leaves this out of the activity list.
        "skiing_moving_duration_s": rounded(runs.get("movingDuration")),
        "longest_ski_run_m": rounded(runs.get("maxDistance")),
        "lift_rides": lifts.get("noOfSplits"),
        "lift_distance_m": rounded(lifts.get("distance")),
        "lift_timer_duration_s": rounded(lifts.get("duration")),
    }


def _ski_runs(recording: Recording) -> list[dict[str, Any]]:
    start = recording.splits[0].get("start_time") if recording.splits else None
    runs = [split for split in recording.splits if split.get("split_type") == "ski_run_split"]
    return [
        compact(
            {
                "lap": number,
                "start_offset_s": start_offset(run, start),
                "distance_m": rounded(run.get("total_distance")),
                "descent_m": run.get("total_descent"),
                "timer_duration_s": rounded(run.get("total_timer_time")),
                "moving_duration_s": rounded(run.get("total_moving_time")),
                "max_speed_kmh": kmh(run.get("max_speed")),
                "avg_heart_rate_bpm": average(
                    [
                        sample
                        for sample in recording.samples
                        if "timestamp" in sample
                        and run["start_time"] <= sample["timestamp"] <= run["end_time"]
                    ]
                    if "start_time" in run and "end_time" in run
                    else [],
                    lambda sample: sample.get("heart_rate"),
                ),
            }
        )
        for number, run in enumerate(runs, start=1)
    ]
