"""The heartbeat of a case.

tick(case_id) looks at one case as it is right now and does whatever is due:
starts an offer round, ends one that ran out of time, takes the case back from
a volunteer who went silent, or flags it for a coordinator. It then says how
long to sleep before the next look.

In production a Step Functions execution per case runs the loop
"tick, sleep, tick, sleep" until the case is closed. Nothing is carried from
one tick to the next. Each tick reads the truth from the table, so a tick that
arrives late, twice, or after something else already acted simply finds
nothing to do.
"""

from __future__ import annotations

from dataclasses import dataclass

from alaav.domain.models import Case, CaseStatus
from alaav.engine import closing, dispatch, fieldwork
from alaav.engine.locking import retry_on_conflict
from alaav.engine.lookup import require_case, require_volunteer
from alaav.engine.services import Services
from alaav.store import cases

# After acting, a tick looks again right away, because one action usually
# enables the next (a round ends, so a new one can start). This bounds that.
_MAX_STEPS_PER_TICK = 4


@dataclass(frozen=True)
class TickResult:
    done: bool  # the case is closed; stop ticking
    wait_seconds: int  # otherwise, look again after this long


def tick(svc: Services, case_id: str) -> TickResult:
    for _ in range(_MAX_STEPS_PER_TICK):
        case = cases.load(svc.table, case_id)
        if case is None or not case.is_active:
            return TickResult(done=True, wait_seconds=0)

        wait = _step(svc, case)
        if wait is not None:
            return TickResult(done=False, wait_seconds=max(wait, 1))
    return TickResult(done=False, wait_seconds=1)


def _step(svc: Services, case: Case) -> int | None:
    """Do what is due for this case. Return seconds to sleep, or None to look again now."""
    now = svc.clock.now()
    policy = svc.policy
    waiting = case.status in (CaseStatus.OPEN, CaseStatus.OFFERED)

    if waiting and now - case.opened_at > policy.max_case_age_s:
        closing.expire(svc, case.case_id)
        return None

    if case.status is CaseStatus.OPEN:
        if dispatch.start_round(svc, case.case_id):
            return None
        # Nobody in range. Tell the coordinators once it has been a while, and
        # look again, less often the longer it goes on.
        waited = now - case.opened_at
        if waited > policy.attention_after_waiting_s:
            _flag(svc, case.case_id, "NO_VOLUNTEER_IN_RANGE")
        backoff = policy.open_retry_s * (1 + waited // 300)
        return min(backoff, policy.open_retry_max_s)

    if case.status is CaseStatus.OFFERED:
        assert case.round_expires_at is not None
        if now >= case.round_expires_at:
            dispatch.end_round(svc, case.case_id, case.offer_round)
            return None
        return case.round_expires_at - now

    if case.status is CaseStatus.ASSIGNED:
        assert case.assigned_volunteer is not None and case.assigned_at is not None
        volunteer = require_volunteer(svc, case.assigned_volunteer)
        last_contact = max(volunteer.last_seen or 0, case.assigned_at)
        silent_for = now - last_contact
        if silent_for > policy.silence_limit_s:
            fieldwork.drop_silent_volunteer(svc, case.case_id, case.assigned_volunteer)
            return None
        if now - case.assigned_at > policy.attention_after_travelling_s:
            _flag(svc, case.case_id, "SLOW_TO_ARRIVE")
        until_silence_limit = policy.silence_limit_s - silent_for + 1
        return min(policy.watch_interval_s, until_silence_limit)

    # ON_SCENE. We never take a case from a volunteer who is with the person;
    # we only tell a coordinator if it has been a long time.
    assert case.arrived_at is not None
    if now - case.arrived_at > policy.attention_after_on_scene_s:
        _flag(svc, case.case_id, "LONG_ON_SCENE")
    return policy.watch_interval_s


def _flag(svc: Services, case_id: str, why: str) -> None:
    """Mark the case for a coordinator's attention, once."""

    def change() -> None:
        case = require_case(svc, case_id)
        if case.needs_attention or not case.is_active:
            return
        case.needs_attention = True
        svc.table.commit(
            [cases.save(case), cases.event(case, svc.clock.now(), "NEEDS_ATTENTION", why=why)]
        )

    retry_on_conflict(svc, change)
