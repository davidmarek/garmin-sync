"""Turns Garmin's answers into compact data with units in the field names."""

from __future__ import annotations

from datetime import UTC, datetime
from statistics import fmean
from typing import Any

from garmin_sync.fit import Recording

SERIES_POINTS = 150

# Garmin's name for a rating, ours, the unit of its numbers, and what to divide them by.
SLEEP_RATINGS = [
    ("totalDuration", "duration", "min", 60),
    ("deepPercentage", "deep_share", "percent", 1),
    ("lightPercentage", "light_share", "percent", 1),
    ("remPercentage", "rem_share", "percent", 1),
    ("awakeCount", "times_awake", "count", 1),
    ("stress", "stress", "0_to_100", 1),
    ("restlessness", "restlessness", "level", 1),
]

# FIT and Garmin count one foot for these, so cadence doubles to steps per minute.
FOOT_SPORTS = {"running", "walking", "hiking"}


def _compact(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def _round(value: float | None, digits: int = 0) -> float | int | None:
    if value is None:
        return None
    return round(value, digits) if digits else round(value)


def _kmh(meters_per_second: float | None) -> float | None:
    return None if meters_per_second is None else round(meters_per_second * 3.6, 2)


def _pace(meters_per_second: float | None) -> str | None:
    """Minutes and seconds per kilometre, such as 5:45."""
    if not meters_per_second:
        return None
    minutes, seconds = divmod(round(1000 / meters_per_second), 60)
    return f"{minutes}:{seconds:02}"


def _is_foot_sport(type_key: str | None) -> bool:
    return any(sport in (type_key or "") for sport in FOOT_SPORTS)


def _minutes(seconds: float | None) -> int | None:
    return None if seconds is None else round(seconds / 60)


def _local_time(epoch_ms: int | None) -> str | None:
    """Garmin's "local" timestamps are wall-clock time written as if it were UTC."""
    if epoch_ms is None:
        return None
    return datetime.fromtimestamp(epoch_ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M")


def _second(timestamp: str | None) -> str | None:
    """Trim fractions from Garmin's timestamps and use the ISO separator."""
    return timestamp[:19].replace(" ", "T") if timestamp else None


# Activities


def activity_summary(activity: dict[str, Any]) -> dict[str, Any]:
    """One row of the activity list."""
    type_key = (activity.get("activityType") or {}).get("typeKey")
    speed = activity.get("averageSpeed")
    zones = [activity.get(f"hrTimeInZone_{zone}") for zone in range(1, 6)]
    return _compact(
        {
            "activity_id": activity["activityId"],
            "name": activity.get("activityName"),
            "type": type_key,
            "start_local": _second(activity.get("startTimeLocal")),
            "location": activity.get("locationName"),
            "distance_m": _round(activity.get("distance")),
            "duration_s": _round(activity.get("duration")),
            "avg_pace_min_per_km": _pace(speed) if _is_foot_sport(type_key) else None,
            "avg_speed_kmh": _kmh(speed),
            "elevation_gain_m": _round(activity.get("elevationGain")),
            "avg_heart_rate_bpm": _round(activity.get("averageHR")),
            "max_heart_rate_bpm": _round(activity.get("maxHR")),
            "minutes_in_heart_rate_zones_1_to_5": (
                [_minutes(zone) for zone in zones] if any(zones) else None
            ),
            "training_load": _round(activity.get("activityTrainingLoad")),
            "aerobic_training_effect_0_to_5": _round(activity.get("aerobicTrainingEffect"), 1),
            "anaerobic_training_effect_0_to_5": _round(activity.get("anaerobicTrainingEffect"), 1),
            "main_benefit": activity.get("trainingEffectLabel"),
            "calories_kcal": _round(activity.get("calories")),
        }
    )


def activity_details(
    activity: dict[str, Any], workouts: list[dict[str, Any]], recording: Recording | None
) -> dict[str, Any]:
    summary = activity.get("summaryDTO") or {}
    type_key = (activity.get("activityTypeDTO") or {}).get("typeKey")
    foot = _is_foot_sport(type_key)
    speed = summary.get("averageSpeed")
    effort = summary.get("directWorkoutRpe")
    children = (activity.get("metadataDTO") or {}).get("childIds")
    details = {
        "activity_id": activity["activityId"],
        "name": activity.get("activityName"),
        "type": type_key,
        "description": activity.get("description"),
        "start_local": _second(summary.get("startTimeLocal")),
        "time_zone": (activity.get("timeZoneUnitDTO") or {}).get("timeZone"),
        "location": activity.get("locationName"),
        "start_latitude": _round(summary.get("startLatitude"), 5),
        "start_longitude": _round(summary.get("startLongitude"), 5),
        "distance_m": _round(summary.get("distance")),
        "duration_s": _round(summary.get("duration")),
        "moving_duration_s": _round(summary.get("movingDuration")),
        "elapsed_duration_s": _round(summary.get("elapsedDuration")),
        "avg_pace_min_per_km": _pace(speed) if foot else None,
        "grade_adjusted_pace_min_per_km": (
            _pace(summary.get("avgGradeAdjustedSpeed")) if foot else None
        ),
        "avg_speed_kmh": _kmh(speed),
        "max_speed_kmh": _kmh(summary.get("maxSpeed")),
        "elevation_gain_m": _round(summary.get("elevationGain")),
        "elevation_loss_m": _round(summary.get("elevationLoss")),
        "avg_heart_rate_bpm": _round(summary.get("averageHR")),
        "max_heart_rate_bpm": _round(summary.get("maxHR")),
        "avg_cadence_steps_per_min": _round(summary.get("averageRunCadence")),
        "avg_cadence_strokes_per_min": _round(summary.get("averageSwimCadence")),
        "avg_cadence_rpm": _round(summary.get("averageBikeCadence")),
        "avg_power_w": _round(summary.get("averagePower")),
        "normalized_power_w": _round(summary.get("normalizedPower")),
        "avg_ground_contact_ms": _round(summary.get("groundContactTime")),
        "avg_stride_length_cm": _round(summary.get("strideLength")),
        "avg_vertical_oscillation_cm": _round(summary.get("verticalOscillation"), 1),
        "avg_respiration_breaths_per_min": _round(summary.get("avgRespirationRate")),
        "avg_temperature_c": _round(summary.get("averageTemperature")),
        "calories_kcal": _round(summary.get("calories")),
        "training_load": _round(summary.get("activityTrainingLoad")),
        "aerobic_training_effect_0_to_5": _round(summary.get("trainingEffect"), 1),
        "anaerobic_training_effect_0_to_5": _round(summary.get("anaerobicTrainingEffect"), 1),
        "main_benefit": summary.get("trainingEffectLabel"),
        "body_battery_change": summary.get("differenceBodyBattery"),
        "perceived_effort_1_to_10": None if effort is None else _round(effort / 10),
        "feeling_0_to_100": summary.get("directWorkoutFeel"),
        "workout_compliance_percent": summary.get("directWorkoutComplianceScore"),
        "child_activity_ids": children if activity.get("isMultiSportParent") else None,
        "workouts": [_workout(workout) for workout in workouts] or None,
    }
    if recording:
        details["laps"] = _laps(recording, foot)
        details["time_series"] = _time_series(recording.samples, foot)
    return _compact(details)


def _workout(workout: dict[str, Any]) -> dict[str, Any]:
    return _compact(
        {
            "name": workout.get("workoutName"),
            "steps": [_workout_step(step) for step in workout.get("steps") or []],
        }
    )


def _workout_step(step: dict[str, Any]) -> dict[str, Any]:
    target = step.get("targetType")
    low, high = step.get("targetValueLow"), step.get("targetValueHigh")
    shaped = {
        "intensity": step.get("intensity"),
        "duration_type": step.get("durationType"),
        "duration": step.get("durationValue"),
        "notes": step.get("notes"),
    }
    match step.get("durationType"):
        case "DISTANCE":
            shaped["duration_unit"] = "m"
        case "TIME":
            shaped["duration_unit"] = "s"
    if target == "SPEED" and low and high:
        shaped["target_pace_min_per_km"] = f"{_pace(high)}-{_pace(low)}"
    elif target and target != "OPEN":
        shaped |= {
            "target_type": target,
            "target_value": step.get("targetValue"),
            "target_low": low,
            "target_high": high,
        }
    return _compact(shaped)


def _cadence(values: dict[str, Any], prefix: str, foot: bool) -> int | None:
    for name in ("running_cadence", "cadence"):
        whole = values.get(f"{prefix}{name}")
        if whole is not None:
            total = whole + (values.get(f"{prefix}fractional_cadence") or 0)
            return round(total * 2 if foot else total)
    return None


def _laps(recording: Recording, foot: bool) -> list[dict[str, Any]]:
    first_start = next((lap["start_time"] for lap in recording.laps if "start_time" in lap), None)
    return [
        _compact(
            {
                "lap": number,
                "start_offset_s": (
                    round((lap["start_time"] - first_start).total_seconds())
                    if "start_time" in lap
                    else None
                ),
                "intensity": lap.get("intensity"),
                "ended_by": lap.get("lap_trigger"),
                "distance_m": _round(lap.get("total_distance")),
                "duration_s": _round(lap.get("total_timer_time")),
                "avg_pace_min_per_km": _pace(_speed(lap, "avg_")) if foot else None,
                "avg_speed_kmh": _kmh(_speed(lap, "avg_")),
                "avg_heart_rate_bpm": lap.get("avg_heart_rate"),
                "max_heart_rate_bpm": lap.get("max_heart_rate"),
                "avg_cadence_steps_per_min" if foot else "avg_cadence_per_min": _cadence(
                    lap, "avg_", foot
                ),
                "avg_power_w": lap.get("avg_power"),
                "ascent_m": lap.get("total_ascent"),
                "descent_m": lap.get("total_descent"),
            }
        )
        for number, lap in enumerate(recording.laps, start=1)
    ]


def _speed(values: dict[str, Any], prefix: str = "") -> float | None:
    return values.get(f"enhanced_{prefix}speed", values.get(f"{prefix}speed"))


def _time_series(samples: list[dict[str, Any]], foot: bool) -> dict[str, Any] | None:
    """Average the samples into at most SERIES_POINTS equal stretches of time."""
    samples = [sample for sample in samples if "timestamp" in sample]
    if not samples:
        return None
    start = samples[0]["timestamp"]
    offsets = [(sample["timestamp"] - start).total_seconds() for sample in samples]
    width = max(1.0, (max(offsets) + 1) / SERIES_POINTS)
    buckets: dict[int, list[dict[str, Any]]] = {}
    for offset, sample in zip(offsets, samples, strict=True):
        buckets.setdefault(int(offset / width), []).append(sample)

    def average(bucket: list[dict[str, Any]], read, digits: int = 0):
        values = [value for value in map(read, bucket) if value is not None]
        return _round(fmean(values), digits) if values else None

    columns = {
        "offset_s": [round(index * width) for index in sorted(buckets)],
    }
    readers = {
        "speed_kmh": (lambda sample: _kmh(_speed(sample)), 1),
        "heart_rate_bpm": (lambda sample: sample.get("heart_rate"), 0),
        "cadence_steps_per_min" if foot else "cadence_per_min": (
            lambda sample: _cadence(sample, "", foot),
            0,
        ),
        "power_w": (lambda sample: sample.get("power"), 0),
        "altitude_m": (
            lambda sample: sample.get("enhanced_altitude", sample.get("altitude")),
            0,
        ),
    }
    for name, (read, digits) in readers.items():
        column = [average(buckets[index], read, digits) for index in sorted(buckets)]
        if any(value is not None for value in column):
            columns[name] = column
    # Distance is a running total, so the last value of a stretch says more than its average.
    distance = [
        next((_round(s["distance"]) for s in reversed(buckets[index]) if "distance" in s), None)
        for index in sorted(buckets)
    ]
    if any(value is not None for value in distance):
        columns["distance_m"] = distance
    return {
        "seconds_per_point": round(width, 1),
        "note": "Parallel lists. Gaps in offset_s have no data, such as pauses.",
        **columns,
    }


# Sleep


def sleep_summary(sleep: dict[str, Any]) -> dict[str, Any]:
    """One row of the sleep list."""
    scores = sleep.get("sleepScores") or {}
    need = sleep.get("sleepNeed") or {}
    return _compact(
        {
            "date": sleep["calendarDate"],
            "score_0_to_100": (scores.get("overall") or {}).get("value"),
            "rating": (scores.get("overall") or {}).get("qualifierKey"),
            "fell_asleep_local": _local_time(sleep.get("sleepStartTimestampLocal")),
            "woke_up_local": _local_time(sleep.get("sleepEndTimestampLocal")),
            "asleep_min": _minutes(sleep.get("sleepTimeSeconds")),
            "needed_min": need.get("actual"),
            "deep_min": _minutes(sleep.get("deepSleepSeconds")),
            "light_min": _minutes(sleep.get("lightSleepSeconds")),
            "rem_min": _minutes(sleep.get("remSleepSeconds")),
            "awake_min": _minutes(sleep.get("awakeSleepSeconds")),
            "times_awake": sleep.get("awakeCount"),
            "nap_min": _minutes(sleep.get("napTimeSeconds")),
            "avg_heart_rate_bpm": _round(sleep.get("avgHeartRate")),
            "avg_stress_0_to_100": _round(sleep.get("avgSleepStress")),
        }
    )


def _sleep_ratings(scores: dict[str, Any]) -> dict[str, Any]:
    """What Garmin rated besides the overall score, with the optimal range where it has one."""
    ratings = {}
    for source, name, unit, divisor in SLEEP_RATINGS:
        score = scores.get(source)
        if not score:
            continue
        ratings[name] = _compact(
            {
                "rating": score.get("qualifierKey"),
                f"value_{unit}": score.get("value"),
                f"optimal_from_{unit}": _scaled(score.get("optimalStart"), divisor),
                f"optimal_to_{unit}": _scaled(score.get("optimalEnd"), divisor),
            }
        )
    return ratings


def _scaled(value: float | None, divisor: int) -> int | None:
    return None if value is None else round(value / divisor)


def sleep_details(sleep: dict[str, Any], hrv: dict[str, Any]) -> dict[str, Any]:
    need = sleep.get("sleepNeed") or {}
    readings = hrv.get("hrvReadings") or []
    return _compact(
        {
            **sleep_summary(sleep),
            "ratings": _sleep_ratings(sleep.get("sleepScores") or {}) or None,
            "garmin_feedback": sleep.get("sleepScoreFeedback"),
            "garmin_insight": sleep.get("sleepScoreInsight"),
            "usual_need_min": need.get("baseline"),
            "avg_blood_oxygen_percent": _round(sleep.get("averageSpO2Value")),
            "lowest_blood_oxygen_percent": _round(sleep.get("lowestSpO2Value")),
            "avg_respiration_breaths_per_min": _round(sleep.get("averageRespirationValue")),
            "breathing_disruption": sleep.get("breathingDisruptionSeverity"),
            "hrv": _hrv(hrv.get("hrvSummary") or {}) or None,
            "hrv_readings_ms": [
                [(reading.get("readingTimeLocal") or "")[11:16], reading.get("hrvValue")]
                for reading in readings
            ]
            or None,
        }
    )


def _hrv(summary: dict[str, Any]) -> dict[str, Any]:
    baseline = summary.get("baseline") or {}
    return _compact(
        {
            "overnight_avg_ms": summary.get("lastNightAvg"),
            "highest_5_min_avg_ms": summary.get("lastNight5MinHigh"),
            "seven_day_avg_ms": summary.get("weeklyAvg"),
            "balanced_from_ms": baseline.get("balancedLow"),
            "balanced_to_ms": baseline.get("balancedUpper"),
            "status": summary.get("status"),
        }
    )


# Training context


def training_context(
    daily: list[dict[str, Any]],
    hrv: list[dict[str, Any]],
    vo2_max: list[dict[str, Any]],
    zones: list[dict[str, Any]],
) -> dict[str, Any]:
    days: dict[str, dict[str, Any]] = {}
    for summary in daily:
        battery = summary.get("bodyBattery") or {}
        days[summary["calendarDate"]] = _compact(
            {
                "resting_heart_rate_bpm": (summary.get("heartRate") or {}).get("restingValue"),
                "body_battery_highest": battery.get("maxValue"),
                "body_battery_lowest": battery.get("minValue"),
                "body_battery_charged": battery.get("chargedValue"),
                "body_battery_drained": battery.get("drainedValue"),
            }
        )
    for summary in hrv:
        days.setdefault(summary["calendarDate"], {})["hrv"] = _hrv(summary)
    return {
        "days": [{"date": day, **values} for day, values in sorted(days.items()) if values],
        "vo2_max_measurements": [
            _compact(
                {
                    "date": measurement.get("calendarDate"),
                    "sport": (measurement.get("sport") or sport).lower(),
                    "ml_per_kg_per_min": measurement.get("vo2MaxPreciseValue"),
                }
            )
            for entry in vo2_max
            for sport in ("generic", "cycling")
            if (measurement := entry.get(sport))
        ],
        "heart_rate_zones": [_zones(zone) for zone in zones],
    }


def _zones(zones: dict[str, Any]) -> dict[str, Any]:
    return _compact(
        {
            "sport": (zones.get("sport") or "default").lower(),
            "zone_1_to_5_start_bpm": [zones.get(f"zone{zone}Floor") for zone in range(1, 6)],
            "max_heart_rate_bpm": zones.get("maxHeartRateUsed"),
            "lactate_threshold_bpm": zones.get("lactateThresholdHeartRateUsed"),
        }
    )
