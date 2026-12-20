"""Many callers at the same instant.

These run real threads against the in-memory table. Each DynamoDB call is
atomic (see OneCallAtATime in support.py), and threads interleave between
calls, which is where a read-then-write race would show up if the conditional
writes did not prevent it.

The same scenarios run against real DynamoDB from POST /sandbox/storm.
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from alaav.domain.models import NewReport, Outcome, VolunteerStatus
from alaav.engine import closing, dispatch, intake
from alaav.engine.errors import AlreadyTaken, VolunteerBusy
from alaav.engine.services import Services
from alaav.sandbox import storm
from alaav.store import cases, volunteers
from sim import invariants
from support import BASE_LON, case_of, items_of, north, report, volunteer_of, volunteer_on_duty

THREADS = 24


def all_at_once(calls: list[Callable[[], str]]) -> list[str]:
    barrier = threading.Barrier(len(calls))

    def released(call: Callable[[], str]) -> str:
        barrier.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(released, calls))


def test_many_people_reporting_one_spot_at_once_open_one_case(svc: Services) -> None:
    def reporting(number: int) -> Callable[[], str]:
        report_ = NewReport(client_key=f"passer-by-{number:04d}", lat=north(0), lon=BASE_LON)
        return lambda: intake.submit_report(svc, report_).case_id

    case_ids = all_at_once([reporting(n) for n in range(THREADS)])

    assert len(set(case_ids)) == 1
    assert len(items_of(svc, "case")) == 1
    assert case_of(svc, case_ids[0]).report_count == THREADS
    assert invariants.check(svc.table) == []


def test_one_report_retried_many_times_at_once_is_counted_once(svc: Services) -> None:
    same = NewReport(client_key="flaky-network-01", lat=north(0), lon=BASE_LON)

    case_ids = all_at_once([lambda: intake.submit_report(svc, same).case_id] * THREADS)

    assert len(set(case_ids)) == 1
    assert case_of(svc, case_ids[0]).report_count == 1
    assert len(items_of(svc, "report")) == 1


def test_many_volunteers_accepting_at_once_exactly_one_gets_the_case(svc: Services) -> None:
    everyone = [volunteer_on_duty(svc, f"V{n}", metres_north=50 + n * 10) for n in range(3)]
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    def accepting(volunteer_id: str) -> Callable[[], str]:
        def call() -> str:
            try:
                dispatch.accept(svc, case_id, volunteer_id)
            except AlreadyTaken:
                return "taken"
            return "accepted"

        return call

    # Each volunteer's phone also fires several retries of the same tap.
    outcomes = all_at_once([accepting(v) for v in everyone for _ in range(8)])

    case = cases.load(svc.table, case_id)
    assert case is not None
    winners = {v for v in everyone if volunteer_of(svc, v).status is VolunteerStatus.BUSY}
    assert winners == {case.assigned_volunteer}
    # The winner's own retries also count as accepted; nobody else's do.
    assert Counter(outcomes)["accepted"] <= 8
    assert Counter(outcomes)["accepted"] >= 1
    assert invariants.check(svc.table) == []


def test_one_volunteer_accepting_two_cases_at_once_gets_one(svc: Services) -> None:
    asha = volunteer_on_duty(svc, metres_north=200)
    first = report(svc, "report-0001").case_id
    second = report(svc, "report-0002", metres_north=400).case_id
    dispatch.start_round(svc, first)
    dispatch.start_round(svc, second)

    def accepting(case_id: str) -> Callable[[], str]:
        def call() -> str:
            try:
                dispatch.accept(svc, case_id, asha)
            except (AlreadyTaken, VolunteerBusy):
                return "refused"
            return "accepted"

        return call

    outcomes = all_at_once([accepting(first), accepting(second)] * 6)

    volunteer = volunteers.load(svc.table, asha)
    assert volunteer is not None
    assert volunteer.current_case in (first, second)
    assert "refused" in outcomes
    assert invariants.check(svc.table) == []


def test_accept_racing_with_the_round_timer(svc: Services) -> None:
    """The volunteer taps accept at the very moment the round runs out.
    Either outcome is fine. Half of each is not."""
    for attempt in range(10):
        # Each attempt happens 10 km from the last, so they cannot see each other.
        here = attempt * 10_000
        asha = volunteer_on_duty(svc, f"Asha {attempt}", metres_north=here + 100)
        case_id = report(svc, f"report-{attempt:04d}", metres_north=here).case_id
        dispatch.start_round(svc, case_id)

        def accept(case_id: str = case_id, asha: str = asha) -> str:
            try:
                dispatch.accept(svc, case_id, asha)
            except AlreadyTaken:
                return "too late"
            return "accepted"

        def timer(case_id: str = case_id) -> str:
            return "expired" if dispatch.end_round(svc, case_id, 1) else "no-op"

        outcomes = all_at_once([accept, timer])

        assert outcomes in (["accepted", "no-op"], ["too late", "expired"])
        assert invariants.check(svc.table) == []
        if outcomes[0] == "accepted":
            closing.resolve(svc, case_id, asha, Outcome.NOT_FOUND)
        else:
            closing.cancel(svc, case_id, "test clean-up")


def test_the_contention_test_passes_and_cleans_up_after_itself(svc: Services) -> None:
    result = storm.run(svc, volunteer_count=12, duplicate_reports=10, retries=8)

    assert result["passed"], result
    assert result["reports"]["cases_created"] == 1
    assert result["accepts"]["accepted"] == 1
    assert result["accepts"]["volunteers_holding_the_case"] == 1
    leftovers = [item for item in svc.table.scan() if item["pk"] != "SANDBOX"]
    assert leftovers == []


def test_the_contention_test_cannot_be_run_back_to_back(svc: Services) -> None:
    now = svc.clock.now()

    assert storm.allow_run(svc.table, now)
    assert not storm.allow_run(svc.table, now + 5)
    assert storm.allow_run(svc.table, now + 60)
