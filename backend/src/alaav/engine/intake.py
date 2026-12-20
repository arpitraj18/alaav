"""A report comes in. It either joins a case that is already open, or opens a new one.

Three things must hold however many reports arrive at once:

- The same report sent twice (a retry on a bad network) is recorded once.
- Five people reporting the same person produce one case, not five.
- A later report that says more than the first one ("he is not responding")
  raises the case's priority.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from alaav.domain import geo
from alaav.domain.models import Case, CaseStatus, NewReport
from alaav.engine.locking import retry_on_conflict
from alaav.engine.lookup import new_id, set_priority
from alaav.engine.services import Services
from alaav.store import cases


@dataclass(frozen=True)
class Receipt:
    case_id: str
    tracking_token: str
    merged: bool  # True if the report joined a case that was already open


def submit_report(svc: Services, report: NewReport) -> Receipt:
    return retry_on_conflict(svc, lambda: _submit(svc, report))


def _submit(svc: Services, report: NewReport) -> Receipt:
    earlier = cases.find_report(svc.table, report.realm, report.client_key)
    if earlier:
        return Receipt(earlier["case_id"], earlier["tracking_token"], earlier["merged"])

    existing = _case_to_join(svc, report)
    if existing:
        return _join(svc, existing, report)
    return _open(svc, report)


def _case_to_join(svc: Services, report: NewReport) -> Case | None:
    """An active case in the same map cell, or one just across a cell edge."""
    nearby = cases.active_near(svc.table, report.realm, report.lat, report.lon)
    cell = geo.geohash(report.lat, report.lon, geo.CASE_CELL)

    in_same_cell = [case for case in nearby if case.cell == cell]
    if in_same_cell:
        return in_same_cell[0]

    close_by = [
        (distance, case)
        for case in nearby
        if (distance := geo.distance_m(report.lat, report.lon, case.lat, case.lon))
        <= svc.policy.merge_radius_m
    ]
    return min(close_by, key=lambda pair: pair[0])[1] if close_by else None


def _join(svc: Services, case: Case, report: NewReport) -> Receipt:
    now = svc.clock.now()
    receipt = cases.report_receipt(report, case, now, merged=True)
    history = cases.event(case, now, "REPORT_MERGED", reports=case.report_count + 1)

    says_more = (
        (report.unresponsive and not case.unresponsive)
        or (report.child and not case.child)
        or (report.elderly and not case.elderly)
        or report.people_count > case.people_count
    )
    if says_more:
        case.report_count += 1
        case.unresponsive = case.unresponsive or report.unresponsive
        case.child = case.child or report.child
        case.elderly = case.elderly or report.elderly
        case.people_count = max(case.people_count, report.people_count)
        set_priority(case, now)
        svc.table.commit([receipt, cases.save(case), history])
    else:
        # The usual duplicate. Only the count changes, and counting does not
        # need the version lock, so a burst of these cannot starve each other.
        svc.table.commit([receipt, cases.count_report(case), history])

    return Receipt(case.case_id, case.tracking_token, merged=True)


def _open(svc: Services, report: NewReport) -> Receipt:
    now = svc.clock.now()
    case = Case(
        case_id=new_id("case"),
        realm=report.realm,
        lat=report.lat,
        lon=report.lon,
        cell=geo.geohash(report.lat, report.lon, geo.CASE_CELL),
        status=CaseStatus.OPEN,
        opened_at=now,
        tracking_token=secrets.token_urlsafe(16),
        people_count=report.people_count,
        unresponsive=report.unresponsive,
        child=report.child,
        elderly=report.elderly,
        note=report.note,
        feels_like_c=svc.weather.feels_like_c(report.lat, report.lon),
    )
    set_priority(case, now)

    # If another report claims the same cell or the same key a moment before
    # us, the whole transaction is refused. retry_on_conflict then runs
    # _submit again, which finds the other case and joins it.
    svc.table.commit(
        [
            cases.insert(case),
            cases.cell_marker(case),
            cases.tracking_pointer(case),
            cases.report_receipt(report, case, now, merged=False),
            cases.event(case, now, "CASE_OPENED", priority=case.priority, band=case.priority_band),
        ]
    )
    return Receipt(case.case_id, case.tracking_token, merged=False)
