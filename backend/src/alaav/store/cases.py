"""Reading and writing cases, and the small items that travel with a case.

Functions that return a Put, Delete or Increment do not touch the table.
They describe a write; the engine collects a few and commits them together.
"""

from __future__ import annotations

import secrets
from dataclasses import asdict, fields
from typing import Any

from alaav.domain import geo
from alaav.domain.models import ACTIVE_STATUSES, Case, CaseStatus, NewReport, Outcome
from alaav.store import keys
from alaav.store.table import Delete, Increment, Item, Put, Table, put_if_version, put_new

# Closed cases and their history are removed by DynamoDB's TTL after this long.
# TTL is slow and imprecise, which is fine for clean-up and wrong for timers.
RETENTION_S = 45 * 24 * 3600

_FIELDS = {f.name for f in fields(Case)}


# -- the case itself -----------------------------------------------------------


def to_item(case: Case, version: int) -> Item:
    item = asdict(case)
    pk, sk = keys.case(case.case_id)
    item.update(
        pk=pk,
        sk=sk,
        entity="case",
        version=version,
        gsi2pk=keys.cases_by_status(case.realm, case.status),
        gsi2sk=f"{case.opened_at:010d}#{case.case_id}",
    )
    if case.closed_at is not None:
        item["ttl"] = case.closed_at + RETENTION_S
    return item


def from_item(item: Item) -> Case:
    data = {name: value for name, value in item.items() if name in _FIELDS}
    data["status"] = CaseStatus(data["status"])
    if data.get("outcome"):
        data["outcome"] = Outcome(data["outcome"])
    return Case(**data)


def load(table: Table, case_id: str) -> Case | None:
    item = table.get(keys.case(case_id))
    return from_item(item) if item else None


def load_many(table: Table, case_ids: list[str]) -> list[Case]:
    return [from_item(item) for item in table.get_many([keys.case(i) for i in case_ids])]


def insert(case: Case) -> Put:
    """A brand new case."""
    return put_new(to_item(case, version=1))


def save(case: Case) -> Put:
    """Replace the stored case, but only if it is still the version we read."""
    return put_if_version(to_item(case, version=case.version + 1), case.version)


def count_report(case: Case) -> Increment:
    """One more report for an active case.

    Counting commutes, so it does not need the version check. It still bumps
    the version, which makes anyone holding an older copy read again.
    """
    active = sorted(status.value for status in ACTIVE_STATUSES)
    placeholders = {f":active{number}": status for number, status in enumerate(active)}
    return Increment(
        key=keys.case(case.case_id),
        amounts={"report_count": 1, "version": 1},
        only_if=f"#status IN ({', '.join(placeholders)})",
        names={"#status": "status"},
        values=placeholders,
    )


def with_status(
    table: Table,
    realm: str,
    status: CaseStatus,
    *,
    newest_first: bool = False,
    limit: int | None = None,
) -> list[Case]:
    rows = table.query(
        keys.cases_by_status(realm, status),
        index="gsi2",
        newest_first=newest_first,
        limit=limit,
    )
    return [from_item(row) for row in rows]


# -- one active case per map cell ------------------------------------------------


def cell_marker(case: Case) -> Put:
    """Claim the case's cell. Fails if another active case already holds it."""
    pk, sk = keys.cell_marker(case.realm, case.cell)
    return put_new({"pk": pk, "sk": sk, "entity": "cell", "case_id": case.case_id})


def clear_cell_marker(case: Case) -> Delete:
    return Delete(keys.cell_marker(case.realm, case.cell))


def active_near(table: Table, realm: str, lat: float, lon: float) -> list[Case]:
    """Active cases in the point's cell and the eight cells around it."""
    cells = geo.cell_and_neighbours(lat, lon, geo.CASE_CELL)
    markers = table.get_many([keys.cell_marker(realm, cell) for cell in cells])
    found = load_many(table, [marker["case_id"] for marker in markers])
    return [case for case in found if case.is_active]


# -- reports and tracking --------------------------------------------------------


def report_receipt(report: NewReport, case: Case, at: int, *, merged: bool) -> Put:
    """Remember that we have handled this report, and where it went."""
    pk, sk = keys.report(report.realm, report.client_key)
    return put_new(
        {
            "pk": pk,
            "sk": sk,
            "entity": "report",
            "case_id": case.case_id,
            "tracking_token": case.tracking_token,
            "merged": merged,
            "received_at": at,
            "ttl": at + RETENTION_S,
        }
    )


def find_report(table: Table, realm: str, client_key: str) -> Item | None:
    return table.get(keys.report(realm, client_key))


def tracking_pointer(case: Case) -> Put:
    pk, sk = keys.tracking(case.tracking_token)
    return put_new(
        {
            "pk": pk,
            "sk": sk,
            "entity": "tracking",
            "case_id": case.case_id,
            "ttl": case.opened_at + RETENTION_S,
        }
    )


def find_by_tracking(table: Table, token: str) -> Case | None:
    pointer = table.get(keys.tracking(token))
    return load(table, pointer["case_id"]) if pointer else None


# -- history ---------------------------------------------------------------------


def event(case: Case, at: int, kind: str, **detail: Any) -> Put:
    """One line of a case's history, written in the same transaction as the change.

    Pass the case as it was read, before saving. History is ordered by the
    case's version, not by the clock, so several changes within one second
    (or two servers whose clocks differ slightly) still read in the order
    they happened.
    """
    pk, sk = keys.case_event(case.case_id, case.version + 1, secrets.token_hex(4))
    return Put(
        {
            "pk": pk,
            "sk": sk,
            "entity": "event",
            "case_id": case.case_id,
            "at": at,
            "kind": kind,
            "detail": detail,
            "ttl": at + RETENTION_S,
        }
    )


def events(table: Table, case_id: str) -> list[Item]:
    return table.query(keys.case_partition(case_id), sort_prefix=keys.EVENT_PREFIX)
