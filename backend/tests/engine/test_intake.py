from __future__ import annotations

from dataclasses import replace

from alaav.domain.models import CaseStatus, Outcome
from alaav.engine import closing, dispatch
from alaav.engine.services import Services
from alaav.store import cases
from support import FakeClock, FixedWeather, case_of, items_of, report, volunteer_on_duty


def test_a_report_opens_a_case(svc: Services) -> None:
    receipt = report(svc)

    case = cases.load(svc.table, receipt.case_id)
    assert case is not None
    assert case.status is CaseStatus.OPEN
    assert case.report_count == 1
    assert not receipt.merged
    assert receipt.tracking_token == case.tracking_token


def test_the_same_report_sent_twice_is_recorded_once(svc: Services) -> None:
    first = report(svc, "same-key-0001")
    again = report(svc, "same-key-0001")

    assert again == first
    assert case_of(svc, first.case_id).report_count == 1
    assert len(items_of(svc, "case")) == 1


def test_a_second_person_reporting_the_same_spot_joins_the_case(svc: Services) -> None:
    first = report(svc, "passer-by-01")
    second = report(svc, "passer-by-02", metres_north=15)

    assert second.case_id == first.case_id
    assert second.merged
    assert case_of(svc, first.case_id).report_count == 2


def test_a_report_far_away_opens_its_own_case(svc: Services) -> None:
    first = report(svc, "passer-by-01")
    elsewhere = report(svc, "passer-by-02", metres_north=600)

    assert elsewhere.case_id != first.case_id
    assert not elsewhere.merged


def test_a_later_report_that_says_more_raises_the_priority(svc: Services) -> None:
    first = report(svc, "passer-by-01")
    before = cases.load(svc.table, first.case_id)
    assert before is not None

    report(svc, "passer-by-02", metres_north=5, unresponsive=True, people_count=2)

    after = cases.load(svc.table, first.case_id)
    assert after is not None
    assert after.unresponsive and after.people_count == 2
    assert after.priority > before.priority
    assert after.priority_band == "URGENT"
    assert "unresponsive" in after.priority_reasons


def test_once_a_case_is_closed_the_spot_can_be_reported_again(svc: Services) -> None:
    volunteer = volunteer_on_duty(svc)
    first = report(svc, "evening-report")
    dispatch.start_round(svc, first.case_id)
    dispatch.accept(svc, first.case_id, volunteer)
    closing.resolve(svc, first.case_id, volunteer, Outcome.BLANKET_GIVEN, blankets_given=1)

    later = report(svc, "midnight-report")

    assert later.case_id != first.case_id
    assert not later.merged


def test_a_report_still_goes_through_when_weather_is_unavailable(
    svc: Services, clock: FakeClock
) -> None:
    no_weather = replace(svc, weather=FixedWeather(None))

    receipt = report(no_weather, elderly=True)

    case = cases.load(svc.table, receipt.case_id)
    assert case is not None
    assert case.feels_like_c is None
    assert case.priority_reasons == {"elderly": 15}
