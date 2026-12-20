"""What each kind of person is allowed to see. Read-only.

A reporter sees progress but never a location or a full name. A volunteer sees
where to go. A coordinator sees everything.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from statistics import median
from typing import Any

from alaav.domain import geo
from alaav.domain.models import (
    ACTIVE_STATUSES,
    Case,
    CaseStatus,
    Outcome,
    Volunteer,
    VolunteerStatus,
)
from alaav.engine.errors import NotFound
from alaav.engine.lookup import require_case, require_volunteer
from alaav.engine.services import Services
from alaav.store import cases, volunteers

_DAY_S = 24 * 3600
_RECENT_CLOSED_LIMIT = 200


def tracking(svc: Services, token: str) -> dict[str, Any]:
    """For the person who made the report."""
    case = cases.find_by_tracking(svc.table, token)
    if case is None:
        raise NotFound("No report matches this link.")

    view: dict[str, Any] = {
        "status": case.status,
        "outcome": case.outcome,
        "report_count": case.report_count,
        "opened_at": case.opened_at,
        "assigned_at": case.assigned_at,
        "arrived_at": case.arrived_at,
        "closed_at": case.closed_at,
        "volunteer": None,
    }
    if case.is_active and case.assigned_volunteer:
        volunteer = volunteers.load(svc.table, case.assigned_volunteer)
        if volunteer:
            view["volunteer"] = {
                "first_name": volunteer.name.split()[0],
                "distance_m": _rough_distance(case, volunteer),
            }
    return view


def inbox(svc: Services, volunteer_id: str) -> dict[str, Any]:
    """For a volunteer: who they are, the case they hold, and any offers waiting."""
    volunteer = require_volunteer(svc, volunteer_id)
    view: dict[str, Any] = {"me": _volunteer(volunteer), "current_case": None, "offers": []}

    if volunteer.status is VolunteerStatus.BUSY and volunteer.current_case:
        case = cases.load(svc.table, volunteer.current_case)
        view["current_case"] = _case(case) if case else None
    elif volunteer.status is VolunteerStatus.AVAILABLE:
        now = svc.clock.now()
        waiting = [o for o in volunteers.inbox(svc.table, volunteer_id) if o.expires_at > now]
        waiting.sort(key=lambda offer: (-offer.priority, offer.distance_m))
        view["offers"] = [asdict(offer) for offer in waiting]
    return view


def board(svc: Services, realm: str = "live") -> dict[str, Any]:
    """For coordinators: every active case, everyone on duty, and the last day's results."""
    active: list[Case] = []
    for status in ACTIVE_STATUSES:
        active += cases.with_status(svc.table, realm, status)
    active.sort(key=lambda case: (-case.priority, case.opened_at))

    closed = _closed_in_last_day(svc, realm)
    return {
        "cases": [_case(case) for case in active],
        "volunteers": [_volunteer(v) for v in volunteers.on_duty(svc.table, realm)],
        "closed": [_closed_pin(case) for case in closed],
        "last_24_hours": _results(closed),
    }


def public_status(svc: Services, realm: str = "live") -> dict[str, Any]:
    """For anyone, before they report: is someone out there tonight?

    Counts only. Nothing here can locate a person or name a volunteer.
    """
    now = svc.clock.now()
    reachable = [
        volunteer
        for volunteer in volunteers.on_duty(svc.table, realm)
        if volunteer.status is VolunteerStatus.BUSY
        or (volunteer.last_seen and now - volunteer.last_seen <= svc.policy.volunteer_fresh_s)
    ]
    waiting = sum(
        len(cases.with_status(svc.table, realm, status))
        for status in (CaseStatus.OPEN, CaseStatus.OFFERED)
    )
    results = _results(_closed_in_last_day(svc, realm))
    not_reached = {Outcome.NOT_FOUND, Outcome.DUPLICATE}
    return {
        "volunteers_on_duty": len(reachable),
        "waiting": waiting,
        "reached_last_24_hours": sum(
            count for outcome, count in results["by_outcome"].items() if outcome not in not_reached
        ),
        "typical_wait_seconds": results["median_seconds_to_assign"],
    }


def case_detail(svc: Services, case_id: str) -> dict[str, Any]:
    case = require_case(svc, case_id)
    history = [
        {"at": row["at"], "kind": row["kind"], "detail": row.get("detail", {})}
        for row in cases.events(svc.table, case_id)
    ]
    return {"case": _case(case), "history": history}


def _closed_in_last_day(svc: Services, realm: str) -> list[Case]:
    since = svc.clock.now() - _DAY_S
    closed: list[Case] = []
    for status in (CaseStatus.RESOLVED, CaseStatus.EXPIRED, CaseStatus.CANCELLED):
        recent = cases.with_status(
            svc.table, realm, status, newest_first=True, limit=_RECENT_CLOSED_LIMIT
        )
        closed += [case for case in recent if case.closed_at and case.closed_at >= since]
    return closed


# -- shapes ----------------------------------------------------------------------


def _case(case: Case) -> dict[str, Any]:
    view = asdict(case)
    del view["tracking_token"]  # only the reporter holds this
    del view["version"]
    return view


def _closed_pin(case: Case) -> dict[str, Any]:
    """Just enough to draw a closed case on the coordinators' map."""
    return {
        "case_id": case.case_id,
        "lat": case.lat,
        "lon": case.lon,
        "status": case.status,
        "outcome": case.outcome,
        "closed_at": case.closed_at,
    }


def _volunteer(volunteer: Volunteer) -> dict[str, Any]:
    view = asdict(volunteer)
    del view["version"]
    return view


def _rough_distance(case: Case, volunteer: Volunteer) -> int | None:
    """Distance to the nearest 100 m. Enough to reassure, too coarse to locate anyone."""
    if volunteer.lat is None or volunteer.lon is None:
        return None
    exact = geo.distance_m(case.lat, case.lon, volunteer.lat, volunteer.lon)
    return int(round(exact, -2))


def _results(closed: list[Case]) -> dict[str, Any]:
    resolved = [case for case in closed if case.status is CaseStatus.RESOLVED]
    to_assign = [c.assigned_at - c.opened_at for c in resolved if c.assigned_at]
    to_close = [c.closed_at - c.opened_at for c in resolved if c.closed_at]
    return {
        "closed": len(closed),
        "resolved": len(resolved),
        "expired": sum(case.status is CaseStatus.EXPIRED for case in closed),
        "by_outcome": dict(Counter(case.outcome for case in resolved if case.outcome)),
        "median_seconds_to_assign": median(to_assign) if to_assign else None,
        "median_seconds_to_close": median(to_close) if to_close else None,
    }
