"""The tick: what the workflow does each time it wakes up for a case."""

from __future__ import annotations

from alaav.domain.models import CaseStatus, Outcome, VolunteerStatus
from alaav.engine import closing, dispatch, fieldwork, reconcile
from alaav.engine.services import Services
from alaav.store import cases, volunteers
from sim import invariants
from support import BASE_LON, FakeClock, case_of, north, report, volunteer_on_duty


def test_the_first_tick_starts_a_round_and_sleeps_until_it_ends(svc: Services) -> None:
    volunteer_on_duty(svc)
    case_id = report(svc).case_id

    result = reconcile.tick(svc, case_id)

    assert case_of(svc, case_id).status is CaseStatus.OFFERED
    assert (result.done, result.wait_seconds) == (False, 60)


def test_with_nobody_in_range_it_looks_again_soon(svc: Services) -> None:
    case_id = report(svc).case_id

    result = reconcile.tick(svc, case_id)

    assert case_of(svc, case_id).status is CaseStatus.OPEN
    assert (result.done, result.wait_seconds) == (False, svc.policy.open_retry_s)


def test_an_unanswered_round_rolls_into_a_wider_one(svc: Services, clock: FakeClock) -> None:
    near = volunteer_on_duty(svc, "Near", metres_north=100)
    far = volunteer_on_duty(svc, "Far", metres_north=2000)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)
    assert case_of(svc, case_id).offered_to == [near]

    clock.advance(61)
    for volunteer_id in (near, far):  # their phones are still checking in
        fieldwork.ping(svc, volunteer_id, north(100 if volunteer_id == near else 2000), BASE_LON)
    result = reconcile.tick(svc, case_id)

    case = case_of(svc, case_id)
    assert case.offer_round == 2
    assert case.offered_to == [near, far]
    assert result.wait_seconds == 60


def test_a_tick_before_the_round_ends_only_waits(svc: Services, clock: FakeClock) -> None:
    volunteer_on_duty(svc)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)

    clock.advance(20)
    result = reconcile.tick(svc, case_id)

    assert case_of(svc, case_id).offer_round == 1
    assert result.wait_seconds == 40


def test_a_repeated_tick_does_nothing_new(svc: Services) -> None:
    volunteer_on_duty(svc)
    case_id = report(svc).case_id

    reconcile.tick(svc, case_id)
    history_after_one = cases.events(svc.table, case_id)
    reconcile.tick(svc, case_id)
    reconcile.tick(svc, case_id)

    assert cases.events(svc.table, case_id) == history_after_one


def test_a_volunteer_who_keeps_pinging_keeps_the_case(svc: Services, clock: FakeClock) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)
    dispatch.accept(svc, case_id, asha)

    for _ in range(30):  # half an hour on the road, pinging every minute
        clock.advance(60)
        fieldwork.ping(svc, asha, north(50), BASE_LON)
        reconcile.tick(svc, case_id)

    assert case_of(svc, case_id).assigned_volunteer == asha


def test_a_silent_volunteer_loses_the_case_and_it_goes_to_someone_else(
    svc: Services, clock: FakeClock
) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=1500)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)
    dispatch.accept(svc, case_id, asha)

    clock.advance(svc.policy.silence_limit_s + 1)  # Asha's phone has died
    fieldwork.ping(svc, bilal, north(1500), BASE_LON)
    reconcile.tick(svc, case_id)

    case = case_of(svc, case_id)
    assert case.status is CaseStatus.OFFERED
    assert case.offered_to == [bilal]
    dropped = volunteers.load(svc.table, asha)
    assert dropped is not None
    assert (dropped.status, dropped.current_case) == (VolunteerStatus.OFF_DUTY, None)
    assert invariants.check(svc.table) == []


def test_the_watch_wakes_up_in_time_to_catch_silence(svc: Services, clock: FakeClock) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)
    dispatch.accept(svc, case_id, asha)

    clock.advance(svc.policy.silence_limit_s - 10)
    result = reconcile.tick(svc, case_id)

    assert result.wait_seconds == 11  # just past the limit, not a whole minute later


def test_a_case_nobody_can_reach_is_flagged_for_a_coordinator(
    svc: Services, clock: FakeClock
) -> None:
    case_id = report(svc).case_id

    clock.advance(svc.policy.attention_after_waiting_s + 1)
    reconcile.tick(svc, case_id)

    assert case_of(svc, case_id).needs_attention
    flags = [e for e in cases.events(svc.table, case_id) if e["kind"] == "NEEDS_ATTENTION"]
    assert len(flags) == 1


def test_an_on_scene_case_is_never_taken_away(svc: Services, clock: FakeClock) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)
    dispatch.accept(svc, case_id, asha)
    fieldwork.arrive(svc, case_id, asha)

    clock.advance(2 * 3600)  # two hours with the phone in a pocket
    reconcile.tick(svc, case_id)

    case = case_of(svc, case_id)
    assert case.status is CaseStatus.ON_SCENE
    assert case.assigned_volunteer == asha
    assert case.needs_attention  # but a coordinator is told


def test_an_unassigned_case_expires_when_the_night_is_over(svc: Services, clock: FakeClock) -> None:
    case_id = report(svc).case_id

    clock.advance(svc.policy.max_case_age_s + 1)
    result = reconcile.tick(svc, case_id)

    assert result.done
    assert case_of(svc, case_id).status is CaseStatus.EXPIRED
    assert invariants.check(svc.table) == []


def test_ticking_stops_once_a_case_is_closed(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    reconcile.tick(svc, case_id)
    dispatch.accept(svc, case_id, asha)
    closing.resolve(svc, case_id, asha, Outcome.DECLINED_HELP)

    assert reconcile.tick(svc, case_id).done


def test_a_tick_for_an_unknown_case_just_stops(svc: Services) -> None:
    assert reconcile.tick(svc, "case-that-never-was").done
