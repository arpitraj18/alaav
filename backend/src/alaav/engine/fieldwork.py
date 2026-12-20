"""What volunteers do: go on duty, report their position, arrive, hand a case back."""

from __future__ import annotations

from alaav.domain.models import Case, CaseStatus, Volunteer, VolunteerStatus
from alaav.engine.errors import NotAllowed
from alaav.engine.locking import retry_on_conflict
from alaav.engine.lookup import new_id, require_case, require_volunteer
from alaav.engine.services import Services
from alaav.store import cases, volunteers

_HOLDING = (CaseStatus.ASSIGNED, CaseStatus.ON_SCENE)


def register(svc: Services, name: str, realm: str = "live") -> Volunteer:
    volunteer = Volunteer(volunteer_id=new_id("vol"), realm=realm, name=name)
    svc.table.commit([volunteers.insert(volunteer)])
    volunteer.version = 1
    return volunteer


def go_on_duty(svc: Services, volunteer_id: str, lat: float, lon: float, blankets: int) -> None:
    def change() -> None:
        volunteer = require_volunteer(svc, volunteer_id)
        if volunteer.status is VolunteerStatus.OFF_DUTY:
            volunteer.status = VolunteerStatus.AVAILABLE
        volunteer.lat, volunteer.lon = lat, lon
        volunteer.last_seen = svc.clock.now()
        volunteer.blankets = blankets
        svc.table.commit([volunteers.save(volunteer)])

    retry_on_conflict(svc, change)


def go_off_duty(svc: Services, volunteer_id: str) -> None:
    def change() -> None:
        volunteer = require_volunteer(svc, volunteer_id)
        if volunteer.status is VolunteerStatus.BUSY:
            raise NotAllowed("Finish your case or hand it back before going off duty.")
        volunteer.status = VolunteerStatus.OFF_DUTY
        svc.table.commit([volunteers.save(volunteer)])

    retry_on_conflict(svc, change)


def ping(svc: Services, volunteer_id: str, lat: float, lon: float) -> None:
    """A position update. It is also how we know an assigned volunteer is still there."""

    def change() -> None:
        volunteer = require_volunteer(svc, volunteer_id)
        if volunteer.status is VolunteerStatus.OFF_DUTY:
            raise NotAllowed("You are off duty.")
        volunteer.lat, volunteer.lon = lat, lon
        volunteer.last_seen = svc.clock.now()
        svc.table.commit([volunteers.save(volunteer)])

    retry_on_conflict(svc, change)


def arrive(svc: Services, case_id: str, volunteer_id: str) -> Case:
    def change() -> Case:
        case = require_case(svc, case_id)
        if case.assigned_volunteer != volunteer_id or case.status not in _HOLDING:
            raise NotAllowed("This case is not assigned to you.")
        if case.status is CaseStatus.ON_SCENE:
            return case  # a repeat of an arrival we already recorded
        now = svc.clock.now()
        case.status = CaseStatus.ON_SCENE
        case.arrived_at = now
        case.needs_attention = False
        svc.table.commit(
            [cases.save(case), cases.event(case, now, "ARRIVED", volunteer=volunteer_id)]
        )
        return case

    return retry_on_conflict(svc, change)


def hand_back(svc: Services, case_id: str, volunteer_id: str, reason: str) -> bool:
    """The volunteer cannot continue. They stay on duty; the case reopens."""
    return _unassign(
        svc, case_id, volunteer_id, VolunteerStatus.AVAILABLE, "HANDED_BACK", reason=reason
    )


def drop_silent_volunteer(svc: Services, case_id: str, volunteer_id: str) -> bool:
    """We lost contact. The volunteer is taken off duty; the case reopens."""
    return _unassign(svc, case_id, volunteer_id, VolunteerStatus.OFF_DUTY, "VOLUNTEER_SILENT")


def _unassign(
    svc: Services,
    case_id: str,
    volunteer_id: str,
    volunteer_becomes: VolunteerStatus,
    kind: str,
    **detail: str,
) -> bool:
    def change() -> bool:
        case = require_case(svc, case_id)
        if case.assigned_volunteer != volunteer_id or case.status not in _HOLDING:
            return False  # already unassigned or closed
        volunteer = require_volunteer(svc, volunteer_id)
        now = svc.clock.now()

        volunteer.status = volunteer_becomes
        volunteer.current_case = None

        case.status = CaseStatus.OPEN
        case.assigned_volunteer = None
        case.assigned_at = None
        case.arrived_at = None
        case.declined_by.append(volunteer_id)  # do not offer it straight back to them

        svc.table.commit(
            [
                cases.save(case),
                volunteers.save(volunteer),
                cases.event(case, now, kind, volunteer=volunteer_id, **detail),
            ]
        )
        return True

    return retry_on_conflict(svc, change)
