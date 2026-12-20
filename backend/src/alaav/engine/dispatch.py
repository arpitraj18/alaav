"""Getting a case to exactly one volunteer.

A case is offered in rounds. Round one goes to a few volunteers close by. If
nobody accepts in time, the next round looks further out and asks more people.
The first volunteer to accept gets the case; everyone else's offer disappears.
"""

from __future__ import annotations

from alaav.domain import geo
from alaav.domain.models import Case, CaseStatus, Offer, Volunteer, VolunteerStatus
from alaav.engine.errors import AlreadyTaken, NotAllowed, VolunteerBusy
from alaav.engine.locking import retry_on_conflict
from alaav.engine.lookup import require_case, require_volunteer, set_priority
from alaav.engine.services import Services
from alaav.store import cases, volunteers
from alaav.store.table import Write

_HOLDING = (CaseStatus.ASSIGNED, CaseStatus.ON_SCENE)
_WAITING_CASES_PER_NUDGE = 20


def offer_waiting_cases(svc: Services, realm: str = "live") -> int:
    """Try to start a round for every case still waiting, most urgent first.

    Called when a volunteer becomes free, so a waiting case does not have to
    wait for its own next tick. Returns how many rounds were started.
    """
    waiting = cases.with_status(svc.table, realm, CaseStatus.OPEN, limit=_WAITING_CASES_PER_NUDGE)
    waiting.sort(key=lambda case: -case.priority)
    return sum(start_round(svc, case.case_id) for case in waiting)


def start_round(svc: Services, case_id: str) -> bool:
    """Offer an OPEN case to the nearest free volunteers.

    Returns False when the case is not OPEN, or nobody is in range even at the
    widest radius. The caller tries again later.
    """
    return retry_on_conflict(svc, lambda: _start_round(svc, case_id))


def _start_round(svc: Services, case_id: str) -> bool:
    case = require_case(svc, case_id)
    if case.status is not CaseStatus.OPEN:
        return False
    now = svc.clock.now()

    # Begin with the next round, but skip ahead if a radius has nobody in it.
    # Waiting a full minute on an empty circle would help no one.
    first = case.offer_round + 1
    last = max(first, len(svc.policy.rounds))
    for number in range(first, last + 1):
        rules = svc.policy.round_number(number)
        chosen = _nearest_free_volunteers(svc, case, rules.radius_m, now)
        if chosen:
            break
    else:
        return False

    wanted = rules.fan_out
    if case.priority_band == "URGENT":
        wanted += svc.policy.urgent_extra_fan_out
    chosen = chosen[:wanted]

    set_priority(case, now)  # waiting counts, so the score may have risen
    case.status = CaseStatus.OFFERED
    case.offer_round = number
    case.offered_to = [volunteer.volunteer_id for _, volunteer in chosen]
    case.round_expires_at = now + rules.timeout_s
    if number > len(svc.policy.rounds):
        case.needs_attention = True  # we have been round the whole ladder once

    writes: list[Write] = [cases.save(case)]
    writes += [
        volunteers.offer(_offer(case, volunteer, round(distance))) for distance, volunteer in chosen
    ]
    writes.append(
        cases.event(
            case,
            now,
            "ROUND_STARTED",
            round=number,
            radius_m=rules.radius_m,
            offered_to=len(chosen),
        )
    )
    svc.table.commit(writes)
    return True


def _nearest_free_volunteers(
    svc: Services, case: Case, radius_m: int, now: int
) -> list[tuple[float, Volunteer]]:
    """Free volunteers inside the radius who have pinged recently, nearest first."""
    in_range: list[tuple[float, Volunteer]] = []
    for volunteer in volunteers.available_near(svc.table, case.realm, case.lat, case.lon):
        if volunteer.volunteer_id in case.declined_by:
            continue
        if volunteer.last_seen is None or now - volunteer.last_seen > svc.policy.volunteer_fresh_s:
            continue
        assert volunteer.lat is not None and volunteer.lon is not None
        distance = geo.distance_m(case.lat, case.lon, volunteer.lat, volunteer.lon)
        if distance <= radius_m:
            in_range.append((distance, volunteer))
    return sorted(in_range, key=lambda pair: pair[0])


def _offer(case: Case, volunteer: Volunteer, distance_m: int) -> Offer:
    assert case.round_expires_at is not None
    return Offer(
        case_id=case.case_id,
        volunteer_id=volunteer.volunteer_id,
        round=case.offer_round,
        expires_at=case.round_expires_at,
        distance_m=distance_m,
        lat=case.lat,
        lon=case.lon,
        priority=case.priority,
        priority_band=case.priority_band,
        people_count=case.people_count,
        unresponsive=case.unresponsive,
        child=case.child,
        elderly=case.elderly,
        note=case.note,
    )


def accept(svc: Services, case_id: str, volunteer_id: str) -> Case:
    """The volunteer takes the case. Exactly one accept per case can succeed."""
    return retry_on_conflict(svc, lambda: _accept(svc, case_id, volunteer_id))


def _accept(svc: Services, case_id: str, volunteer_id: str) -> Case:
    case = require_case(svc, case_id)
    volunteer = require_volunteer(svc, volunteer_id)

    # A repeat of an accept that already worked. Either record can show it:
    # the two reads above are not one snapshot, so one may be a moment newer.
    if case.assigned_volunteer == volunteer_id and case.status in _HOLDING:
        return case
    if volunteer.current_case == case_id:
        return require_case(svc, case_id)
    if volunteer.status is VolunteerStatus.BUSY:
        raise VolunteerBusy("You already have a case. Finish it or hand it back first.")
    if volunteer.status is not VolunteerStatus.AVAILABLE:
        raise NotAllowed("Go on duty before accepting a case.")
    if case.status is not CaseStatus.OFFERED or volunteer_id not in case.offered_to:
        raise AlreadyTaken("This case is no longer on offer. Someone else may have taken it.")

    now = svc.clock.now()
    withdrawn = [volunteers.withdraw_offer(other, case_id) for other in case.offered_to]

    case.status = CaseStatus.ASSIGNED
    case.assigned_volunteer = volunteer_id
    case.assigned_at = now
    case.offered_to = []
    case.round_expires_at = None
    case.needs_attention = False

    volunteer.status = VolunteerStatus.BUSY
    volunteer.current_case = case_id

    # One transaction: the case gets its volunteer, the volunteer gets their
    # case, and every other invitation is withdrawn. If either the case or the
    # volunteer changed since we read them, nothing is written.
    svc.table.commit(
        [
            cases.save(case),
            volunteers.save(volunteer),
            *withdrawn,
            cases.event(case, now, "ASSIGNED", volunteer=volunteer_id, round=case.offer_round),
        ]
    )
    return case


def decline(svc: Services, case_id: str, volunteer_id: str) -> None:
    """The volunteer says no. If everyone asked has said no, move on at once."""
    everyone_declined = retry_on_conflict(svc, lambda: _decline(svc, case_id, volunteer_id))
    if everyone_declined:
        start_round(svc, case_id)


def _decline(svc: Services, case_id: str, volunteer_id: str) -> bool:
    case = require_case(svc, case_id)
    if case.status is not CaseStatus.OFFERED or volunteer_id not in case.offered_to:
        return False  # nothing to decline any more

    now = svc.clock.now()
    case.offered_to.remove(volunteer_id)
    case.declined_by.append(volunteer_id)
    everyone_declined = not case.offered_to
    if everyone_declined:
        case.status = CaseStatus.OPEN
        case.round_expires_at = None

    svc.table.commit(
        [
            cases.save(case),
            volunteers.withdraw_offer(volunteer_id, case_id),
            cases.event(case, now, "DECLINED", volunteer=volunteer_id),
        ]
    )
    return everyone_declined


def end_round(svc: Services, case_id: str, round_number: int) -> bool:
    """The round's time is up: withdraw the offers and reopen the case.

    Does nothing if the case has moved on (accepted, closed, or already in a
    later round), so a late or repeated timer is harmless.
    """
    return retry_on_conflict(svc, lambda: _end_round(svc, case_id, round_number))


def _end_round(svc: Services, case_id: str, round_number: int) -> bool:
    case = require_case(svc, case_id)
    if case.status is not CaseStatus.OFFERED or case.offer_round != round_number:
        return False

    now = svc.clock.now()
    withdrawn = [volunteers.withdraw_offer(asked, case_id) for asked in case.offered_to]
    case.status = CaseStatus.OPEN
    case.offered_to = []
    case.round_expires_at = None

    svc.table.commit(
        [cases.save(case), *withdrawn, cases.event(case, now, "ROUND_EXPIRED", round=round_number)]
    )
    return True
