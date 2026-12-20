"""The HTTP layer, driven the way API Gateway drives it: one event in, one response out."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from alaav import runtime
from alaav.api.app import app
from alaav.engine.services import Services
from support import BASE_LAT, BASE_LON, FakeClock

Call = Callable[..., tuple[int, dict[str, Any]]]

SETTINGS = runtime.Settings(
    table_name="unused-here",
    session_secret="a-test-secret-that-is-long-enough-000",
    volunteer_join_code="warm-hands",
    coordinator_code="night-desk-42",
    state_machine_arn="",
)


class _LambdaContext:
    function_name = "alaav-test"
    memory_limit_in_mb = 512
    invoked_function_arn = "arn:aws:lambda:ap-south-1:000000000000:function:alaav-test"
    aws_request_id = "test-request"


@pytest.fixture
def call(svc: Services, monkeypatch: pytest.MonkeyPatch) -> Call:
    monkeypatch.setattr(runtime, "services", lambda: svc)
    monkeypatch.setattr(runtime, "settings", lambda: SETTINGS)

    def call(
        method: str, path: str, body: Any = None, token: str | None = None
    ) -> tuple[int, dict[str, Any]]:
        headers = {"content-type": "application/json"}
        if token:
            headers["authorization"] = f"Bearer {token}"
        event = {
            "version": "2.0",
            "routeKey": "$default",
            "rawPath": path,
            "rawQueryString": "",
            "headers": headers,
            "requestContext": {
                "http": {"method": method, "path": path, "sourceIp": "203.0.113.9"},
                "requestId": "test-request",
                "stage": "$default",
            },
            "body": json.dumps(body) if body is not None else None,
            "isBase64Encoded": False,
        }
        response = app.resolve(event, _LambdaContext())
        return response["statusCode"], json.loads(response["body"])

    return call


def join(call: Call, name: str, *, on_duty_at_metres_north: float | None = 100) -> str:
    status, body = call("POST", "/volunteers/join", {"name": name, "join_code": "warm-hands"})
    assert status == 201
    token: str = body["token"]
    if on_duty_at_metres_north is not None:
        lat = BASE_LAT + on_duty_at_metres_north / 111_320
        status, _ = call(
            "POST", "/me/duty", {"on": True, "lat": lat, "lon": BASE_LON, "blankets": 4}, token
        )
        assert status == 200
    return token


def a_report(key: str = "report-key-0001", **more: Any) -> dict[str, Any]:
    return {"client_key": key, "lat": BASE_LAT, "lon": BASE_LON, **more}


def coordinator(call: Call) -> str:
    status, body = call("POST", "/coordinator/login", {"code": "night-desk-42"})
    assert status == 200
    token: str = body["token"]
    return token


# -- the whole journey -----------------------------------------------------------------


def test_report_to_resolution(call: Call, clock: FakeClock) -> None:
    asha = join(call, "Asha Kumari")

    status, receipt = call("POST", "/reports", a_report(elderly=True, note="near the tea stall"))
    assert status == 201
    assert receipt["merged"] is False

    # The offer is already in Asha's inbox: the report request started round one.
    _, inbox = call("GET", "/me/inbox", token=asha)
    [offer] = inbox["offers"]
    assert offer["note"] == "near the tea stall"
    case_id = offer["case_id"]

    status, inbox = call("POST", f"/cases/{case_id}/accept", token=asha)
    assert status == 200
    assert inbox["current_case"]["status"] == "ASSIGNED"

    _, tracking = call("GET", f"/track/{receipt['tracking_token']}")
    assert tracking["status"] == "ASSIGNED"
    assert tracking["volunteer"]["first_name"] == "Asha"

    clock.advance(300)
    assert call("PUT", "/me/location", {"lat": BASE_LAT, "lon": BASE_LON}, asha)[0] == 200
    assert call("POST", f"/cases/{case_id}/arrive", token=asha)[0] == 200
    status, inbox = call(
        "POST",
        f"/cases/{case_id}/resolve",
        {"outcome": "BLANKET_GIVEN", "blankets_given": 1},
        asha,
    )
    assert status == 200
    assert inbox["current_case"] is None
    assert inbox["me"]["blankets"] == 3

    _, tracking = call("GET", f"/track/{receipt['tracking_token']}")
    assert (tracking["status"], tracking["outcome"]) == ("RESOLVED", "BLANKET_GIVEN")

    _, board = call("GET", "/board", token=coordinator(call))
    assert board["cases"] == []
    assert board["last_24_hours"]["resolved"] == 1
    assert board["last_24_hours"]["median_seconds_to_close"] == 300


def test_a_second_report_of_the_same_spot_is_merged(call: Call) -> None:
    _, first = call("POST", "/reports", a_report("report-key-0001"))
    status, second = call("POST", "/reports", a_report("report-key-0002"))

    assert status == 201
    assert second == {"tracking_token": first["tracking_token"], "merged": True}


def test_the_second_volunteer_to_accept_gets_a_conflict(call: Call) -> None:
    asha = join(call, "Asha", on_duty_at_metres_north=100)
    bilal = join(call, "Bilal", on_duty_at_metres_north=200)
    call("POST", "/reports", a_report())
    case_id = call("GET", "/me/inbox", token=asha)[1]["offers"][0]["case_id"]

    assert call("POST", f"/cases/{case_id}/accept", token=asha)[0] == 200
    status, body = call("POST", f"/cases/{case_id}/accept", token=bilal)

    assert status == 409
    assert body["error"] == "already_taken"
    assert body["message"]


def test_a_volunteer_who_goes_on_duty_is_offered_cases_that_were_waiting(call: Call) -> None:
    call("POST", "/reports", a_report())

    asha = join(call, "Asha")

    assert len(call("GET", "/me/inbox", token=asha)[1]["offers"]) == 1


def test_handing_a_case_back_offers_it_to_someone_else(call: Call) -> None:
    asha = join(call, "Asha", on_duty_at_metres_north=100)
    call("POST", "/reports", a_report())
    case_id = call("GET", "/me/inbox", token=asha)[1]["offers"][0]["case_id"]
    call("POST", f"/cases/{case_id}/accept", token=asha)
    bilal = join(call, "Bilal", on_duty_at_metres_north=300)

    status, inbox = call("POST", f"/cases/{case_id}/hand-back", {"reason": "puncture"}, asha)

    assert status == 200
    assert inbox["current_case"] is None
    assert call("GET", "/me/inbox", token=bilal)[1]["offers"][0]["case_id"] == case_id


def test_a_coordinator_can_read_a_case_history_and_cancel_it(call: Call) -> None:
    asha = join(call, "Asha")
    call("POST", "/reports", a_report())
    case_id = call("GET", "/me/inbox", token=asha)[1]["offers"][0]["case_id"]
    desk = coordinator(call)

    status, detail = call("POST", f"/cases/{case_id}/cancel", {"reason": "prank report"}, desk)

    assert status == 200
    assert detail["case"]["status"] == "CANCELLED"
    assert detail["history"][-1]["kind"] == "CANCELLED"
    assert call("GET", "/me/inbox", token=asha)[1]["offers"] == []


# -- who may do what -------------------------------------------------------------------


def test_joining_needs_the_right_code(call: Call) -> None:
    status, body = call("POST", "/volunteers/join", {"name": "Mallory", "join_code": "guess"})

    assert (status, body["error"]) == (401, "not_signed_in")


def test_volunteer_routes_need_a_session(call: Call) -> None:
    assert call("GET", "/me/inbox")[0] == 401
    assert call("GET", "/me/inbox", token="made.up")[0] == 401


def test_a_volunteer_cannot_open_the_coordinator_board(call: Call) -> None:
    asha = join(call, "Asha")

    status, body = call("GET", "/board", token=asha)

    assert (status, body["error"]) == (403, "wrong_role")


def test_a_coordinator_session_cannot_act_as_a_volunteer(call: Call) -> None:
    assert call("GET", "/me/inbox", token=coordinator(call))[0] == 403


def test_reporting_and_tracking_need_no_session(call: Call) -> None:
    status, receipt = call("POST", "/reports", a_report())

    assert status == 201
    assert call("GET", f"/track/{receipt['tracking_token']}")[0] == 200


# -- bad input -------------------------------------------------------------------------


def test_a_bad_report_is_refused_with_a_reason(call: Call) -> None:
    status, body = call("POST", "/reports", a_report(lat=123.0))

    assert status == 400
    assert body == {"error": "invalid_input", "message": "lat must be between -90 and 90."}


def test_a_body_that_is_not_json_is_refused(call: Call) -> None:
    assert call("POST", "/reports")[0] == 400
    assert call("POST", "/reports", ["not", "an", "object"])[0] == 400


def test_unknown_things_are_not_found(call: Call) -> None:
    asha = join(call, "Asha")

    assert call("GET", "/track/no-such-token")[0] == 404
    assert call("POST", "/cases/case-nope/accept", token=asha)[0] == 404


def test_anyone_can_see_whether_volunteers_are_on_duty(call: Call) -> None:
    assert call("GET", "/status")[1]["volunteers_on_duty"] == 0

    join(call, "Asha")

    status, body = call("GET", "/status")
    assert status == 200
    assert body["volunteers_on_duty"] == 1


def test_health(call: Call) -> None:
    assert call("GET", "/health") == (200, {"ok": True})


# -- the public contention test ----------------------------------------------------------


def test_the_contention_test_runs_and_then_asks_callers_to_slow_down(call: Call) -> None:
    status, result = call("POST", "/sandbox/storm")
    assert status == 200
    assert result["passed"] is True

    status, body = call("POST", "/sandbox/storm")
    assert (status, body["error"]) == (429, "slow_down")


def test_a_browser_preflight_is_answered(call: Call) -> None:
    """Without this a browser refuses to send any report: see docs/what-broke.md."""
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/reports",
        "rawQueryString": "",
        "headers": {
            "origin": "https://main.example.amplifyapp.com",
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type",
        },
        "requestContext": {
            "http": {"method": "OPTIONS", "path": "/reports", "sourceIp": "203.0.113.9"},
            "requestId": "test-request",
            "stage": "$default",
        },
        "body": None,
        "isBase64Encoded": False,
    }
    response = app.resolve(event, _LambdaContext())
    assert 200 <= response["statusCode"] < 300
    headers = {k.lower(): v for k, v in (response.get("headers") or {}).items()}
    multi = {k.lower(): v for k, v in (response.get("multiValueHeaders") or {}).items()}
    allowed = headers.get("access-control-allow-methods") or ",".join(
        multi.get("access-control-allow-methods", [])
    )
    assert "POST" in allowed
