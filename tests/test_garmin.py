"""Checks the Garmin access layer against a fake HTTP session."""

import base64
import json
import time
from datetime import date

import pytest
import requests

from garmin_sync import garmin as module
from garmin_sync.errors import NextStep
from garmin_sync.garmin import Garmin, GarminError, NotFound


def token() -> str:
    claims = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + 86400}).encode())
    return f"e30.{claims.decode().rstrip('=')}.x"


@pytest.fixture
def http(monkeypatch, tmp_path):
    """Records requests; `http.answers` maps part of a URL to (status, body)."""

    class Http:
        requests: list[str] = []
        answers: dict = {}

    http = Http()
    http.requests, http.answers = [], {}

    def send(self, request, **_):
        http.requests.append(request.url)
        status, body = next(
            (answer for part, answer in http.answers.items() if part in request.url),
            (200, token() if "/token" in request.url else []),
        )
        response = requests.Response()
        response.status_code = status
        response._content = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        response.url = request.url
        return response

    monkeypatch.setattr(requests.Session, "send", send)
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "key")
    authenticator = module.PersonalApiAuthenticator
    monkeypatch.setattr(
        module,
        "PersonalApiAuthenticator",
        lambda: authenticator(bearer_token_cache_file=tmp_path / "token.json"),
    )
    return http


def test_long_sleep_ranges_are_split_without_gaps_or_overlap(http):
    Garmin().sleeps(date(2026, 1, 1), date(2026, 3, 1))
    ranges = [url.split("?")[1] for url in http.requests if "Summaries" in url]
    assert ranges == [
        "startDate=2026-01-01&endDate=2026-01-28",
        "startDate=2026-01-29&endDate=2026-02-25",
        "startDate=2026-02-26&endDate=2026-03-01",
    ]


def test_sub_types_are_sent_with_their_parent(http):
    http.answers["activityTypes"] = (
        200,
        [{"key": "running"}, {"key": "trail_running", "parent": "running"}],
    )
    garmin = Garmin()
    filters = {"start": 0, "limit": 5, "start_date": None, "end_date": None}
    garmin.activities(**filters, activity_type="trail_running")
    assert "activityType=running&activitySubType=trail_running" in http.requests[-1]
    with pytest.raises(GarminError, match="Main types: running"):
        garmin.activities(**filters, activity_type="jogging")


def test_rejected_token_is_renewed_once_and_then_blamed_on_the_key(http):
    http.answers["heartRateZones"] = (401, {})
    with pytest.raises(GarminError, match="create a new key"):
        Garmin().heart_rate_zones()
    assert sum("/token" in url for url in http.requests) == 2


def test_expired_key_is_explained(http):
    http.answers["/token"] = (401, "")
    with pytest.raises(GarminError, match="create a new key"):
        Garmin().heart_rate_zones()


def test_missing_key_is_explained(http, monkeypatch):
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "")
    with pytest.raises(GarminError, match="could not log in"):
        Garmin().heart_rate_zones()


def test_missing_items_and_rate_limits_are_told_apart(http):
    http.answers["/activity/1"] = (404, {})
    http.answers["/activity/2"] = (429, {})
    with pytest.raises(NotFound):
        Garmin().activity(1)
    with pytest.raises(GarminError, match="rate limit"):
        Garmin().activity(2)


def test_day_without_sleep_is_none(http):
    http.answers["dailySleep"] = (200, {"calendarDate": None})
    assert Garmin().sleep(date(2026, 1, 1)) is None


def test_replaced_key_file_is_used_without_a_restart(http, tmp_path):
    key_file = tmp_path / "key"
    garmin = Garmin(str(key_file))
    with pytest.raises(GarminError, match="does not exist"):
        garmin.heart_rate_zones()
    key_file.write_text("first")
    garmin.heart_rate_zones()
    key_file.write_text("second")
    garmin.heart_rate_zones()
    assert sum("/token" in url for url in http.requests) == 2


@pytest.mark.parametrize(
    ("status", "next_step"),
    [
        (400, NextStep.REPORT_BUG),
        (403, NextStep.ASK_USER),
        (404, NextStep.FIX_REQUEST),
        (429, NextStep.RETRY_LATER),
        (504, NextStep.RETRY_LATER),
    ],
)
def test_failed_requests_are_logged_and_classified(http, caplog, status, next_step):
    http.answers["/files/activity/7"] = (status, "<html>")
    with pytest.raises(GarminError) as failure:
        Garmin().activity_file(7)
    assert failure.value.next_step is next_step
    assert f"/download-service/files/activity/7 answered HTTP {status}" in caplog.text
