"""Drives the tools through an MCP client, with Garmin replaced by a fake."""

import asyncio
import io
import json
import logging
import re
from datetime import date, timedelta

import pytest
from fitfile import archive, run_file
from mcp import Client

from garmin_sync.calls import configure_logging
from garmin_sync.errors import NextStep
from garmin_sync.garmin import GarminError, NotFound
from garmin_sync.server import create_server

RUN = {
    "activityId": 1,
    "activityName": "Morning Run",
    "activityType": {"typeKey": "running"},
    "startTimeLocal": "2026-01-05 09:00:00",
    "distance": 1800.4,
    "duration": 600.2,
    "averageSpeed": 3.0,
    "averageHR": 150.0,
    "hrTimeInZone_1": 0.0,
    "hrTimeInZone_2": 300.0,
    "hrTimeInZone_3": 300.0,
    "hrTimeInZone_4": 0.0,
    "hrTimeInZone_5": 0.0,
    "fastestSplit_1000": 320.0,
    "ownerFullName": "Somebody",
}
RUN_DETAILS = {
    "activityId": 1,
    "activityName": "Morning Run",
    "activityTypeDTO": {"typeKey": "running"},
    "summaryDTO": {
        "startTimeLocal": "2026-01-05T09:00:00.0",
        "distance": 1800.4,
        "averageSpeed": 3.0,
        "directWorkoutRpe": 40,
    },
}
PLAN = {
    "workoutName": "Tempo",
    "steps": [
        {
            "intensity": "ACTIVE",
            "durationType": "DISTANCE",
            "durationValue": 1000.0,
            "targetType": "SPEED",
            "targetValueLow": 2.5,
            "targetValueHigh": 4.0,
        }
    ],
}


def night(day: date) -> dict:
    return {
        "calendarDate": day.isoformat(),
        "sleepTimeSeconds": 7 * 3600,
        # 23:30 to 07:00 as wall-clock time written as if it were UTC.
        "sleepStartTimestampLocal": 1767569400000,
        "sleepEndTimestampLocal": 1767596400000,
        "sleepScores": {
            "overall": {"value": 85, "qualifierKey": "GOOD"},
            "totalDuration": {"qualifierKey": "GOOD", "optimalStart": 28800.0},
        },
    }


class FakeGarmin:
    def __init__(self):
        self.asked = {}

    def activities(self, **filters):
        self.asked = filters
        return [RUN | {"activityId": number} for number in range(1, 4)][: filters["limit"]]

    def activity(self, activity_id):
        if activity_id != 1:
            raise NotFound("Garmin has no such item.", NextStep.FIX_REQUEST)
        return RUN_DETAILS

    def workouts(self, activity_id):
        return [PLAN]

    def activity_file(self, activity_id):
        return archive(("1_ACTIVITY.fit", run_file()))

    def sleep(self, day):
        return night(day) if day == date(2026, 1, 5) else None

    def sleeps(self, start, end):
        self.asked = {"start": start, "end": end}
        return [night(end)]

    def hrv(self, day):
        return {
            "hrvSummary": {"lastNightAvg": 60},
            "hrvReadings": [{"readingTimeLocal": "2026-01-05T00:05:00.0", "hrvValue": 55}],
        }

    def hrv_summaries(self, start, end):
        return [{"calendarDate": "2026-01-05", "lastNightAvg": 60, "status": "BALANCED"}]

    def daily_summaries(self, start, end):
        return [
            {
                "calendarDate": "2026-01-05",
                "heartRate": {"restingValue": 50},
                "bodyBattery": {"maxValue": 90, "minValue": 20},
            }
        ]

    def vo2_max(self, start, end):
        return [
            {
                "generic": {
                    "calendarDate": "2026-01-05",
                    "sport": "RUNNING",
                    "vo2MaxPreciseValue": 45.1,
                },
                "cycling": None,
            }
        ]

    def heart_rate_zones(self):
        return [{"sport": "DEFAULT", **{f"zone{n}Floor": 100 + n * 10 for n in range(1, 6)}}]


@pytest.fixture
def garmin():
    return FakeGarmin()


@pytest.fixture
def call(garmin):
    def call(name, **arguments):
        async def run():
            async with Client(create_server(garmin)) as client:
                return await client.call_tool(name, arguments)

        result = asyncio.run(run())
        text = result.content[0].text
        return text if result.is_error else json.loads(text)

    return call


def test_every_tool_is_marked_read_only(garmin):
    async def run():
        async with Client(create_server(garmin)) as client:
            return (await client.list_tools()).tools

    tools = asyncio.run(run())
    assert {tool.name for tool in tools} == {
        "list_activities",
        "get_activity",
        "list_sleep",
        "get_sleep",
        "get_training_context",
    }
    assert all(tool.annotations.read_only_hint for tool in tools)


def test_activities_are_listed_with_units_and_paging(call, garmin):
    answer = call("list_activities", limit=2, activity_type="running")
    assert garmin.asked["activity_type"] == "running"
    assert answer["has_more"] is True
    assert [activity["activity_id"] for activity in answer["activities"]] == [1, 2]
    run = answer["activities"][0]
    assert run["avg_pace_min_per_km"] == "5:33"
    assert run["distance_m"] == 1800
    assert run["minutes_in_heart_rate_zones_1_to_5"] == [0, 5, 5, 0, 0]
    assert "Somebody" not in json.dumps(answer)


def test_last_page_has_no_more(call):
    assert call("list_activities", limit=3)["has_more"] is False


def test_activity_details_include_laps_series_and_workout(call):
    answer = call("get_activity", activity_id=1)
    assert [lap["avg_heart_rate_bpm"] for lap in answer["laps"]] == [140, 160]
    assert [lap["start_offset_s"] for lap in answer["laps"]] == [0, 300]
    assert answer["laps"][0]["avg_pace_min_per_km"] == "5:33"
    series = answer["time_series"]
    assert len(series["offset_s"]) == 150
    assert (series["heart_rate_bpm"][0], series["heart_rate_bpm"][-1]) == (140, 160)
    assert set(series["cadence_steps_per_min"]) == {160}
    assert series["distance_m"][-1] == 599 * 3
    assert answer["perceived_effort_1_to_10"] == 4
    assert answer["workouts"][0]["steps"][0]["target_pace_min_per_km"] == "4:10-6:40"


@pytest.mark.parametrize("content", [b"not a zip", archive(("1.gpx", b"<gpx/>"))])
def test_activity_without_a_readable_file_still_has_totals(call, garmin, content):
    garmin.activity_file = lambda activity_id: content
    answer = call("get_activity", activity_id=1)
    assert answer["distance_m"] == 1800
    assert "No laps or time series" in answer["notes"][0]
    assert "laps" not in answer


def test_manually_entered_activity_has_no_file(call, garmin):
    def missing(activity_id):
        raise NotFound("Garmin has no such item.", NextStep.FIX_REQUEST)

    garmin.activity_file = missing
    assert "no recorded file" in call("get_activity", activity_id=1)["notes"][0]


def test_unknown_activity_is_explained(call):
    assert "no activity with ID 2" in call("get_activity", activity_id=2)


def test_sleep_list_defaults_to_the_last_seven_days(call, garmin):
    answer = call("list_sleep")
    assert garmin.asked == {"start": date.today() - timedelta(days=6), "end": date.today()}
    assert answer["sleep"][0]["asleep_min"] == 420


def test_sleep_details_use_local_time_and_minutes(call):
    answer = call("get_sleep", day="2026-01-05")
    assert answer["fell_asleep_local"] == "2026-01-04T23:30"
    assert answer["woke_up_local"] == "2026-01-05T07:00"
    assert answer["ratings"]["duration"]["optimal_from_min"] == 480
    assert answer["hrv_readings_ms"] == [["00:05", 55]]


def test_missing_sleep_is_explained(call):
    assert "no sleep for 2026-01-06" in call("get_sleep", day="2026-01-06")


def test_training_context_joins_measurements_per_day(call):
    answer = call("get_training_context", start_date="2026-01-01", end_date="2026-01-05")
    assert answer["days"] == [
        {
            "date": "2026-01-05",
            "resting_heart_rate_bpm": 50,
            "body_battery_highest": 90,
            "body_battery_lowest": 20,
            "hrv": {"overnight_avg_ms": 60, "status": "BALANCED"},
        }
    ]
    assert answer["vo2_max_measurements"][0]["ml_per_kg_per_min"] == 45.1
    assert answer["heart_rate_zones"][0]["zone_1_to_5_start_bpm"] == [110, 120, 130, 140, 150]


@pytest.mark.parametrize(
    ("start", "end", "reason"),
    [("2026-01-05", "2026-01-01", "not be after"), ("2025-01-01", "2026-01-01", "at most 92")],
)
def test_impossible_periods_are_explained(call, start, end, reason):
    assert reason in call("list_sleep", start_date=start, end_date=end)


def failing(error):
    def fail(*_, **__):
        raise error

    return fail


def ref_in(text: str) -> str:
    return re.search(r"\(ref ([0-9a-f]{6})\)", text)[1]


@pytest.fixture
def log():
    """What the server's log would show, with reference codes."""
    configure_logging()
    root = logging.getLogger()
    stream = io.StringIO()
    root.handlers[0].setStream(stream)
    yield stream.getvalue
    root.handlers.clear()


def test_garmin_failures_say_what_to_do_and_can_be_found_in_the_log(call, garmin, log):
    garmin.sleeps = failing(GarminError("Create a new key.", NextStep.ASK_USER))
    answer = call("list_sleep", end_date="2026-01-05")
    assert answer.startswith(f"Create a new key. {NextStep.ASK_USER}")
    line = next(line for line in log().splitlines() if f"[{ref_in(answer)}]" in line)
    assert "WARNING" in line
    assert '"list_sleep" {"end_date": "2026-01-05"} failed' in line


def test_bugs_hide_internals_from_the_caller_but_not_from_the_log(call, garmin, log):
    garmin.sleeps = failing(KeyError("secret detail"))
    answer = call("list_sleep")
    assert NextStep.REPORT_BUG in answer
    assert "secret detail" not in answer
    assert f"ERROR [{ref_in(answer)}]" in log()
    assert "KeyError: 'secret detail'" in log()


@pytest.mark.parametrize(
    ("tool", "arguments", "reason"),
    [("list_sleep", {"start_date": "yesterday"}, "start_date:"), ("nonsense", {}, "nonsense")],
)
def test_wrong_requests_are_explained_and_logged(call, log, tool, arguments, reason):
    answer = call(tool, **arguments)
    assert reason in answer
    assert NextStep.FIX_REQUEST in answer
    assert f"[{ref_in(answer)}]" in log()


def test_successful_calls_are_logged_without_their_data(call, log):
    call("get_sleep", day="2026-01-05")
    assert '"get_sleep" {"day": "2026-01-05"} ok in' in log()
    assert "score" not in log()


def test_line_breaks_in_arguments_cannot_fake_log_lines(call, log):
    call("list_activities", activity_type="x\n2026 INFO fake")
    assert len(log().splitlines()) == 1


def test_missing_laps_are_noted_and_logged(call, garmin, log):
    garmin.activity_file = failing(GarminError("Garmin timed out.", NextStep.RETRY_LATER))
    answer = call("get_activity", activity_id=1)
    note = answer["notes"][0]
    assert "Garmin timed out. The totals are still correct." in note
    assert f"WARNING [{ref_in(note)}]" in log()


def test_failed_workout_lookup_keeps_the_rest(call, garmin):
    garmin.workouts = failing(GarminError("Garmin timed out.", NextStep.RETRY_LATER))
    answer = call("get_activity", activity_id=1)
    assert len(answer["laps"]) == 2
    assert "which workout" in answer["notes"][0]


def test_extra_recordings_are_not_ignored_silently(call, garmin):
    recording = run_file()
    garmin.activity_file = lambda _: archive(("1.fit", recording), ("2.fit", recording))
    answer = call("get_activity", activity_id=1)
    assert len(answer["laps"]) == 2
    assert "2 recordings and only the first was read" in answer["notes"][0]


def test_zoom_returns_only_that_part(call):
    answer = call("get_activity", activity_id=1, from_minute=5, to_minute=6)
    assert set(answer) == {"activity_id", "name", "type", "time_series"}
    assert answer["time_series"]["offset_s"] == list(range(300, 360))
    assert set(answer["time_series"]["heart_rate_bpm"]) == {160}


@pytest.mark.parametrize(
    ("part", "reason"),
    [
        ({"from_minute": 6, "to_minute": 5}, "must be after"),
        ({"from_minute": 90}, "Nothing was recorded"),
    ],
)
def test_impossible_zooms_are_explained(call, part, reason):
    assert reason in call("get_activity", activity_id=1, **part)


def test_zoom_without_a_recording_is_an_error(call, garmin):
    garmin.activity_file = failing(NotFound("Garmin has no such item.", NextStep.FIX_REQUEST))
    assert "no recorded file" in call("get_activity", activity_id=1, from_minute=1)


def test_details_have_the_same_best_efforts_as_the_list(call, garmin):
    row = call("list_activities")["activities"][0]
    answer = call("get_activity", activity_id=1)
    assert answer["best_efforts_elapsed_s"] == row["best_efforts_elapsed_s"] == {"1_km": 320}
    day = date(2026, 1, 5)
    assert (garmin.asked["start_date"], garmin.asked["end_date"]) == (day, day)


def test_details_survive_without_best_efforts(call, garmin):
    garmin.activities = failing(GarminError("Garmin timed out.", NextStep.RETRY_LATER))
    answer = call("get_activity", activity_id=1)
    assert answer["laps"]
    assert "best_efforts_elapsed_s" not in answer
    assert "Could not get the best efforts" in answer["notes"][0]
