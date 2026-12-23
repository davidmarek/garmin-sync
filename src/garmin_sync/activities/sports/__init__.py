"""The sports that need something of their own.

To add one, write a class with the methods of `Sport` and list it in `SPORTS`. Activities that
none of them match are shown as `AnySport`.
"""

from __future__ import annotations

from garmin_sync.activities.sport import Sport
from garmin_sync.activities.sports.any_sport import AnySport
from garmin_sync.activities.sports.lift_skiing import LiftSkiing
from garmin_sync.activities.sports.on_foot import OnFoot
from garmin_sync.activities.sports.swimming import Swimming
from garmin_sync.fit import Message

# The first match wins.
SPORTS: tuple[Sport, ...] = (LiftSkiing(), OnFoot(), Swimming(), AnySport())


def sport_of(type_key: str | None, activity: Message) -> Sport:
    return next(sport for sport in SPORTS if sport.matches(type_key or "", activity))
