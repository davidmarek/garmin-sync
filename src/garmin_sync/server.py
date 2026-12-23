"""The MCP server: five read-only tools over one person's Garmin data."""

from __future__ import annotations

import logging
import os
from datetime import date, timedelta
from typing import Annotated, Any

import uvicorn
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from garmin_sync import shape
from garmin_sync.calls import ReportingServer, configure_logging, current_ref
from garmin_sync.errors import NextStep, Problem
from garmin_sync.fit import UnreadableFile, read_recording
from garmin_sync.garmin import Garmin, GarminError, NotFound

_log = logging.getLogger(__name__)

MAX_DAYS = 92
PORT = 8000

INSTRUCTIONS = """\
Read-only access to the user's own Garmin data, read live from Garmin Connect.

- An activity is something the user did and recorded. A workout is a plan that an activity may \
have followed.
- A sleep is dated by the morning the user woke up: Monday's sleep is Sunday night into Monday.
- To analyse training, start with list_activities, open the interesting ones with get_activity, \
and use get_training_context to see how recovered the user was.
- Today's values can still change during the day.
- When a call fails or an answer has notes, tell the user, including the ref code. They can \
find it in the server's log.
"""

StartDate = Annotated[
    date | None, Field(description="First day, YYYY-MM-DD. Defaults to 6 days before end_date.")
]
EndDate = Annotated[date | None, Field(description="Last day, YYYY-MM-DD. Defaults to today.")]


def _period(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or date.today()
    start = start or end - timedelta(days=6)
    if start > end:
        raise Problem("start_date must not be after end_date.", NextStep.FIX_REQUEST)
    if (end - start).days >= MAX_DAYS:
        raise Problem(f"Ask for at most {MAX_DAYS} days at a time.", NextStep.FIX_REQUEST)
    return start, end


def create_server(garmin: Garmin) -> MCPServer:
    server = ReportingServer("garmin-sync", title="Garmin", instructions=INSTRUCTIONS)

    def tool(title: str):
        def register(function):
            annotations = ToolAnnotations(
                read_only_hint=True,
                destructive_hint=False,
                idempotent_hint=True,
                open_world_hint=False,
            )
            return server.tool(title=title, annotations=annotations)(function)

        return register

    @tool("List activities")
    def list_activities(
        start_date: Annotated[
            date | None, Field(description="Only activities from this day on, YYYY-MM-DD.")
        ] = None,
        end_date: Annotated[
            date | None, Field(description="Only activities up to this day, YYYY-MM-DD.")
        ] = None,
        activity_type: Annotated[
            str | None,
            Field(description="Garmin type such as running, trail_running, cycling or swimming."),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        offset: Annotated[int, Field(ge=0, description="Activities to skip, for paging.")] = 0,
    ) -> dict[str, Any]:
        """List the user's recorded activities, newest first, with their key numbers."""
        if start_date and end_date and start_date > end_date:
            raise Problem("start_date must not be after end_date.", NextStep.FIX_REQUEST)
        # One extra activity tells whether there are more.
        found = garmin.activities(
            start=offset,
            limit=limit + 1,
            start_date=start_date,
            end_date=end_date,
            activity_type=activity_type,
        )
        return {
            "activities": [shape.activity_summary(activity) for activity in found[:limit]],
            "has_more": len(found) > limit,
        }

    @tool("Get activity details")
    def get_activity(
        activity_id: Annotated[int, Field(gt=0, description="From list_activities.")],
    ) -> dict[str, Any]:
        """Get one activity in detail: totals, laps, the workout it followed, and heart rate,
        speed, cadence, power and altitude over time (condensed to about 150 points)."""
        try:
            activity = garmin.activity(activity_id)
        except NotFound:
            raise Problem(
                f"There is no activity with ID {activity_id}.", NextStep.FIX_REQUEST
            ) from None
        notes: list[str] = []

        def note(text: str) -> None:
            _log.warning("Activity %d is incomplete: %s", activity_id, text)
            notes.append(f"{text} (ref {current_ref()})")

        recording, workouts = None, []
        try:
            recording = read_recording(garmin.activity_file(activity_id))
        except NotFound:
            note("No laps or time series: the activity has no recorded file.")
        except UnreadableFile as error:
            note(f"No laps or time series: {error} The totals are still correct.")
        except GarminError as error:
            note(f"No laps or time series: {error} The totals are still correct. {error.next_step}")
        if recording and recording.ignored_files:
            note(
                f"Garmin provided {recording.ignored_files + 1} recordings and only the first was "
                "read, so laps and time series may be incomplete."
            )
        try:
            workouts = garmin.workouts(activity_id)
        except GarminError as error:
            note(f"Could not check which workout this followed: {error} {error.next_step}")
        details = shape.activity_details(activity, workouts, recording)
        return details | ({"notes": notes} if notes else {})

    @tool("List sleep")
    def list_sleep(start_date: StartDate = None, end_date: EndDate = None) -> dict[str, Any]:
        """List the user's sleep per night: score, times, stages and heart rate. Covers the last
        7 days by default and at most 92 days. Nights without data are left out."""
        nights = garmin.sleeps(*_period(start_date, end_date))
        return {"sleep": [shape.sleep_summary(night) for night in nights]}

    @tool("Get sleep details")
    def get_sleep(
        day: Annotated[
            date | None,
            Field(description="The morning the user woke up, YYYY-MM-DD. Defaults to today."),
        ] = None,
    ) -> dict[str, Any]:
        """Get one night in detail: stages, what helped or hurt the score, blood oxygen,
        breathing, and heart rate variability (HRV) through the night."""
        day = day or date.today()
        sleep = garmin.sleep(day)
        if sleep is None:
            raise Problem(
                f"Garmin has no sleep for {day}. The watch may not have been worn or synced yet.",
                NextStep.FIX_REQUEST,
            )
        return shape.sleep_details(sleep, garmin.hrv(day))

    @tool("Get training context")
    def get_training_context(
        start_date: StartDate = None, end_date: EndDate = None
    ) -> dict[str, Any]:
        """Get what helps to interpret training: resting heart rate, HRV and Body Battery per day,
        VO2 max measurements, and the user's current heart rate zones. Covers the last 7 days by
        default and at most 92 days."""
        start, end = _period(start_date, end_date)
        return shape.training_context(
            garmin.daily_summaries(start, end),
            garmin.hrv_summaries(start, end),
            garmin.vo2_max(start, end),
            garmin.heart_rate_zones(),
        )

    @server.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    return server


def main() -> None:
    hosts = os.environ.get("GARMIN_SYNC_ALLOWED_HOSTS", f"localhost:{PORT},127.0.0.1:{PORT}")
    server = create_server(Garmin(os.environ.get("GARMIN_SYNC_KEY_FILE")))
    configure_logging()
    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts.split(",")),
    )
    # Tool calls are logged with more detail than an access log would give.
    uvicorn.run(
        app,
        host=os.environ.get("GARMIN_SYNC_HOST", "127.0.0.1"),
        port=PORT,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
