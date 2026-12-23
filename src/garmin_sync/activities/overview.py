"""The totals every activity has, put together with its parts."""

from __future__ import annotations

from typing import Any

from garmin_sync.activities.best_efforts import best_efforts
from garmin_sync.activities.series import time_series
from garmin_sync.activities.sports import sport_of
from garmin_sync.activities.workouts import shape_workouts
from garmin_sync.activities.zones import zone_totals
from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, kmh, minutes, rounded, to_second


def _moving_speed(activity: Message) -> float | None:
    distance, seconds = activity.get("distance"), activity.get("movingDuration")
    return distance / seconds if distance and seconds else None


def activity_summary(activity: Message) -> dict[str, Any]:
    """One row of the activity list."""
    type_key = (activity.get("activityType") or {}).get("typeKey")
    sport = sport_of(type_key, activity)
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
    return compact(sport.list_row(shaped, activity))


def activity_details(
    activity: Message, workouts: list[Message], recording: Recording | None
) -> dict[str, Any]:
    summary = activity.get("summaryDTO") or {}
    type_key = (activity.get("activityTypeDTO") or {}).get("typeKey")
    sport = sport_of(type_key, activity)
    effort = summary.get("directWorkoutRpe")
    children = (activity.get("metadataDTO") or {}).get("childIds")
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
        "max_speed_kmh": kmh(summary.get("maxSpeed")),
        "elevation_gain_m": rounded(summary.get("elevationGain")),
        "elevation_loss_m": rounded(summary.get("elevationLoss")),
        "avg_heart_rate_bpm": rounded(summary.get("averageHR")),
        "max_heart_rate_bpm": rounded(summary.get("maxHR")),
        "avg_cadence_steps_per_min": rounded(summary.get("averageRunCadence")),
        "avg_cadence_strokes_per_min": rounded(summary.get("averageSwimCadence")),
        "avg_cadence_rpm": rounded(summary.get("averageBikeCadence")),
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
        "workouts": shape_workouts(workouts, recording) or None,
    }
    if recording:
        details |= zone_totals(recording) | sport.laps(recording)
        details["time_series"] = time_series(recording, sport)
    return compact(sport.details(compact(details), activity))


def activity_part(
    activity: Message, recording: Recording, from_minute: float, to_minute: float | None
) -> dict[str, Any] | None:
    """Only the time series, for part of the activity. None if nothing was recorded then."""
    type_key = (activity.get("activityTypeDTO") or {}).get("typeKey")
    series = time_series(
        recording,
        sport_of(type_key, activity),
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
