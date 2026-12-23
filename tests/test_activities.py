"""Checks what an activity looks like to the assistant, sport by sport."""

from datetime import UTC, datetime, timedelta

import pytest

from garmin_sync.activities import activity_details, activity_part, activity_summary, best_efforts
from garmin_sync.activities.sports import sport_of
from garmin_sync.activities.sports.any_sport import AnySport
from garmin_sync.activities.sports.lift_skiing import LiftSkiing
from garmin_sync.activities.sports.on_foot import OnFoot
from garmin_sync.activities.sports.swimming import Swimming
from garmin_sync.fit import Recording

START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def activity(type_key: str, splits: list | None = None, **summary) -> dict:
    return {
        "activityId": 1,
        "activityTypeDTO": {"typeKey": type_key},
        "summaryDTO": summary,
        "splitSummaries": splits or [],
    }


SKI_SPLITS = [
    {
        "splitType": "SKI_RUN_SPLIT",
        "noOfSplits": 1,
        "distance": 2000.0,
        "elevationLoss": 250.0,
        "duration": 300.0,
        "movingDuration": 180.0,
        "maxDistance": 2000,
    },
    {"splitType": "SKI_LIFT_SPLIT", "noOfSplits": 1, "distance": 1500.0, "duration": 400.0},
]


def ski_recording() -> Recording:
    return Recording(
        samples=[
            {"timestamp": at(second), "heart_rate": 90 if second < 400 else 130, "distance": second}
            for second in range(0, 700, 10)
        ],
        laps=[{"start_time": at(0), "total_distance": 3500.0, "lap_trigger": 13}],
        splits=[
            {
                "split_type": "ski_lift_split",
                "start_time": at(0),
                "end_time": at(399),
                "total_distance": 1500.0,
            },
            {
                "split_type": "ski_run_split",
                "start_time": at(400),
                "end_time": at(700),
                "total_distance": 2000.0,
                "total_descent": 250,
                "total_timer_time": 300.0,
                "total_moving_time": 180.0,
                "max_speed": 15.0,
            },
        ],
    )


def test_skiing_does_not_count_the_lifts():
    garmin = activity("resort_skiing", SKI_SPLITS, distance=3500.0, averageSpeed=5.0)
    answer = activity_details(garmin, [], ski_recording())
    assert answer["skied_distance_m"] == 2000
    assert answer["skied_descent_m"] == 250
    assert answer["lift_distance_m"] == 1500
    assert answer["skiing_timer_duration_s"] == 300
    assert answer["skiing_moving_duration_s"] == 180
    assert "add up to a little less" in answer["laps_are"]
    assert "distance_m" not in answer
    assert "avg_speed_kmh" not in answer
    assert answer["laps"] == [
        {
            "lap": 1,
            "start_offset_s": 400,
            "distance_m": 2000,
            "descent_m": 250,
            "timer_duration_s": 300,
            "moving_duration_s": 180,
            "max_speed_kmh": 54.0,
            "avg_heart_rate_bpm": 130,
        }
    ]
    assert "distance_including_lifts_m" in answer["time_series"]


def test_skiing_without_lifts_keeps_its_distance():
    answer = activity_details(activity("backcountry_skiing", distance=9000.0), [], None)
    assert answer["distance_m"] == 9000


def test_skiing_in_the_list_does_not_count_the_lifts_either():
    row = activity_summary(
        {
            "activityId": 1,
            "activityType": {"typeKey": "resort_skiing"},
            "distance": 3500.0,
            "splitSummaries": SKI_SPLITS,
        }
    )
    assert (row["skied_distance_m"], row["ski_runs"]) == (2000, 1)
    assert "distance_m" not in row


def test_laps_point_at_workout_steps_and_repeats_are_readable():
    workout = {
        "workoutName": "Repeats",
        "steps": [
            {"stepIndex": 0, "durationType": "DISTANCE", "durationValue": 400.0},
            {
                "stepIndex": 1,
                "durationType": "TIME",
                "durationValue": 60.0,
                "targetType": "HEART_RATE",
                "targetValueLow": 120.0,
                "targetValueHigh": 140.0,
            },
            {
                "stepIndex": 2,
                "durationType": "REPEAT_UNTIL_STEPS_CMPLT",
                "durationValue": 0.0,
                "targetValue": 4.0,
            },
        ],
    }
    recording = Recording(
        laps=[
            {"message_index": 0, "wkt_step_index": 0},
            {"message_index": 1, "wkt_step_index": 1},
            {"message_index": 2},
        ],
        workouts=[{"wkt_name": "Repeats", "wkt_description": "No faster than 6:30/km"}],
    )
    answer = activity_details(activity("running"), [workout], recording)
    assert [lap.get("workout_step") for lap in answer["laps"]] == [1, 2, None]
    assert answer["workouts"] == [
        {
            "name": "Repeats",
            "steps": [
                {"step": 1, "distance_m": 400},
                {"step": 2, "duration_s": 60, "target_heart_rate_bpm": "120-140"},
                {"step": 3, "repeat_from_step": 1, "times_in_total": 4},
            ],
            "description": "No faster than 6:30/km",
        }
    ]


def test_description_survives_when_the_workout_lookup_failed():
    recording = Recording(workouts=[{"wkt_name": "Tempo", "wkt_description": "Easy start"}])
    answer = activity_details(activity("running"), [], recording)
    assert answer["workouts"] == [{"name": "Tempo", "description": "Easy start"}]


def test_time_in_zones_skips_the_time_below_zone_1():
    recording = Recording(
        laps=[{"message_index": 0}, {"message_index": 1}],
        times_in_zones=[
            {
                "reference_mesg": "session",
                "reference_index": 0,
                "time_in_hr_zone": (600.0, 60.0, 120.0, 180.0, 240.0, 300.0, 0.0),
                "hr_zone_high_boundary": (110, 120, 130, 140, 150, 190),
                "time_in_power_zone": (0.0, 60.0, 0.0, 0.0, 0.0, 0.0, 0.0),
                "power_zone_high_boundary": (200, 250, 300, 350, 400, 4000, None),
                "functional_threshold_power": 350,
            },
            {
                "reference_mesg": "lap",
                "reference_index": 1,
                "time_in_hr_zone": (0.0, 0.0, 0.0, 0.0, 30.4, 5.0, 0.0),
            },
        ],
    )
    answer = activity_details(activity("running"), [], recording)
    assert answer["minutes_below_heart_rate_zone_1"] == 10
    assert answer["minutes_in_heart_rate_zones_1_to_5"] == [1, 2, 3, 4, 5]
    assert answer["heart_rate_zones_1_to_5_start_bpm"] == [110, 120, 130, 140, 150]
    assert answer["minutes_in_power_zones_1_to_5"] == [1, 0, 0, 0, 0]
    assert answer["power_zones_1_to_5_start_w"] == [200, 250, 300, 350, 400]
    assert answer["threshold_power_w"] == 350
    assert "seconds_in_heart_rate_zones_1_to_5" not in answer["laps"][0]
    assert answer["laps"][1]["seconds_in_heart_rate_zones_1_to_5"] == [0, 0, 0, 30, 5]


def test_activity_without_power_has_no_power_zones():
    times = {
        "reference_mesg": "session",
        "time_in_hr_zone": (60.0,) * 7,
        "power_zone_high_boundary": (None,) * 8,
    }
    answer = activity_details(activity("cycling"), [], Recording(times_in_zones=[times]))
    assert not [key for key in answer if "power" in key]


def test_pool_swim_shows_lengths_and_rests():
    lengths = [
        {
            "message_index": 0,
            "length_type": "active",
            "total_timer_time": 40.2,
            "total_strokes": 20,
        },
        {
            "message_index": 1,
            "length_type": "active",
            "total_timer_time": 44.8,
            "total_strokes": 22,
        },
        {"message_index": 2, "length_type": "idle", "total_timer_time": 15.0},
    ]
    laps = [
        {
            "message_index": 0,
            "total_distance": 50.0,
            "enhanced_avg_speed": 0.5,
            "num_active_lengths": 2,
            "num_lengths": 2,
            "first_length_index": 0,
            "swim_stroke": "freestyle",
        },
        {
            "message_index": 1,
            "total_distance": 0.0,
            "enhanced_avg_speed": 0.0,
            "num_active_lengths": 0,
            "num_lengths": 0,
            "first_length_index": 2,
            "total_timer_time": 15.0,
        },
    ]
    garmin = activity(
        "lap_swimming",
        averageSpeed=0.5,
        poolLength=25.0,
        unitOfPoolLength={"unitKey": "meter"},
        averageSWOLF=60.0,
    )
    answer = activity_details(garmin, [], Recording(laps=laps, lengths=lengths))
    assert answer["avg_pace_min_per_100m"] == "3:20"
    assert answer["pool_length"] == "25 meter"
    swim, rest = answer["laps"]
    assert (swim["stroke"], swim["seconds_per_length"]) == ("freestyle", [40, 45])
    assert swim["strokes_per_length"] == [20, 22]
    assert rest == {"lap": 2, "intensity": "rest", "timer_duration_s": 15}


def test_stops_do_not_hide_the_walking_pace():
    splits = [{"splitType": "RWD_WALK", "duration": 3600.0}]
    garmin = activity("walking", splits, distance=6000.0, movingDuration=3600.0, averageSpeed=0.5)
    answer = activity_details(garmin, [], None)
    assert answer["avg_pace_min_per_km"] == "33:20"
    assert answer["avg_moving_pace_min_per_km"] == "10:00"
    assert answer["walking_duration_s"] == 3600


def test_best_efforts_are_named_by_distance():
    row = activity_summary(
        {
            "activityId": 1,
            "fastestSplit_5000": 1500.4,
            "fastestSplit_1000": 290.0,
            "fastestSplit_1609": 480.0,
            "fastestSplit_10000": None,
            "pr": True,
        }
    )
    assert row["best_efforts_elapsed_s"] == {"1_km": 290, "1_mile": 480, "5_km": 1500}
    assert row["personal_record"] is True


def test_long_activities_are_coarse_until_zoomed():
    recording = Recording(
        samples=[{"timestamp": at(second), "heart_rate": second // 60} for second in range(7200)]
    )
    garmin = activity("cycling")
    whole = activity_details(garmin, [], recording)["time_series"]
    assert whole["seconds_per_point"] == 48
    assert "from_minute" in whole["note"]
    part = activity_part(garmin, recording, 60, 65)["time_series"]
    assert part["seconds_per_point"] == 2
    assert (part["offset_s"][0], part["offset_s"][-1]) == (3600, 3898)
    assert (part["heart_rate_bpm"][0], part["heart_rate_bpm"][-1]) == (60, 64)
    assert activity_part(garmin, recording, 500, None) is None


def test_each_clock_is_named():
    times = {"duration": 1928.0, "movingDuration": 1911.0, "elapsedDuration": 1971.0}
    row = activity_summary({"activityId": 1} | times)
    details = activity_details(activity("running", **times), [], None)
    for answer in (row, details):
        assert answer["timer_duration_s"] == 1928
        assert answer["moving_duration_s"] == 1911
        assert answer["elapsed_duration_s"] == 1971
        assert "duration_s" not in answer


def paused_run() -> Recording:
    """1200 m at 4 m/s, with the watch paused for a minute after 600 m."""
    return Recording(
        samples=[
            {"timestamp": at(second if second <= 150 else second + 60), "distance": second * 4.0}
            for second in range(301)
        ],
        events=[
            {"event": "timer", "event_type": "start", "timestamp": at(0)},
            {"event": "timer", "event_type": "stop_all", "timestamp": at(150)},
            {"event": "timer", "event_type": "start", "timestamp": at(210)},
            {"event": "timer", "event_type": "stop_all", "timestamp": at(360)},
        ],
    )


def test_best_efforts_leave_out_pauses():
    answer = best_efforts({"fastestSplit_1000": 310.0, "fastestSplit_5000": 9000.0}, paused_run())
    # The run is too short for 5 km, whatever Garmin says.
    assert answer["best_efforts_timer_s"] == {"1_km": 250}
    assert answer["best_efforts_elapsed_s"] == {"1_km": 310, "5_km": 9000}


def test_best_effort_is_the_fastest_stretch():
    distances = [0, 300, 600, 1100, 1600, 1900]
    samples = [
        {"timestamp": at(100 * index), "distance": distance}
        for index, distance in enumerate(distances)
    ]
    answer = best_efforts({"fastestSplit_1000": 200.0}, Recording(samples=samples))
    assert answer["best_efforts_timer_s"] == {"1_km": 200}


def test_best_efforts_without_recorded_distance_are_only_garmins():
    answer = best_efforts({"fastestSplit_100": 181.0}, Recording(samples=[{"timestamp": at(0)}]))
    assert answer == {"best_efforts_elapsed_s": {"100_m": 181}}


@pytest.mark.parametrize(
    ("type_key", "splits", "sport"),
    [
        ("trail_running", [], OnFoot),
        ("ultra_run", [], OnFoot),
        ("virtual_run", [], OnFoot),
        ("rucking", [], OnFoot),
        ("lap_swimming", [], Swimming),
        ("resort_snowboarding", SKI_SPLITS, LiftSkiing),
        ("resort_skiing", [], AnySport),
        ("a_new_garmin_type", [], AnySport),
        (None, [], AnySport),
    ],
)
def test_each_activity_finds_its_sport(type_key, splits, sport):
    assert isinstance(sport_of(type_key, {"splitSummaries": splits}), sport)
