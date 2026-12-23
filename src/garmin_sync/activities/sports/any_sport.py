"""Activities that need nothing special, such as cycling."""

from __future__ import annotations

from typing import Any

from garmin_sync.activities.laps import general_laps
from garmin_sync.activities.sport import Cadence, Sport
from garmin_sync.fit import Message, Recording
from garmin_sync.units import kmh


class AnySport(Sport):
    cadence = Cadence("cadence_rpm")
    distance_name = "distance_m"

    def matches(self, type_key: str, activity: Message) -> bool:
        return True

    def speed(self, prefix: str, meters_per_second: float | None) -> dict[str, Any]:
        return {f"{prefix}speed_kmh": kmh(meters_per_second)}

    def list_row(self, row: dict[str, Any], activity: Message) -> dict[str, Any]:
        return row

    def details(self, details: dict[str, Any], activity: Message) -> dict[str, Any]:
        return details

    def laps(self, recording: Recording) -> dict[str, Any]:
        return {"laps": general_laps(recording, self)}
