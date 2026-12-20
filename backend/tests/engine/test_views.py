"""Who is allowed to see what."""

from __future__ import annotations

import json

import pytest

from alaav.domain.models import Outcome
from alaav.engine import closing, dispatch, fieldwork, views
from alaav.engine.errors import NotFound
from alaav.engine.services import Services
from support import FakeClock, report, volunteer_on_duty


def test_a_reporter_can_follow_progress_without_seeing_where_anyone_is(svc: Services) -> None:
    asha = volunteer_on_duty(svc, "Asha Kumari", metres_north=730)
    receipt = report(svc)
    dispatch.start_round(svc, receipt.case_id)
    dispatch.accept(svc, receipt.case_id, asha)

    view = views.tracking(svc, receipt.tracking_token)

    assert view["status"] == "ASSIGNED"
    assert view["volunteer"] == {"first_name": "Asha", "distance_m": 700}
    exposed = json.dumps(view)
    for secret in ("lat", "lon", "Kumari", asha, receipt.case_id):
        assert secret not in exposed


def test_an_unknown_tracking_link_is_not_found(svc: Services) -> None:
    with pytest.raises(NotFound):
        views.tracking(svc, "not-a-real-token")


def test_a_free_volunteer_sees_offers_most_urgent_first(svc: Services) -> None:
    routine = report(svc, "report-0001").case_id
    urgent = report(svc, "report-0002", metres_north=400, unresponsive=True).case_id
    asha = volunteer_on_duty(svc, metres_north=200)
    dispatch.offer_waiting_cases(svc)

    view = views.inbox(svc, asha)

    assert [offer["case_id"] for offer in view["offers"]] == [urgent, routine]
    assert view["current_case"] is None


def test_offers_past_their_time_are_not_shown(svc: Services, clock: FakeClock) -> None:
    asha = volunteer_on_duty(svc)
    dispatch.start_round(svc, report(svc).case_id)

    clock.advance(61)

    assert views.inbox(svc, asha)["offers"] == []


def test_a_busy_volunteer_sees_their_case_and_no_offers(svc: Services) -> None:
    asha = volunteer_on_duty(svc, metres_north=200)
    mine = report(svc, "report-0001").case_id
    other = report(svc, "report-0002", metres_north=400).case_id
    dispatch.start_round(svc, mine)
    dispatch.start_round(svc, other)
    dispatch.accept(svc, mine, asha)

    view = views.inbox(svc, asha)

    assert view["current_case"]["case_id"] == mine
    assert "tracking_token" not in view["current_case"]
    assert view["offers"] == []


def test_the_board_shows_active_cases_people_on_duty_and_results(
    svc: Services, clock: FakeClock
) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=600)
    done = report(svc, "report-0001").case_id
    dispatch.start_round(svc, done)
    clock.advance(30)
    dispatch.accept(svc, done, asha)
    clock.advance(600)
    fieldwork.arrive(svc, done, asha)
    closing.resolve(svc, done, asha, Outcome.BLANKET_GIVEN, blankets_given=1)
    waiting = report(svc, "report-0002", metres_north=500, elderly=True).case_id

    view = views.board(svc)

    assert [case["case_id"] for case in view["cases"]] == [waiting]
    assert {v["volunteer_id"] for v in view["volunteers"]} == {asha, bilal}
    assert [(pin["case_id"], pin["outcome"]) for pin in view["closed"]] == [(done, "BLANKET_GIVEN")]
    assert view["last_24_hours"] == {
        "closed": 1,
        "resolved": 1,
        "expired": 0,
        "by_outcome": {"BLANKET_GIVEN": 1},
        "median_seconds_to_assign": 30,
        "median_seconds_to_close": 630,
    }


def test_case_detail_carries_the_history_in_order(svc: Services, clock: FakeClock) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    clock.advance(1)
    dispatch.start_round(svc, case_id)
    clock.advance(1)
    dispatch.accept(svc, case_id, asha)

    detail = views.case_detail(svc, case_id)

    assert [event["kind"] for event in detail["history"]] == [
        "CASE_OPENED",
        "ROUND_STARTED",
        "ASSIGNED",
    ]
    assert detail["case"]["assigned_volunteer"] == asha


def test_the_public_status_gives_counts_and_nothing_that_locates_anyone(
    svc: Services, clock: FakeClock
) -> None:
    asha = volunteer_on_duty(svc, "Asha Kumari", metres_north=100)
    volunteer_on_duty(svc, "Bilal", metres_north=3000)
    helped = report(svc, "report-0001").case_id
    dispatch.start_round(svc, helped)
    clock.advance(40)
    dispatch.accept(svc, helped, asha)
    closing.resolve(svc, helped, asha, Outcome.BLANKET_GIVEN, blankets_given=1)
    waiting = report(svc, "report-0002", metres_north=20_000)

    view = views.public_status(svc)

    assert view == {
        "volunteers_on_duty": 2,
        "waiting": 1,
        "reached_last_24_hours": 1,
        "typical_wait_seconds": 40,
    }
    exposed = json.dumps(view)
    for secret in ("lat", "lon", "Asha", asha, helped, waiting.case_id):
        assert secret not in exposed


def test_a_volunteer_who_has_gone_quiet_is_not_counted_as_on_duty(
    svc: Services, clock: FakeClock
) -> None:
    volunteer_on_duty(svc)

    clock.advance(svc.policy.volunteer_fresh_s + 1)

    assert views.public_status(svc)["volunteers_on_duty"] == 0
