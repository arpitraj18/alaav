"""Optimistic locking: read, decide, write-if-unchanged, and start over if it changed.

Every state change in the engine has the same shape:

    def _do_thing(svc, ...):
        case = load the case              # fresh facts
        check the rules against it        # raise if not allowed
        change the copy in memory
        svc.table.commit([...])           # refused if anyone else got there first

    def do_thing(svc, ...):
        return retry_on_conflict(svc, lambda: _do_thing(svc, ...))

When two volunteers accept the same case at the same instant, both read
"OFFERED", both try to write, and DynamoDB lets exactly one through. The other
gets Conflict, runs again, now reads "ASSIGNED", and is told the case is taken.
No locks are held and nothing waits on anything else.
"""

from __future__ import annotations

import random
from collections.abc import Callable

from alaav.engine.errors import TooBusy
from alaav.engine.services import Services
from alaav.store.table import Conflict

MAX_ATTEMPTS = 10


def retry_on_conflict[T](svc: Services, action: Callable[[], T]) -> T:
    for attempt in range(MAX_ATTEMPTS):
        try:
            return action()
        except Conflict:
            # A short random wait, growing with each attempt, so callers that
            # collided once do not collide again in step.
            svc.pause(random.uniform(0, 0.01 * 2 ** min(attempt, 6)))
    raise TooBusy("Too many changes at once. Nothing was done; please try again.")
