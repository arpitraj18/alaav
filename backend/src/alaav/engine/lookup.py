"""Load a thing or fail with a clear error."""

from __future__ import annotations

import secrets

from alaav.domain import priority
from alaav.domain.models import Case, Volunteer
from alaav.engine.errors import NotFound
from alaav.engine.services import Services
from alaav.store import cases, volunteers


def require_case(svc: Services, case_id: str) -> Case:
    case = cases.load(svc.table, case_id)
    if case is None:
        raise NotFound("No such case.")
    return case


def require_volunteer(svc: Services, volunteer_id: str) -> Volunteer:
    volunteer = volunteers.load(svc.table, volunteer_id)
    if volunteer is None:
        raise NotFound("No such volunteer.")
    return volunteer


def new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(6)}"


def set_priority(case: Case, now: int) -> None:
    """Work out the case's priority again from its current facts."""
    assessed = priority.assess(
        unresponsive=case.unresponsive,
        child=case.child,
        elderly=case.elderly,
        people_count=case.people_count,
        feels_like_c=case.feels_like_c,
        waited_s=max(now - case.opened_at, 0),
    )
    case.priority = assessed.score
    case.priority_band = assessed.band
    case.priority_reasons = assessed.reasons
