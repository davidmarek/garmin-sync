"""Reads laps and samples from the activity file Garmin provides."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from typing import Any

import fitdecode


class UnreadableFile(Exception):
    """The download holds no FIT file that can be read."""


@dataclass
class Recording:
    """Raw FIT messages of one activity, as field name to value."""

    laps: list[dict[str, Any]] = field(default_factory=list)
    samples: list[dict[str, Any]] = field(default_factory=list)


def read_recording(archive: bytes) -> Recording:
    """Read the FIT file inside Garmin's ZIP download."""
    recording = Recording()
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as files:
            names = [name for name in files.namelist() if name.lower().endswith(".fit")]
            if not names:
                raise UnreadableFile("The activity was not recorded as a FIT file.")
            content = files.read(names[0])
        with fitdecode.FitReader(io.BytesIO(content)) as messages:
            for message in messages:
                if message.frame_type != fitdecode.FIT_FRAME_DATA:
                    continue
                if message.name == "lap":
                    recording.laps.append(_values(message))
                elif message.name == "record":
                    recording.samples.append(_values(message))
    except (zipfile.BadZipFile, fitdecode.FitError) as error:
        raise UnreadableFile("The activity file is damaged.") from error
    return recording


def _values(message: fitdecode.FitDataMessage) -> dict[str, Any]:
    return {item.name: item.value for item in message.fields if item.value is not None}
