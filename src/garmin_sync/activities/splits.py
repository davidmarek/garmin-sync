"""Garmin's totals per kind of split, such as ski runs or walking breaks."""

from __future__ import annotations

from garmin_sync.fit import Message


def split_summary(activity: Message, split_type: str) -> Message | None:
    return next(
        (
            split
            for split in activity.get("splitSummaries") or []
            if split.get("splitType") == split_type
        ),
        None,
    )
