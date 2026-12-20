"""Things that must be true of the table at every moment, whatever happened before.

check() reads the whole table and returns a list of violations. An empty list
means the data is consistent. The simulator calls it throughout a simulated
night; the tests call it after their own scenarios.
"""

from __future__ import annotations

from collections import Counter

from alaav.domain.models import CaseStatus, VolunteerStatus
from alaav.store import cases as case_store
from alaav.store import volunteers as volunteer_store
from alaav.store.table import Table

_HOLDING = (CaseStatus.ASSIGNED, CaseStatus.ON_SCENE)


def check(table: Table) -> list[str]:
    items = table.scan()
    by_entity: dict[str, list[dict[str, object]]] = {}
    for item in items:
        by_entity.setdefault(str(item.get("entity")), []).append(item)

    cases = {c.case_id: c for c in map(case_store.from_item, by_entity.get("case", []))}
    volunteers = {
        v.volunteer_id: v for v in map(volunteer_store.from_item, by_entity.get("volunteer", []))
    }
    problems: list[str] = []

    # A case in someone's hands has exactly that volunteer, and they know it.
    for case in cases.values():
        if case.status in _HOLDING:
            holder = volunteers.get(case.assigned_volunteer or "")
            if holder is None:
                problems.append(f"{case.case_id} is {case.status} with no volunteer")
            elif holder.status is not VolunteerStatus.BUSY or holder.current_case != case.case_id:
                problems.append(f"{case.case_id} thinks {holder.volunteer_id} has it; they do not")
        elif case.assigned_volunteer and case.is_active:
            problems.append(f"{case.case_id} is {case.status} but still names a volunteer")
        if not case.is_active and (case.closed_at is None or case.offered_to):
            problems.append(f"{case.case_id} is closed but not cleaned up")

    # A busy volunteer holds exactly one active case, and nobody shares a volunteer.
    for volunteer in volunteers.values():
        is_busy = volunteer.status is VolunteerStatus.BUSY
        if is_busy != bool(volunteer.current_case):
            problems.append(f"{volunteer.volunteer_id} status and current_case disagree")
        if is_busy:
            case = cases.get(volunteer.current_case or "")
            if case is None or case.status not in _HOLDING:
                problems.append(f"{volunteer.volunteer_id} is busy with a case that is not theirs")
            elif case.assigned_volunteer != volunteer.volunteer_id:
                problems.append(f"{volunteer.volunteer_id} is busy with someone else's case")
        if volunteer.blankets < 0:
            problems.append(f"{volunteer.volunteer_id} has a negative blanket count")
    held = Counter(c.assigned_volunteer for c in cases.values() if c.status in _HOLDING)
    problems += [f"{who} holds {count} cases" for who, count in held.items() if count > 1]

    # One active case per map cell: every active case owns its cell, and no cell is stale.
    markers = {str(m["pk"]): str(m["case_id"]) for m in by_entity.get("cell", [])}
    for case in cases.values():
        cell_key = f"CELL#{case.realm}#{case.cell}"
        if case.is_active and markers.get(cell_key) != case.case_id:
            problems.append(f"{case.case_id} is active but does not own its cell")
    for cell_key, case_id in markers.items():
        if case_id not in cases or not cases[case_id].is_active:
            problems.append(f"{cell_key} is held by a case that is not active")

    # Offers only exist for cases that are on offer to that volunteer.
    for offer in by_entity.get("offer", []):
        case = cases.get(str(offer["case_id"]))
        if case is None or case.status is not CaseStatus.OFFERED:
            problems.append(f"offer for {offer['case_id']} outlived the offer round")
        elif offer["volunteer_id"] not in case.offered_to:
            problems.append(f"offer for {offer['case_id']} sits with someone who was not asked")

    # Every report was counted exactly once.
    receipts = Counter(str(r["case_id"]) for r in by_entity.get("report", []))
    for case in cases.values():
        if receipts.get(case.case_id, 0) != case.report_count:
            problems.append(
                f"{case.case_id} counts {case.report_count} reports "
                f"but {receipts.get(case.case_id, 0)} were recorded"
            )
    problems += [f"a report points at missing case {c}" for c in receipts if c not in cases]

    return problems
