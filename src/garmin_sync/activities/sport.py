"""What a sport can change about how its activities are shown."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from garmin_sync.fit import Message, Recording


@dataclass(frozen=True)
class Cadence:
    """What the watch counts per minute, and how much one count stands for."""

    name: str
    factor: int = 1


class Sport(Protocol):
    """One sport's part in shaping an activity.

    The general code fills in what every activity has, using the sport's speed and cadence.
    Then the sport gets the result, to add, replace or remove what is different about it.
    """

    cadence: Cadence
    # The name of the running total of distance in the time series.
    distance_name: str

    def matches(self, type_key: str, activity: Message) -> bool:
        """Whether this is the sport of an activity, from the list or in detail."""
        ...

    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        """Speed in the units people use for this sport."""
        ...

    def list_row(self, row: dict[str, Any], activity: Message) -> dict[str, Any]: ...

    def details(self, details: dict[str, Any], activity: Message) -> dict[str, Any]: ...

    def laps(self, recording: Recording) -> dict[str, Any]:
        """The `laps`, and anything needed to understand them."""
        ...
