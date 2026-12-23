"""What a sport can change about how its activities are shown."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from garmin_sync.fit import Message, Recording


@dataclass(frozen=True)
class Cadence:
    """What the watch counts per minute, and how much one count stands for."""

    name: str
    factor: int = 1


class Sport(ABC):
    """The interface of one sport's part in shaping an activity.

    The general code fills in what every activity has, using the sport's speed and cadence.
    Then the sport gets the result, to add, replace or remove what is different about it.

    This only defines the interface. Keep it free of behaviour, and implement it directly rather
    than extending another sport: what sports share belongs in functions they call.
    """

    @property
    @abstractmethod
    def cadence(self) -> Cadence: ...

    @property
    @abstractmethod
    def distance_name(self) -> str:
        """The name of the running total of distance in the time series."""

    @abstractmethod
    def matches(self, type_key: str, activity: Message) -> bool:
        """Whether this is the sport of an activity, from the list or in detail."""

    @abstractmethod
    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        """Speed in the units people use for this sport."""

    @abstractmethod
    def list_row(self, row: dict[str, Any], activity: Message) -> dict[str, Any]:
        """The general row of the activity list, adjusted for this sport."""

    @abstractmethod
    def details(self, details: dict[str, Any], activity: Message) -> dict[str, Any]:
        """The general details, adjusted for this sport."""

    @abstractmethod
    def laps(self, recording: Recording) -> dict[str, Any]:
        """The `laps`, and anything needed to understand them."""
