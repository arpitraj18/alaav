from __future__ import annotations

import pytest

from alaav.domain.models import CaseStatus, VolunteerStatus
from alaav.engine import dispatch, fieldwork
from alaav.engine.errors import AlreadyTaken, NotAllowed, VolunteerBusy
from alaav.engine.services import Services
from alaav.store import cases, volunteers
from support import FakeClock, case_of, report, volunteer_of, volunteer_on_duty

# -- offering ------------------------------------------------------------------------


def test_round_one_goes_to_the_three_nearest_within_a_kilometre(svc: Services) -> None:
    far = volunteer_on_duty(svc, "Far", metres_north=900)
    near = volunteer_on_duty(svc, "Near", metres_north=100)
    middle = volunteer_on_duty(svc, "Middle", metres_north=500)
    fourth = volunteer_on_duty(svc, "Fourth", metres_north=950)
    outside = volunteer_on_duty(svc, "Outside", metres_north=1500)
    case_id = report(svc).case_id

    assert dispatch.start_round(svc, case_id)

    case = case_of(svc, case_id)
    assert case.status is CaseStatus.OFFERED
    assert case.offer_round == 1
    assert case.offered_to == [near, middle, far]
    assert [o.case_id for o in volunteers.inbox(svc.table, near)] == [case_id]
    assert volunteers.inbox(svc.table, fourth) == []
    assert volunteers.inbox(svc.table, outside) == []


def test_with_nobody_in_range_the_case_stays_open(svc: Services) -> None:
    case_id = report(svc).case_id

    assert not dispatch.start_round(svc, case_id)
    assert case_of(svc, case_id).status is CaseStatus.OPEN


def test_an_empty_inner_circle_is_skipped(svc: Services) -> None:
    only_one = volunteer_on_duty(svc, metres_north=2000)
    case_id = report(svc).case_id

    assert dispatch.start_round(svc, case_id)

    case = case_of(svc, case_id)
    assert case.offer_round == 2  # went straight to the 2.5 km round
    assert case.offered_to == [only_one]


def test_a_volunteer_who_has_gone_quiet_is_not_asked(svc: Services, clock: FakeClock) -> None:
    volunteer_on_duty(svc, "Quiet")
    clock.advance(svc.policy.volunteer_fresh_s + 1)
    case_id = report(svc).case_id

    assert not dispatch.start_round(svc, case_id)


def test_an_urgent_case_is_offered_to_more_people(svc: Services) -> None:
    for number in range(6):
        volunteer_on_duty(svc, f"V{number}", metres_north=100 + number * 50)
    case_id = report(svc, unresponsive=True).case_id

    dispatch.start_round(svc, case_id)

    assert len(case_of(svc, case_id).offered_to) == 3 + svc.policy.urgent_extra_fan_out


# -- accepting -----------------------------------------------------------------------


def test_accepting_gives_the_case_to_one_volunteer_and_clears_other_offers(svc: Services) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=200)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    dispatch.accept(svc, case_id, asha)

    case = case_of(svc, case_id)
    assert case.status is CaseStatus.ASSIGNED
    assert case.assigned_volunteer == asha
    assert case.offered_to == []
    assert volunteer_of(svc, asha).status is VolunteerStatus.BUSY
    assert volunteer_of(svc, asha).current_case == case_id
    assert volunteers.inbox(svc.table, bilal) == []
    assert volunteer_of(svc, bilal).status is VolunteerStatus.AVAILABLE


def test_the_second_volunteer_to_accept_is_told_it_is_taken(svc: Services) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=200)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)
    dispatch.accept(svc, case_id, asha)

    with pytest.raises(AlreadyTaken):
        dispatch.accept(svc, case_id, bilal)

    assert case_of(svc, case_id).assigned_volunteer == asha
    assert volunteer_of(svc, bilal).status is VolunteerStatus.AVAILABLE


def test_accepting_twice_is_the_same_as_accepting_once(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    dispatch.accept(svc, case_id, asha)
    dispatch.accept(svc, case_id, asha)  # the app retried on a bad connection

    assert case_of(svc, case_id).assigned_volunteer == asha
    assigned = [e for e in cases.events(svc.table, case_id) if e["kind"] == "ASSIGNED"]
    assert len(assigned) == 1


def test_a_volunteer_cannot_hold_two_cases(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    first = report(svc, "report-0001").case_id
    second = report(svc, "report-0002", metres_north=500).case_id
    dispatch.start_round(svc, first)
    dispatch.start_round(svc, second)
    dispatch.accept(svc, first, asha)

    with pytest.raises(VolunteerBusy):
        dispatch.accept(svc, second, asha)

    assert case_of(svc, second).status is CaseStatus.OFFERED


def test_only_someone_who_was_asked_can_accept(svc: Services) -> None:
    volunteer_on_duty(svc, "Asked", metres_north=100)
    not_asked = volunteer_on_duty(svc, "Not asked", metres_north=3000)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    with pytest.raises(AlreadyTaken):
        dispatch.accept(svc, case_id, not_asked)


def test_an_off_duty_volunteer_cannot_accept(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)
    fieldwork.go_off_duty(svc, asha)

    with pytest.raises(NotAllowed):
        dispatch.accept(svc, case_id, asha)


# -- declining and timing out --------------------------------------------------------


def test_when_everyone_declines_the_next_round_starts_at_once(svc: Services) -> None:
    near = volunteer_on_duty(svc, "Near", metres_north=100)
    further = volunteer_on_duty(svc, "Further", metres_north=2000)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)
    assert case_of(svc, case_id).offered_to == [near]

    dispatch.decline(svc, case_id, near)

    case = case_of(svc, case_id)
    assert case.status is CaseStatus.OFFERED
    assert case.offer_round == 2
    assert case.offered_to == [further]  # the one who declined is not asked again
    assert volunteers.inbox(svc.table, near) == []


def test_one_decline_among_several_leaves_the_round_running(svc: Services) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=200)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    dispatch.decline(svc, case_id, asha)

    case = case_of(svc, case_id)
    assert case.status is CaseStatus.OFFERED
    assert case.offer_round == 1
    assert case.offered_to == [bilal]


def test_ending_a_round_reopens_the_case_and_withdraws_the_offers(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    assert dispatch.end_round(svc, case_id, round_number=1)

    assert case_of(svc, case_id).status is CaseStatus.OPEN
    assert volunteers.inbox(svc.table, asha) == []


def test_a_timer_for_an_old_round_does_nothing(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)
    dispatch.accept(svc, case_id, asha)

    assert not dispatch.end_round(svc, case_id, round_number=1)
    assert case_of(svc, case_id).status is CaseStatus.ASSIGNED


def test_waiting_cases_are_offered_most_urgent_first(svc: Services) -> None:
    routine = report(svc, "report-0001").case_id
    urgent = report(svc, "report-0002", metres_north=400, unresponsive=True).case_id
    asha = volunteer_on_duty(svc, metres_north=200)

    assert dispatch.offer_waiting_cases(svc) == 2

    offers = volunteers.inbox(svc.table, asha)
    assert {o.case_id for o in offers} == {routine, urgent}
    assert max(offers, key=lambda o: o.priority).case_id == urgent
