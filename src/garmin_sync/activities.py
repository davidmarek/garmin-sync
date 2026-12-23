"""Compact activities, with units in the field names."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from statistics import fmean
from typing import Any

from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, kmh, minutes, pace, pace_per_100m, rounded, to_second

SERIES_POINTS = 150
# Above this, the time series points at the zoom, because short efforts blur together.
COARSE_SECONDS_PER_POINT = 30

# FIT and Garmin count one foot for these, so cadence doubles to steps per minute.
FOOT_SPORTS = ("running", "walking", "hiking")

MILE_M = 1609.344


class Sport:
    """What a Garmin activity type means for the numbers worth showing."""

    def __init__(self, type_key: str | None) -> None:
        self.on_foot = any(sport in (type_key or "") for sport in FOOT_SPORTS)
        self.swimming = "swimming" in (type_key or "")

    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        """Speed in the units people use for this sport."""
        return {
            f"{prefix}pace_min_per_km": pace(meters_per_second) if self.on_foot else None,
            f"{prefix}pace_min_per_100m": (
                pace_per_100m(meters_per_second) if self.swimming else None
            ),
            f"{prefix}speed_kmh": None if self.swimming else kmh(meters_per_second),
        }

    @property
    def cadence_name(self) -> str:
        if self.on_foot:
            return "cadence_steps_per_min"
        return "cadence_strokes_per_min" if self.swimming else "cadence_rpm"


def _moving_speed(activity: Message) -> float | None:
    distance, seconds = activity.get("distance"), activity.get("movingDuration")
    return distance / seconds if distance and seconds else None


def _split_summary(activity: Message, split_type: str) -> Message | None:
    return next(
        (
            split
            for split in activity.get("splitSummaries") or []
            if split.get("splitType") == split_type
        ),
        None,
    )


def _with_lifts_apart(shaped: dict[str, Any], activity: Message) -> dict[str, Any]:
    """Garmin's totals for lift skiing include riding the lifts; replace them with the skiing."""
    runs = _split_summary(activity, "SKI_RUN_SPLIT")
    lifts = _split_summary(activity, "SKI_LIFT_SPLIT")
    if not runs or not lifts:
        return shaped
    misleading = {
        "distance_m",
        "avg_speed_kmh",
        "avg_moving_speed_kmh",
        "elevation_gain_m",
        "elevation_loss_m",
        "moving_duration_s",
    }
    return {key: value for key, value in shaped.items() if key not in misleading} | compact(
        {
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
    )


# List


def activity_summary(activity: Message) -> dict[str, Any]:
    """One row of the activity list."""
    type_key = (activity.get("activityType") or {}).get("typeKey")
    sport = Sport(type_key)
    zones = [activity.get(f"hrTimeInZone_{zone}") for zone in range(1, 6)]
    shaped = compact(
        {
            "activity_id": activity["activityId"],
            "name": activity.get("activityName"),
            "type": type_key,
            "start_local": to_second(activity.get("startTimeLocal")),
            "location": activity.get("locationName"),
            "distance_m": rounded(activity.get("distance")),
            "timer_duration_s": rounded(activity.get("duration")),
            "moving_duration_s": rounded(activity.get("movingDuration")),
            "elapsed_duration_s": rounded(activity.get("elapsedDuration")),
            **sport.speed("avg_", activity.get("averageSpeed")),
            **sport.speed("avg_moving_", _moving_speed(activity)),
            "elevation_gain_m": rounded(activity.get("elevationGain")),
            "avg_heart_rate_bpm": rounded(activity.get("averageHR")),
            "max_heart_rate_bpm": rounded(activity.get("maxHR")),
            "minutes_in_heart_rate_zones_1_to_5": (
                [minutes(zone) for zone in zones] if any(zones) else None
            ),
            "training_load": rounded(activity.get("activityTrainingLoad")),
            "aerobic_training_effect_0_to_5": rounded(activity.get("aerobicTrainingEffect"), 1),
            "anaerobic_training_effect_0_to_5": rounded(activity.get("anaerobicTrainingEffect"), 1),
            "main_benefit": activity.get("trainingEffectLabel"),
            "calories_kcal": rounded(activity.get("calories")),
            **best_efforts(activity),
        }
    )
    return _with_lifts_apart(shaped, activity)


def best_efforts(activity: Message, recording: Recording | None = None) -> dict[str, Any]:
    """The fastest time over each standard distance, which Garmin only puts in the activity list.

    Garmin measures these by elapsed time: a pause in the middle counts, so a best effort can
    be longer than the whole activity's timer. With the recording, the same distances are also
    measured by timer time, which leaves the pauses out.
    """
    found = {}
    for key, seconds in activity.items():
        name, _, distance = key.partition("_")
        if name == "fastestSplit" and distance.isdecimal() and seconds:
            found[int(distance)] = round(seconds)
    track = _track_by_timer(recording) if recording and found else []
    by_timer = {
        _distance_name(meters): rounded(_fastest(track, MILE_M if meters == 1609 else meters))
        for meters in sorted(found)
    }
    return compact(
        {
            "best_efforts_timer_s": compact(by_timer) or None,
            "best_efforts_elapsed_s": {
                _distance_name(meters): found[meters] for meters in sorted(found)
            }
            or None,
            "personal_record": activity.get("pr") or None,
        }
    )


def _track_by_timer(recording: Recording) -> list[tuple[float, float]]:
    """Seconds on the timer and meters covered, for every sample with a distance."""
    changes = [
        (event["timestamp"], str(event.get("event_type")))
        for event in recording.events
        if event.get("event") == "timer" and "timestamp" in event
    ]
    samples = [s for s in recording.samples if "timestamp" in s and "distance" in s]
    track = []
    paused, stopped_at, upcoming = 0.0, None, 0
    for sample in samples:
        while upcoming < len(changes) and changes[upcoming][0] <= sample["timestamp"]:
            moment, change = changes[upcoming]
            if change.startswith("stop"):
                stopped_at = stopped_at or moment
            elif change == "start" and stopped_at:
                paused += (moment - stopped_at).total_seconds()
                stopped_at = None
            upcoming += 1
        elapsed = (sample["timestamp"] - samples[0]["timestamp"]).total_seconds()
        track.append((elapsed - paused, sample["distance"]))
    return track


def _fastest(track: list[tuple[float, float]], meters: float) -> float | None:
    """The least time over any stretch of this length, interpolating between samples."""
    best, end = None, 0
    for start_time, start_distance in track:
        goal = start_distance + meters
        while end < len(track) and track[end][1] < goal:
            end += 1
        if end == len(track):
            break
        (time_before, before), (time_after, after) = track[end - 1], track[end]
        reached = time_before + (time_after - time_before) * (goal - before) / (after - before)
        best = min(best or reached - start_time, reached - start_time)
    return best


def _distance_name(meters: int) -> str:
    if meters == 1609:
        return "1_mile"
    return f"{meters // 1000}_km" if meters % 1000 == 0 else f"{meters}_m"


# Details


def activity_details(
    activity: Message, workouts: list[Message], recording: Recording | None
) -> dict[str, Any]:
    summary = activity.get("summaryDTO") or {}
    type_key = (activity.get("activityTypeDTO") or {}).get("typeKey")
    sport = Sport(type_key)
    effort = summary.get("directWorkoutRpe")
    children = (activity.get("metadataDTO") or {}).get("childIds")
    pool_unit = (summary.get("unitOfPoolLength") or {}).get("unitKey")
    details = {
        "activity_id": activity["activityId"],
        "name": activity.get("activityName"),
        "type": type_key,
        "description": activity.get("description"),
        "start_local": to_second(summary.get("startTimeLocal")),
        "time_zone": (activity.get("timeZoneUnitDTO") or {}).get("timeZone"),
        "location": activity.get("locationName"),
        "start_latitude": rounded(summary.get("startLatitude"), 5),
        "start_longitude": rounded(summary.get("startLongitude"), 5),
        "distance_m": rounded(summary.get("distance")),
        "timer_duration_s": rounded(summary.get("duration")),
        "moving_duration_s": rounded(summary.get("movingDuration")),
        "elapsed_duration_s": rounded(summary.get("elapsedDuration")),
        **sport.speed("avg_", summary.get("averageSpeed")),
        **sport.speed("avg_moving_", _moving_speed(summary)),
        "grade_adjusted_pace_min_per_km": (
            pace(summary.get("avgGradeAdjustedSpeed")) if sport.on_foot else None
        ),
        "max_speed_kmh": None if sport.swimming else kmh(summary.get("maxSpeed")),
        "elevation_gain_m": rounded(summary.get("elevationGain")),
        "elevation_loss_m": rounded(summary.get("elevationLoss")),
        "avg_heart_rate_bpm": rounded(summary.get("averageHR")),
        "max_heart_rate_bpm": rounded(summary.get("maxHR")),
        "avg_cadence_steps_per_min": rounded(summary.get("averageRunCadence")),
        "avg_cadence_strokes_per_min": rounded(summary.get("averageSwimCadence")),
        "avg_cadence_rpm": rounded(summary.get("averageBikeCadence")),
        "pool_length": (
            f"{summary['poolLength']:g} {pool_unit}"
            if summary.get("poolLength") and pool_unit
            else None
        ),
        "pool_lengths_swum": summary.get("numberOfActiveLengths"),
        "strokes": summary.get("totalNumberOfStrokes"),
        "avg_swolf": rounded(summary.get("averageSWOLF")),
        "avg_power_w": rounded(summary.get("averagePower")),
        "normalized_power_w": rounded(summary.get("normalizedPower")),
        "avg_ground_contact_ms": rounded(summary.get("groundContactTime")),
        "avg_stride_length_cm": rounded(summary.get("strideLength")),
        "avg_vertical_oscillation_cm": rounded(summary.get("verticalOscillation"), 1),
        "avg_respiration_breaths_per_min": rounded(summary.get("avgRespirationRate")),
        "avg_temperature_c": rounded(summary.get("averageTemperature")),
        "calories_kcal": rounded(summary.get("calories")),
        "training_load": rounded(summary.get("activityTrainingLoad")),
        "aerobic_training_effect_0_to_5": rounded(summary.get("trainingEffect"), 1),
        "anaerobic_training_effect_0_to_5": rounded(summary.get("anaerobicTrainingEffect"), 1),
        "main_benefit": summary.get("trainingEffectLabel"),
        "body_battery_change": summary.get("differenceBodyBattery"),
        "perceived_effort_1_to_10": None if effort is None else rounded(effort / 10),
        "feeling_0_to_100": summary.get("directWorkoutFeel"),
        "workout_compliance_percent": summary.get("directWorkoutComplianceScore"),
        "child_activity_ids": children if activity.get("isMultiSportParent") else None,
        **{
            f"{movement}_duration_s": rounded(
                (_split_summary(activity, f"RWD_{split}") or {}).get("duration")
            )
            for movement, split in (("running", "RUN"), ("walking", "WALK"), ("standing", "STAND"))
        },
        "workouts": _workouts(workouts, recording) or None,
    }
    if recording:
        details |= _zone_totals(recording)
        ski_runs = _ski_runs(recording)
        if ski_runs:
            # Garmin's own laps mix runs with lifts.
            details["laps_are"] = SKI_RUNS_NOTE
            details["laps"] = ski_runs
        else:
            details["laps"] = _laps(recording, sport)
        details["time_series"] = time_series(recording, sport)
    return _with_lifts_apart(compact(details), activity)


# Workouts


def _workouts(workouts: list[Message], recording: Recording | None) -> list[dict[str, Any]]:
    shaped = [
        compact(
            {
                "name": workout.get("workoutName"),
                "steps": [_workout_step(step) for step in workout.get("steps") or []],
            }
        )
        for workout in workouts
    ]
    # Only the recording has the description. It can hold targets that the steps lack.
    recorded = recording.workouts if recording else []
    if len(recorded) == 1 and len(shaped) <= 1:
        description = recorded[0].get("wkt_description")
        name = recorded[0].get("wkt_name")
        if description:
            shaped = [
                (shaped[0] if shaped else compact({"name": name})) | {"description": description}
            ]
    return shaped


def _workout_step(step: Message) -> dict[str, Any]:
    index = step.get("stepIndex")
    shaped = {"step": None if index is None else index + 1}
    kind, amount = step.get("durationType"), step.get("durationValue")
    if kind == "REPEAT_UNTIL_STEPS_CMPLT" and amount is not None:
        return compact(
            shaped
            | {
                "repeat_from_step": round(amount) + 1,
                "times_in_total": rounded(step.get("targetValue")),
            }
        )
    shaped |= {"intensity": step.get("intensity"), "notes": step.get("notes")}
    match kind:
        case "DISTANCE":
            shaped["distance_m"] = rounded(amount)
        case "TIME":
            shaped["duration_s"] = rounded(amount)
        case _:
            shaped |= {"ends_with": kind, "ends_with_value": amount}
    target = step.get("targetType")
    low, high = step.get("targetValueLow"), step.get("targetValueHigh")
    if target == "SPEED" and low and high:
        shaped["target_pace_min_per_km"] = f"{pace(high)}-{pace(low)}"
    elif target == "HEART_RATE" and low and high:
        shaped["target_heart_rate_bpm"] = f"{low:g}-{high:g}"
    elif target and target != "OPEN":
        shaped |= {
            "target_type": target,
            "target_value": step.get("targetValue"),
            "target_low": low,
            "target_high": high,
        }
    return compact(shaped)


# Zones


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


def _zone_totals(recording: Recording) -> dict[str, Any]:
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


# Laps


def _speed(values: Message, prefix: str = "") -> float | None:
    return values.get(f"enhanced_{prefix}speed", values.get(f"{prefix}speed"))


def _cadence(values: Message, prefix: str, sport: Sport) -> int | None:
    for name in ("running_cadence", "cadence"):
        whole = values.get(f"{prefix}{name}")
        if whole is not None:
            total = whole + (values.get(f"{prefix}fractional_cadence") or 0)
            return round(total * 2 if sport.on_foot else total)
    return None


def _tenth(value: float | None) -> int | None:
    return None if value is None else round(value / 10)


def _offset(message: Message, start: datetime | None) -> int | None:
    if start is None or "start_time" not in message:
        return None
    return round((message["start_time"] - start).total_seconds())


def _laps(recording: Recording, sport: Sport) -> list[dict[str, Any]]:
    start = next((lap["start_time"] for lap in recording.laps if "start_time" in lap), None)
    return [
        _lap(recording, position, lap, start, sport) for position, lap in enumerate(recording.laps)
    ]


def _lap(
    recording: Recording, position: int, lap: Message, start: datetime | None, sport: Sport
) -> dict[str, Any]:
    ended_by = lap.get("lap_trigger")
    step = lap.get("wkt_step_index")
    shaped = {
        "lap": position + 1,
        "start_offset_s": _offset(lap, start),
        "workout_step": None if step is None else step + 1,
        "intensity": lap.get("intensity"),
        # A number is a trigger that the public FIT profile does not name.
        "ended_by": ended_by if isinstance(ended_by, str) else None,
        "timer_duration_s": rounded(lap.get("total_timer_time")),
        "avg_heart_rate_bpm": lap.get("avg_heart_rate"),
        "max_heart_rate_bpm": lap.get("max_heart_rate"),
    }
    if sport.swimming and lap.get("num_active_lengths") == 0:
        return compact(shaped | {"intensity": "rest"})
    index = lap.get("message_index", position)
    shaped |= {
        "distance_m": rounded(lap.get("total_distance")),
        **sport.speed("avg_", _speed(lap, "avg_")),
        "seconds_in_heart_rate_zones_1_to_5": _five_zones(
            _zone_times(recording, "lap", index).get("time_in_hr_zone"), round
        ),
        f"avg_{sport.cadence_name}": _cadence(lap, "avg_", sport),
        "avg_power_w": lap.get("avg_power"),
        "avg_ground_contact_ms": rounded(lap.get("avg_stance_time")),
        "avg_stride_length_cm": _tenth(lap.get("avg_step_length")),
        "avg_respiration_breaths_per_min": rounded(lap.get("enhanced_avg_respiration_rate")),
        "ascent_m": lap.get("total_ascent"),
        "descent_m": lap.get("total_descent"),
    }
    if sport.swimming:
        shaped |= _swum(recording, lap)
    return compact(shaped)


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


# Garmin's distance per run is about 20 m short of the track recorded during that run, for a reason
# it doesn't give. Its total for all runs does match the track, so that is the one to trust.
SKI_RUNS_NOTE = (
    "Ski runs, without the lifts. Garmin measures single runs slightly short, so they "
    "can add up to a little less than skied_distance_m, which is the more accurate total."
)


def _ski_runs(recording: Recording) -> list[dict[str, Any]]:
    if not any(split.get("split_type") == "ski_lift_split" for split in recording.splits):
        return []
    start = recording.splits[0].get("start_time")
    runs = [split for split in recording.splits if split.get("split_type") == "ski_run_split"]
    return [
        compact(
            {
                "lap": number,
                "start_offset_s": _offset(run, start),
                "distance_m": rounded(run.get("total_distance")),
                "descent_m": run.get("total_descent"),
                "timer_duration_s": rounded(run.get("total_timer_time")),
                "moving_duration_s": rounded(run.get("total_moving_time")),
                "max_speed_kmh": kmh(run.get("max_speed")),
                "avg_heart_rate_bpm": _average(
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


# Time series


def _average(samples: list[Message], read: Callable, digits: int = 0) -> float | int | None:
    values = [value for value in map(read, samples) if value is not None]
    return rounded(fmean(values), digits) if values else None


def time_series(
    recording: Recording,
    sport: Sport,
    from_s: float = 0,
    to_s: float | None = None,
) -> dict[str, Any] | None:
    """Average the samples into at most SERIES_POINTS equal stretches of time.

    `from_s` and `to_s` select part of the activity, counted from its first sample.
    """
    timed = [sample for sample in recording.samples if "timestamp" in sample]
    if not timed:
        return None
    start = timed[0]["timestamp"]
    chosen = [
        (offset, sample)
        for sample in timed
        if (offset := (sample["timestamp"] - start).total_seconds()) >= from_s
        and (to_s is None or offset < to_s)
    ]
    if not chosen:
        return None
    width = max(1.0, (max(offset for offset, _ in chosen) + 1 - from_s) / SERIES_POINTS)
    buckets: dict[int, list[Message]] = {}
    for offset, sample in chosen:
        buckets.setdefault(int((offset - from_s) / width), []).append(sample)
    stretches = [buckets[index] for index in sorted(buckets)]

    columns: dict[str, list] = {}
    readers: dict[str, tuple[Callable, int]] = {
        "speed_kmh": (lambda sample: kmh(_speed(sample)), 1),
        "heart_rate_bpm": (lambda sample: sample.get("heart_rate"), 0),
        sport.cadence_name: (lambda sample: _cadence(sample, "", sport), 0),
        "power_w": (lambda sample: sample.get("power"), 0),
        "altitude_m": (
            lambda sample: sample.get("enhanced_altitude", sample.get("altitude")),
            0,
        ),
    }
    for name, (read, digits) in readers.items():
        columns[name] = [_average(stretch, read, digits) for stretch in stretches]
    # Distance is a running total, so the last value of a stretch says more than its average.
    lifts = any(split.get("split_type") == "ski_lift_split" for split in recording.splits)
    columns["distance_including_lifts_m" if lifts else "distance_m"] = [
        next((rounded(s["distance"]) for s in reversed(stretch) if "distance" in s), None)
        for stretch in stretches
    ]
    note = "Parallel lists. Gaps in offset_s have no data, such as pauses."
    if width > COARSE_SECONDS_PER_POINT:
        note += " For more detail, ask for part of the activity with from_minute and to_minute."
    return {
        "seconds_per_point": round(width, 1),
        "note": note,
        "offset_s": [round(from_s + index * width) for index in sorted(buckets)],
        **{
            name: column
            for name, column in columns.items()
            if any(value is not None for value in column)
        },
    }


def activity_part(
    activity: Message, recording: Recording, from_minute: float, to_minute: float | None
) -> dict[str, Any] | None:
    """Only the time series, for part of the activity. None if nothing was recorded then."""
    type_key = (activity.get("activityTypeDTO") or {}).get("typeKey")
    series = time_series(
        recording,
        Sport(type_key),
        from_minute * 60,
        None if to_minute is None else to_minute * 60,
    )
    if series is None:
        return None
    return compact(
        {
            "activity_id": activity["activityId"],
            "name": activity.get("activityName"),
            "type": type_key,
            "time_series": series,
        }
    )
