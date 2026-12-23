"""The plans an activity followed."""

from __future__ import annotations

from typing import Any

from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, pace, rounded


def shape_workouts(workouts: list[Message], recording: Recording | None) -> list[dict[str, Any]]:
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
