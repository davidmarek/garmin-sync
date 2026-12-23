"""How an activity went over time."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from garmin_sync.activities.samples import average, cadence_of, speed_of
from garmin_sync.activities.sport import Sport
from garmin_sync.fit import Message, Recording
from garmin_sync.units import kmh, rounded

SERIES_POINTS = 150
# Above this, the time series points at the zoom, because short efforts blur together.
COARSE_SECONDS_PER_POINT = 30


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
        "speed_kmh": (lambda sample: kmh(speed_of(sample)), 1),
        "heart_rate_bpm": (lambda sample: sample.get("heart_rate"), 0),
        sport.cadence.name: (lambda sample: cadence_of(sample, "", sport.cadence), 0),
        "power_w": (lambda sample: sample.get("power"), 0),
        "altitude_m": (
            lambda sample: sample.get("enhanced_altitude", sample.get("altitude")),
            0,
        ),
    }
    for name, (read, digits) in readers.items():
        columns[name] = [average(stretch, read, digits) for stretch in stretches]
    # Distance is a running total, so the last value of a stretch says more than its average.
    columns[sport.distance_name] = [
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
