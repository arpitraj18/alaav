"""The things Alaav keeps track of. Plain data only.

All times are whole seconds since the Unix epoch. Converting to a readable
time is the API's job.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class CaseStatus(StrEnum):
    OPEN = "OPEN"  # waiting for a volunteer
    OFFERED = "OFFERED"  # offered to a few volunteers; the round timer is running
    ASSIGNED = "ASSIGNED"  # one volunteer has accepted and is on the way
    ON_SCENE = "ON_SCENE"  # that volunteer has arrived
    RESOLVED = "RESOLVED"  # closed by the volunteer, with an outcome
    CANCELLED = "CANCELLED"  # closed by a coordinator
    EXPIRED = "EXPIRED"  # nobody could be reached before the case got too old


ACTIVE_STATUSES = frozenset(
    {CaseStatus.OPEN, CaseStatus.OFFERED, CaseStatus.ASSIGNED, CaseStatus.ON_SCENE}
)


class Outcome(StrEnum):
    BLANKET_GIVEN = "BLANKET_GIVEN"
    MOVED_TO_SHELTER = "MOVED_TO_SHELTER"
    DECLINED_HELP = "DECLINED_HELP"
    NOT_FOUND = "NOT_FOUND"
    DUPLICATE = "DUPLICATE"
    MEDICAL_HANDOVER = "MEDICAL_HANDOVER"


class VolunteerStatus(StrEnum):
    OFF_DUTY = "OFF_DUTY"
    AVAILABLE = "AVAILABLE"  # on duty and free to take a case
    BUSY = "BUSY"  # on duty and holding exactly one case


@dataclass
class Case:
    """One place where someone needs help. Several reports can point at the same case."""

    case_id: str
    realm: str  # "live", or a throwaway name used by the contention test
    lat: float
    lon: float
    cell: str  # geohash of the location; at most one active case per cell
    status: CaseStatus
    opened_at: int
    tracking_token: str  # what the reporter uses to follow the case

    people_count: int = 1
    report_count: int = 1
    unresponsive: bool = False
    child: bool = False
    elderly: bool = False
    note: str = ""

    priority: int = 0
    priority_band: str = "NORMAL"
    priority_reasons: dict[str, int] = field(default_factory=dict)
    feels_like_c: float | None = None  # None when the weather lookup failed

    offer_round: int = 0  # how many offer rounds have been started
    offered_to: list[str] = field(default_factory=list)
    declined_by: list[str] = field(default_factory=list)
    round_expires_at: int | None = None

    assigned_volunteer: str | None = None
    assigned_at: int | None = None
    arrived_at: int | None = None
    closed_at: int | None = None
    outcome: Outcome | None = None

    needs_attention: bool = False  # shown to coordinators; set when dispatch is struggling
    version: int = 0  # optimistic lock, see store/table.py

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES


@dataclass
class Volunteer:
    volunteer_id: str
    realm: str
    name: str
    status: VolunteerStatus = VolunteerStatus.OFF_DUTY
    lat: float | None = None
    lon: float | None = None
    last_seen: int | None = None  # last location ping; doubles as a heartbeat
    blankets: int = 0
    current_case: str | None = None
    cases_closed: int = 0
    version: int = 0


@dataclass(frozen=True)
class Offer:
    """An invitation to take a case. Lives in the volunteer's inbox until the round ends."""

    case_id: str
    volunteer_id: str
    round: int
    expires_at: int
    distance_m: int
    lat: float
    lon: float
    priority: int
    priority_band: str
    people_count: int
    unresponsive: bool
    child: bool
    elderly: bool
    note: str


@dataclass(frozen=True)
class NewReport:
    """What a passer-by sends us."""

    client_key: str  # made up by the reporter's device; a retry carries the same key
    lat: float
    lon: float
    people_count: int = 1
    unresponsive: bool = False
    child: bool = False
    elderly: bool = False
    note: str = ""
    realm: str = "live"
