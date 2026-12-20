"""A contention test that runs against the real table, on demand.

It sets up a throwaway "realm" (its own volunteers and one case, invisible to
the live app), then does the three things most likely to break a dispatch
system, all at the same instant:

1. Many people report the same spot at once.
2. One report is retried many times at once.
3. Every volunteer who was offered the case accepts at once.

Then it reads the table back and checks what must be true: one case, each
report counted once, exactly one volunteer holding the case.

This is not a load test and the timings are not a benchmark. It answers one
question: under real concurrent writes, do the guarantees hold?
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import replace
from typing import Any

from alaav.domain.models import NewReport, VolunteerStatus
from alaav.domain.policy import Round
from alaav.engine import dispatch, fieldwork, intake
from alaav.engine.errors import AlreadyTaken, DomainError, TooBusy, VolunteerBusy
from alaav.engine.services import NoWeather, Services
from alaav.store import cases, keys, volunteers
from alaav.store.table import Conflict, Delete, Put, Table

# Where the sandbox case sits. Any point works; nothing here is shown on the live map.
_LAT, _LON = 25.6100, 85.1400

_MIN_SECONDS_BETWEEN_RUNS = 20
_DELETE_BATCH = 50
_INDEX_WAIT_TRIES = 20


def run(
    svc: Services, *, volunteer_count: int = 40, duplicate_reports: int = 30, retries: int = 20
) -> dict[str, Any]:
    realm = f"sandbox-{secrets.token_hex(4)}"
    # Same engine, but one round that offers the case to everybody, and no weather call.
    everyone = Round(radius_m=1000, fan_out=volunteer_count, timeout_s=300)
    box = replace(
        svc,
        weather=NoWeather(),
        policy=replace(svc.policy, rounds=(everyone,), urgent_extra_fan_out=0),
    )
    started = time.perf_counter()
    workers = max(volunteer_count, duplicate_reports, retries)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        volunteer_ids = list(pool.map(lambda n: _volunteer(box, realm, n), range(volunteer_count)))

        first = intake.submit_report(box, _report(realm, "first"))
        duplicate_keys = [f"dup-{n}" for n in range(duplicate_reports)]
        duplicates = _all_at_once(pool, [_reporting(box, realm, key) for key in duplicate_keys])
        retried = _all_at_once(pool, [_reporting(box, realm, "retried")] * retries)

        # The volunteer index can trail the table by a moment on real DynamoDB.
        for _ in range(_INDEX_WAIT_TRIES):
            if dispatch.start_round(box, first.case_id):
                break
            time.sleep(0.25)
        offered = cases.load(box.table, first.case_id)
        accepts = _all_at_once(
            pool, [_accepting(box, first.case_id, volunteer_id) for volunteer_id in volunteer_ids]
        )

    # Read the truth back from the table.
    case = cases.load(box.table, first.case_id)
    assert case is not None
    holders = [
        volunteer.volunteer_id
        for volunteer_id in volunteer_ids
        if (volunteer := volunteers.load(box.table, volunteer_id))
        and volunteer.status is VolunteerStatus.BUSY
    ]
    leftover_offers = sum(len(volunteers.inbox(box.table, v)) for v in volunteer_ids)
    case_ids = {result for result in duplicates + retried if result.startswith("case-")}
    reports_recorded = (
        1  # the first report
        + sum(result.startswith("case-") for result in duplicates)
        + (1 if any(result.startswith("case-") for result in retried) else 0)
    )

    reports = {
        "sent_at_once": duplicate_reports,
        "same_report_retried": retries,
        "cases_created": len(case_ids | {first.case_id}),
        "reports_counted_by_case": case.report_count,
        "reports_expected": reports_recorded,
        "asked_to_retry": duplicates.count("too_busy") + retried.count("too_busy"),
    }
    accepted = {
        "volunteers_accepting_at_once": volunteer_count,
        "volunteers_offered_the_case": len(offered.offered_to) if offered else 0,
        "accepted": accepts.count("accepted"),
        "told_already_taken": accepts.count("already_taken"),
        "asked_to_retry": accepts.count("too_busy"),
        "unexpected_errors": accepts.count("error") + (duplicates + retried).count("error"),
        "volunteers_holding_the_case": len(holders),
        "leftover_offers": leftover_offers,
    }
    passed = (
        reports["cases_created"] == 1
        and case.report_count == reports_recorded
        and accepted["accepted"] == 1
        and holders == [case.assigned_volunteer]
        and leftover_offers == 0
        and accepted["unexpected_errors"] == 0
    )
    result: dict[str, Any] = {
        "passed": passed,
        "ran_at": svc.clock.now(),
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
        "reports": reports,
        "accepts": accepted,
    }

    _clean_up(
        box.table,
        realm,
        case.case_id,
        case.tracking_token,
        case.cell,
        volunteer_ids,
        ["first", "retried", *duplicate_keys],
    )
    return result


def allow_run(table: Table, now: int) -> bool:
    """A simple brake so the public endpoint cannot be hammered. True if a run may start."""
    try:
        table.commit(
            [
                Put(
                    {
                        "pk": "SANDBOX",
                        "sk": "LAST_RUN",
                        "next_allowed_at": now + _MIN_SECONDS_BETWEEN_RUNS,
                    },
                    only_if="attribute_not_exists(pk) OR next_allowed_at <= :now",
                    values={":now": now},
                )
            ]
        )
    except Conflict:
        return False
    return True


# -- the three kinds of caller -----------------------------------------------------


def _volunteer(box: Services, realm: str, number: int) -> str:
    volunteer = fieldwork.register(box, f"Sandbox {number}", realm)
    fieldwork.go_on_duty(box, volunteer.volunteer_id, _LAT, _LON, blankets=1)
    return volunteer.volunteer_id


def _report(realm: str, key: str) -> NewReport:
    return NewReport(client_key=f"{realm}-{key}", lat=_LAT, lon=_LON, realm=realm)


def _reporting(box: Services, realm: str, key: str) -> Callable[[], str]:
    def call() -> str:
        try:
            return intake.submit_report(box, _report(realm, key)).case_id
        except TooBusy:
            return "too_busy"
        except DomainError:
            return "error"

    return call


def _accepting(box: Services, case_id: str, volunteer_id: str) -> Callable[[], str]:
    def call() -> str:
        try:
            dispatch.accept(box, case_id, volunteer_id)
        except (AlreadyTaken, VolunteerBusy):
            return "already_taken"
        except TooBusy:
            return "too_busy"
        except DomainError:
            return "error"
        return "accepted"

    return call


def _all_at_once(pool: ThreadPoolExecutor, calls: list[Callable[[], str]]) -> list[str]:
    """Line the callers up behind a barrier and release them together."""
    barrier = threading.Barrier(len(calls))

    def released(call: Callable[[], str]) -> str:
        barrier.wait()
        return call()

    return list(pool.map(released, calls))


def _clean_up(
    table: Table,
    realm: str,
    case_id: str,
    tracking_token: str,
    cell: str,
    volunteer_ids: list[str],
    report_keys: list[str],
) -> None:
    doomed = [keys.cell_marker(realm, cell), keys.tracking(tracking_token)]
    doomed += [keys.report(realm, f"{realm}-{key}") for key in report_keys]
    partitions = [keys.case_partition(case_id)] + [
        keys.volunteer_partition(v) for v in volunteer_ids
    ]
    for partition in partitions:
        doomed += [(row["pk"], row["sk"]) for row in table.query(partition)]

    for start in range(0, len(doomed), _DELETE_BATCH):
        # Leftovers are harmless: nothing reads a sandbox realm again.
        with suppress(Conflict):
            table.commit([Delete(key) for key in doomed[start : start + _DELETE_BATCH]])
