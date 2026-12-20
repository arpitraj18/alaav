"""Every way a case ends goes through close_case, so the same clean-up always happens:
the final state is recorded, the map cell is freed for a future case, any
outstanding offers are withdrawn, and the volunteer is free again.
"""

from __future__ import annotations

from alaav.domain.models import Case, CaseStatus, Outcome, VolunteerStatus
from alaav.engine.errors import InvalidInput, NotAllowed
from alaav.engine.locking import retry_on_conflict
from alaav.engine.lookup import require_case, require_volunteer
from alaav.engine.services import Services
from alaav.store import cases, volunteers
from alaav.store.table import Write

_HOLDING = (CaseStatus.ASSIGNED, CaseStatus.ON_SCENE)


def resolve(
    svc: Services,
    case_id: str,
    volunteer_id: str,
    outcome: Outcome,
    blankets_given: int = 0,
    note: str = "",
) -> Case:
    """The assigned volunteer closes the case and says what happened."""
    return retry_on_conflict(
        svc,
        lambda: _close(
            svc,
            case_id,
            CaseStatus.RESOLVED,
            kind="RESOLVED",
            by_volunteer=volunteer_id,
            outcome=outcome,
            blankets_given=blankets_given,
            note=note,
        ),
    )


def cancel(svc: Services, case_id: str, reason: str) -> Case:
    """A coordinator closes the case, whatever state it is in."""
    return retry_on_conflict(
        svc, lambda: _close(svc, case_id, CaseStatus.CANCELLED, kind="CANCELLED", note=reason)
    )


def expire(svc: Services, case_id: str) -> Case:
    """Nobody could be reached and the case is too old to keep trying."""
    return retry_on_conflict(svc, lambda: _close(svc, case_id, CaseStatus.EXPIRED, kind="EXPIRED"))


def _close(
    svc: Services,
    case_id: str,
    final_status: CaseStatus,
    *,
    kind: str,
    by_volunteer: str | None = None,
    outcome: Outcome | None = None,
    blankets_given: int = 0,
    note: str = "",
) -> Case:
    case = require_case(svc, case_id)
    if not case.is_active:
        return case  # already closed; closing twice changes nothing
    if by_volunteer is not None and (
        case.assigned_volunteer != by_volunteer or case.status not in _HOLDING
    ):
        raise NotAllowed("This case is not assigned to you.")

    now = svc.clock.now()
    writes: list[Write] = []

    if case.assigned_volunteer:
        volunteer = require_volunteer(svc, case.assigned_volunteer)
        if blankets_given > volunteer.blankets:
            raise InvalidInput(
                f"You have {volunteer.blankets} blankets recorded, not {blankets_given}."
            )
        volunteer.blankets -= blankets_given
        volunteer.status = VolunteerStatus.AVAILABLE
        volunteer.current_case = None
        volunteer.cases_closed += 1
        writes.append(volunteers.save(volunteer))

    writes += [volunteers.withdraw_offer(asked, case_id) for asked in case.offered_to]

    case.status = final_status
    case.outcome = outcome
    case.closed_at = now
    case.offered_to = []
    case.round_expires_at = None
    case.needs_attention = False

    writes += [
        cases.save(case),
        cases.clear_cell_marker(case),
        cases.event(
            case,
            now,
            kind,
            volunteer=by_volunteer,
            outcome=outcome,
            blankets_given=blankets_given,
            note=note,
        ),
    ]
    svc.table.commit(writes)
    return case
