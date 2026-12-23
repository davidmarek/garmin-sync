"""Compact sleep and training context, with units in the field names."""

from __future__ import annotations

from typing import Any

from garmin_sync.units import compact, local_time, minutes, rounded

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


# Sleep


def sleep_summary(sleep: dict[str, Any]) -> dict[str, Any]:
    """One row of the sleep list."""
    scores = sleep.get("sleepScores") or {}
    need = sleep.get("sleepNeed") or {}
    return compact(
        {
            "date": sleep["calendarDate"],
            "score_0_to_100": (scores.get("overall") or {}).get("value"),
            "rating": (scores.get("overall") or {}).get("qualifierKey"),
            "fell_asleep_local": local_time(sleep.get("sleepStartTimestampLocal")),
            "woke_up_local": local_time(sleep.get("sleepEndTimestampLocal")),
            "asleep_min": minutes(sleep.get("sleepTimeSeconds")),
            "needed_min": need.get("actual"),
            "deep_min": minutes(sleep.get("deepSleepSeconds")),
            "light_min": minutes(sleep.get("lightSleepSeconds")),
            "rem_min": minutes(sleep.get("remSleepSeconds")),
            "awake_min": minutes(sleep.get("awakeSleepSeconds")),
            "times_awake": sleep.get("awakeCount"),
            "nap_min": minutes(sleep.get("napTimeSeconds")),
            "avg_heart_rate_bpm": rounded(sleep.get("avgHeartRate")),
            "avg_stress_0_to_100": rounded(sleep.get("avgSleepStress")),
        }
    )


def _sleep_ratings(scores: dict[str, Any]) -> dict[str, Any]:
    """What Garmin rated besides the overall score, with the optimal range where it has one."""
    ratings = {}
    for source, name, unit, divisor in SLEEP_RATINGS:
        score = scores.get(source)
        if not score:
            continue
        ratings[name] = compact(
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
    return compact(
        {
            **sleep_summary(sleep),
            "ratings": _sleep_ratings(sleep.get("sleepScores") or {}) or None,
            "garmin_feedback": sleep.get("sleepScoreFeedback"),
            "garmin_insight": sleep.get("sleepScoreInsight"),
            "usual_need_min": need.get("baseline"),
            "avg_blood_oxygen_percent": rounded(sleep.get("averageSpO2Value")),
            "lowest_blood_oxygen_percent": rounded(sleep.get("lowestSpO2Value")),
            "avg_respiration_breaths_per_min": rounded(sleep.get("averageRespirationValue")),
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
    return compact(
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
        days[summary["calendarDate"]] = compact(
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
            compact(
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
    return compact(
        {
            "sport": (zones.get("sport") or "default").lower(),
            "zone_1_to_5_start_bpm": [zones.get(f"zone{zone}Floor") for zone in range(1, 6)],
            "max_heart_rate_bpm": zones.get("maxHeartRateUsed"),
            "lactate_threshold_bpm": zones.get("lactateThresholdHeartRateUsed"),
        }
    )
