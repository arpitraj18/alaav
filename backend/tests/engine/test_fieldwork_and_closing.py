from __future__ import annotations

import pytest

from alaav.domain.models import CaseStatus, Outcome, VolunteerStatus
from alaav.engine import closing, dispatch, fieldwork
from alaav.engine.errors import InvalidInput, NotAllowed
from alaav.engine.services import Services
from alaav.store import cases, keys, volunteers
from support import case_of, report, volunteer_of, volunteer_on_duty


def assigned_case(svc: Services, volunteer_id: str, key: str = "report-0001") -> str:
    case_id = report(svc, key).case_id
    dispatch.start_round(svc, case_id)
    dispatch.accept(svc, case_id, volunteer_id)
    return case_id


def test_arriving_marks_the_case_on_scene(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = assigned_case(svc, asha)

    case = fieldwork.arrive(svc, case_id, asha)

    assert case.status is CaseStatus.ON_SCENE
    assert case.arrived_at == svc.clock.now()


def test_resolving_records_the_outcome_and_frees_everything(svc: Services) -> None:
    asha = volunteer_on_duty(svc, blankets=5)
    case_id = assigned_case(svc, asha)
    fieldwork.arrive(svc, case_id, asha)

    closing.resolve(svc, case_id, asha, Outcome.BLANKET_GIVEN, blankets_given=2)

    case = cases.load(svc.table, case_id)
    volunteer = volunteers.load(svc.table, asha)
    assert case is not None and volunteer is not None
    assert (case.status, case.outcome) == (CaseStatus.RESOLVED, Outcome.BLANKET_GIVEN)
    assert case.closed_at == svc.clock.now()
    assert (volunteer.status, volunteer.current_case) == (VolunteerStatus.AVAILABLE, None)
    assert volunteer.blankets == 3
    assert volunteer.cases_closed == 1
    assert svc.table.get(keys.cell_marker(case.realm, case.cell)) is None


def test_resolving_twice_changes_nothing_the_second_time(svc: Services) -> None:
    asha = volunteer_on_duty(svc, blankets=5)
    case_id = assigned_case(svc, asha)

    closing.resolve(svc, case_id, asha, Outcome.BLANKET_GIVEN, blankets_given=1)
    closing.resolve(svc, case_id, asha, Outcome.BLANKET_GIVEN, blankets_given=1)

    assert volunteer_of(svc, asha).blankets == 4


def test_cannot_give_more_blankets_than_carried(svc: Services) -> None:
    asha = volunteer_on_duty(svc, blankets=1)
    case_id = assigned_case(svc, asha)

    with pytest.raises(InvalidInput):
        closing.resolve(svc, case_id, asha, Outcome.BLANKET_GIVEN, blankets_given=2)

    assert case_of(svc, case_id).status is CaseStatus.ASSIGNED
    assert volunteer_of(svc, asha).blankets == 1


def test_only_the_assigned_volunteer_can_act_on_a_case(svc: Services) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=200)
    case_id = assigned_case(svc, asha)

    with pytest.raises(NotAllowed):
        fieldwork.arrive(svc, case_id, bilal)
    with pytest.raises(NotAllowed):
        closing.resolve(svc, case_id, bilal, Outcome.NOT_FOUND)


def test_handing_a_case_back_reopens_it_for_someone_else(svc: Services) -> None:
    asha = volunteer_on_duty(svc, "Asha", metres_north=100)
    bilal = volunteer_on_duty(svc, "Bilal", metres_north=200)
    case_id = assigned_case(svc, asha)

    assert fieldwork.hand_back(svc, case_id, asha, "puncture")
    dispatch.start_round(svc, case_id)

    case = cases.load(svc.table, case_id)
    assert case is not None
    assert case.status is CaseStatus.OFFERED
    assert case.offered_to == [bilal]  # not offered straight back to Asha
    assert volunteer_of(svc, asha).status is VolunteerStatus.AVAILABLE


def test_cannot_go_off_duty_while_holding_a_case(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    assigned_case(svc, asha)

    with pytest.raises(NotAllowed):
        fieldwork.go_off_duty(svc, asha)


def test_a_coordinator_can_cancel_a_case_that_is_on_offer(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = report(svc).case_id
    dispatch.start_round(svc, case_id)

    closing.cancel(svc, case_id, "reported by mistake")

    assert case_of(svc, case_id).status is CaseStatus.CANCELLED
    assert volunteers.inbox(svc.table, asha) == []


def test_cancelling_an_assigned_case_frees_the_volunteer(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = assigned_case(svc, asha)

    closing.cancel(svc, case_id, "duplicate of another case")

    volunteer = volunteers.load(svc.table, asha)
    assert volunteer is not None
    assert (volunteer.status, volunteer.current_case) == (VolunteerStatus.AVAILABLE, None)


def test_every_change_is_written_to_the_case_history(svc: Services) -> None:
    asha = volunteer_on_duty(svc)
    case_id = assigned_case(svc, asha)
    fieldwork.arrive(svc, case_id, asha)
    closing.resolve(svc, case_id, asha, Outcome.MOVED_TO_SHELTER)

    kinds = [event["kind"] for event in cases.events(svc.table, case_id)]

    assert sorted(kinds) == sorted(
        ["CASE_OPENED", "ROUND_STARTED", "ASSIGNED", "ARRIVED", "RESOLVED"]
    )
