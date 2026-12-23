"""Access to Garmin's Personal API: authentication, limits and readable errors."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import requests
from garmin_personal_api import (
    GarminPersonalApiClient,
    GarminPersonalApiError,
    HttpError,
    PersonalApiAuthenticator,
    resolve_api_key,
)

# Garmin answers 400 to sleep summary ranges somewhere between 33 and 60 days.
SLEEP_SUMMARY_MAX_DAYS = 28

KEY_PAGE = "https://connect.garmin.com/app/settings/personalApiToken"


class GarminError(Exception):
    """A failure whose message is meant for the person asking."""


class NotFound(GarminError):
    """Garmin has no such item."""


class Garmin:
    """Reads one person's data from Garmin Connect.

    The API key is read again on every token request, so a replaced key file
    works without a restart. Without `key_file`, Garmin's client looks in its usual places.
    """

    def __init__(self, key_file: str | None = None) -> None:
        self._key_file = key_file
        self._activity_parents: dict[str, str | None] | None = None

    def _call[T](self, request: Callable[[GarminPersonalApiClient], T]) -> T:
        try:
            try:
                return self._attempt(request, force_refresh=False)
            except HttpError as error:
                if error.status_code != 401:
                    raise
                # A cached token can be revoked early; a new one settles whether the key is bad.
                return self._attempt(request, force_refresh=True)
        except HttpError as error:
            raise _readable(error) from error
        except requests.RequestException as error:
            raise GarminError(
                "Could not get a usable answer from Garmin Connect. Try again later."
            ) from error
        except (GarminPersonalApiError, OSError) as error:
            raise GarminError(f"The server could not log in to Garmin: {error}") from error

    def _attempt[T](
        self, request: Callable[[GarminPersonalApiClient], T], *, force_refresh: bool
    ) -> T:
        key = resolve_api_key(key_file=self._key_file)
        with PersonalApiAuthenticator() as authenticator:
            token = authenticator.obtain_token(key, force_refresh=force_refresh)
        with GarminPersonalApiClient(token.access_token) as client:
            return request(client)

    def activities(
        self,
        *,
        start: int,
        limit: int,
        start_date: date | None,
        end_date: date | None,
        activity_type: str | None,
    ) -> list[dict[str, Any]]:
        parent, sub_type = self._activity_filter(activity_type)
        return (
            self._call(
                lambda client: client.search_activities(
                    start=start,
                    limit=limit,
                    start_date=start_date,
                    end_date=end_date,
                    activity_type=parent,
                    activity_sub_type=sub_type,
                )
            )
            or []
        )

    def _activity_filter(self, activity_type: str | None) -> tuple[str | None, str | None]:
        """Split a type into the parent and sub type that Garmin filters by."""
        if activity_type is None:
            return None, None
        if self._activity_parents is None:
            types = self._call(lambda client: client.get_activity_types()) or []
            self._activity_parents = {item["key"]: item.get("parent") for item in types}
        if activity_type not in self._activity_parents:
            parents = sorted(key for key, parent in self._activity_parents.items() if not parent)
            raise GarminError(
                f"Unknown activity type {activity_type!r}. Main types: {', '.join(parents)}."
            )
        parent = self._activity_parents[activity_type]
        return (parent, activity_type) if parent else (activity_type, None)

    def activity(self, activity_id: int) -> dict[str, Any]:
        return self._call(lambda client: client.get_activity(activity_id))

    def workouts(self, activity_id: int) -> list[dict[str, Any]]:
        return self._call(lambda client: client.get_activity_workouts(activity_id)) or []

    def activity_file(self, activity_id: int) -> bytes:
        return self._call(lambda client: client.download_activity(activity_id))

    def sleep(self, day: date) -> dict[str, Any] | None:
        sleep = self._call(lambda client: client.get_daily_sleep(day))
        # For a day without sleep Garmin returns an object full of nulls.
        return sleep if sleep and sleep.get("calendarDate") else None

    def sleeps(self, start: date, end: date) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        while start <= end:
            last = min(end, start + timedelta(days=SLEEP_SUMMARY_MAX_DAYS - 1))
            found += (
                self._call(
                    lambda client, first=start, last=last: client.get_daily_sleep_summaries(
                        first, last
                    )
                )
                or []
            )
            start = last + timedelta(days=1)
        return [sleep for sleep in found if sleep.get("calendarDate")]

    def hrv(self, day: date) -> dict[str, Any]:
        return self._call(lambda client: client.get_daily_hrv(day)) or {}

    def hrv_summaries(self, start: date, end: date) -> list[dict[str, Any]]:
        answer = self._call(lambda client: client.get_daily_hrv_summaries(start, end)) or {}
        return answer.get("hrvSummaries") or []

    def daily_summaries(self, start: date, end: date) -> list[dict[str, Any]]:
        answer = self._call(lambda client: client.get_daily_summaries(start, end)) or {}
        return answer.get("data") or []

    def vo2_max(self, start: date, end: date) -> list[dict[str, Any]]:
        return self._call(lambda client: client.get_daily_vo2_max(start, end)) or []

    def heart_rate_zones(self) -> list[dict[str, Any]]:
        return self._call(lambda client: client.get_heart_rate_zones()) or []


def _readable(error: HttpError) -> GarminError:
    match error.status_code:
        case 401 | 403:
            return GarminError(
                "Garmin rejected the API key. It has probably expired or was deleted: create a "
                f"new key at {KEY_PAGE} and save it in the server's key file."
            )
        case 404:
            return NotFound("Garmin has no such item.")
        case 429:
            return GarminError("Garmin's rate limit was reached. Try again in a while.")
        case status:
            return GarminError(f"Garmin answered with an error (HTTP {status}).")
