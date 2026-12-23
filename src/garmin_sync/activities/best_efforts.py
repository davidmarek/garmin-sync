"""The fastest times over standard distances."""

from __future__ import annotations

from typing import Any

from garmin_sync.fit import Message, Recording
from garmin_sync.units import compact, rounded

MILE_M = 1609.344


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
