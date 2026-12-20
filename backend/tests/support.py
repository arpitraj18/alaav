"""Shared test helpers: a clock we control, a stand-in for weather, and shortcuts."""

from __future__ import annotations

import threading
from typing import Any

from alaav.domain.models import Case, NewReport, Volunteer
from alaav.engine import fieldwork, intake
from alaav.engine.intake import Receipt
from alaav.engine.services import Services
from alaav.store import cases, volunteers

TABLE_NAME = "alaav-test"

# A point in Patna. Tests place things relative to it.
BASE_LAT = 25.6100
BASE_LON = 85.1400
_METRES_PER_DEGREE_LAT = 111_320


def north(metres: float) -> float:
    """A latitude this many metres north of the base point."""
    return BASE_LAT + metres / _METRES_PER_DEGREE_LAT


class FakeClock:
    def __init__(self, start: int = 1_766_000_000) -> None:
        self.time = start

    def now(self) -> int:
        return self.time

    def advance(self, seconds: int) -> None:
        self.time += seconds


class FixedWeather:
    def __init__(self, feels_like_c: float | None) -> None:
        self.value = feels_like_c

    def feels_like_c(self, lat: float, lon: float) -> float | None:
        return self.value


class OneCallAtATime:
    """Wraps the mocked DynamoDB client so each call is atomic.

    Real DynamoDB applies each request atomically. The in-process mock does
    not promise that when several threads call it at once, so threaded tests
    would be testing the mock's races instead of ours. With this wrapper,
    threads still interleave freely between calls, which is the interleaving
    that matters.
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self._lock = threading.Lock()

    def __getattr__(self, name: str) -> Any:
        method = getattr(self._client, name)

        def call(*args: Any, **kwargs: Any) -> Any:
            with self._lock:
                return method(*args, **kwargs)

        return call


def volunteer_on_duty(
    svc: Services,
    name: str = "Asha",
    *,
    metres_north: float = 100,
    blankets: int = 5,
    realm: str = "live",
) -> str:
    volunteer = fieldwork.register(svc, name, realm)
    fieldwork.go_on_duty(svc, volunteer.volunteer_id, north(metres_north), BASE_LON, blankets)
    return volunteer.volunteer_id


def report(
    svc: Services, key: str = "report-0001", *, metres_north: float = 0, **facts: Any
) -> Receipt:
    return intake.submit_report(
        svc, NewReport(client_key=key, lat=north(metres_north), lon=BASE_LON, **facts)
    )


def items_of(svc: Services, entity: str) -> list[dict[str, Any]]:
    """Every stored item of one kind ("case", "volunteer", "offer", "report", ...)."""
    return [item for item in svc.table.scan() if item.get("entity") == entity]


def case_of(svc: Services, case_id: str) -> Case:
    """The stored case, which must exist."""
    case = cases.load(svc.table, case_id)
    assert case is not None
    return case


def volunteer_of(svc: Services, volunteer_id: str) -> Volunteer:
    """The stored volunteer, who must exist."""
    volunteer = volunteers.load(svc.table, volunteer_id)
    assert volunteer is not None
    return volunteer
