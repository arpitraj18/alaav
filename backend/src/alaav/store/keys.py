"""Where everything lives in the table. docs/data-model.md has the same list as a table.

One DynamoDB table holds every kind of item. The partition key (pk) groups
items that are read together; the sort key (sk) tells them apart.
"""

from __future__ import annotations

from alaav.store.table import Key

EVENT_PREFIX = "EVENT#"
OFFER_PREFIX = "OFFER#"


def case(case_id: str) -> Key:
    return f"CASE#{case_id}", "META"


def case_partition(case_id: str) -> str:
    return f"CASE#{case_id}"


def case_event(case_id: str, case_version: int, suffix: str) -> Key:
    # Zero-padded version so events sort in the order the case changed.
    # The random suffix keeps two events written at the same version apart.
    return f"CASE#{case_id}", f"{EVENT_PREFIX}{case_version:08d}#{suffix}"


def cell_marker(realm: str, cell: str) -> Key:
    """Exists while a cell has an active case. Creating it is how a cell is claimed."""
    return f"CELL#{realm}#{cell}", "ACTIVE"


def tracking(token: str) -> Key:
    return f"TRACK#{token}", "META"


def report(realm: str, client_key: str) -> Key:
    """One per report received. Its existence is what makes a retry harmless."""
    return f"REPORT#{realm}#{client_key}", "META"


def volunteer(volunteer_id: str) -> Key:
    return f"VOL#{volunteer_id}", "META"


def volunteer_partition(volunteer_id: str) -> str:
    return f"VOL#{volunteer_id}"


def offer(volunteer_id: str, case_id: str) -> Key:
    return f"VOL#{volunteer_id}", f"{OFFER_PREFIX}{case_id}"


def weather(cell: str) -> Key:
    return f"WEATHER#{cell}", "CURRENT"


# -- index partitions ------------------------------------------------------------
# gsi1: available volunteers, by map cell.
# gsi2: cases by status (oldest first), and volunteers on duty.


def available_in_cell(realm: str, cell: str) -> str:
    return f"AVAIL#{realm}#{cell}"


def cases_by_status(realm: str, status: str) -> str:
    return f"STATUS#{realm}#{status}"


def on_duty(realm: str) -> str:
    return f"DUTY#{realm}"
