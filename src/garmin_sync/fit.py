"""Reads what the server needs from the activity file Garmin provides."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from typing import Any

import fitdecode

Message = dict[str, Any]


class UnreadableFile(Exception):
    """The download holds no FIT file that can be read."""


@dataclass
class Recording:
    """Raw FIT messages of one activity, as field name to value."""

    samples: list[Message] = field(default_factory=list)
    laps: list[Message] = field(default_factory=list)
    lengths: list[Message] = field(default_factory=list)
    splits: list[Message] = field(default_factory=list)
    times_in_zones: list[Message] = field(default_factory=list)
    workouts: list[Message] = field(default_factory=list)
    events: list[Message] = field(default_factory=list)
    ignored_files: int = 0


# FIT message name to the Recording field that collects it.
COLLECTED = {
    "record": "samples",
    "lap": "laps",
    "length": "lengths",
    "split": "splits",
    "time_in_zone": "times_in_zones",
    "workout": "workouts",
    "event": "events",
}


def read_recording(archive: bytes) -> Recording:
    """Read the FIT file inside Garmin's ZIP download.

    Only one file has been seen so far. Any others are counted rather than merged,
    because they could hold the same laps again.
    """
    recording = Recording()
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as files:
            names = [name for name in files.namelist() if name.lower().endswith(".fit")]
            if not names:
                raise UnreadableFile("The activity was not recorded as a FIT file.")
            content = files.read(names[0])
            recording.ignored_files = len(names) - 1
        with fitdecode.FitReader(io.BytesIO(content)) as messages:
            for message in messages:
                if message.frame_type == fitdecode.FIT_FRAME_DATA and message.name in COLLECTED:
                    getattr(recording, COLLECTED[message.name]).append(_values(message))
    except (zipfile.BadZipFile, fitdecode.FitError) as error:
        raise UnreadableFile("The activity file is damaged.") from error
    return recording


def _values(message: fitdecode.FitDataMessage) -> Message:
    return {item.name: item.value for item in message.fields if item.value is not None}
