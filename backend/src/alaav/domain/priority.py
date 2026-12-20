"""How urgent is a case?

A score built from a few plain facts, with the reasons kept so a volunteer or
coordinator can see why a case is at the top. The points are a first guess
made with common sense, not a clinical triage scale.
"""

from __future__ import annotations

from dataclasses import dataclass

POINTS_UNRESPONSIVE = 60  # enough on its own to be URGENT, whatever else we know
POINTS_CHILD = 25
POINTS_ELDERLY = 15
POINTS_PER_EXTRA_PERSON = 5
MAX_EXTRA_PEOPLE_COUNTED = 3

# Cold: 3 points for every degree the feels-like temperature is below 12 C.
COLD_REFERENCE_C = 12.0
POINTS_PER_COLD_DEGREE = 3
MAX_COLD_POINTS = 36

# Waiting: 1 point for every 2 minutes unassigned.
SECONDS_PER_WAITING_POINT = 120
MAX_WAITING_POINTS = 30

URGENT_FROM = 60
HIGH_FROM = 30


@dataclass(frozen=True)
class Priority:
    score: int
    band: str  # URGENT, HIGH or NORMAL
    reasons: dict[str, int]  # what contributed how many points


def assess(
    *,
    unresponsive: bool,
    child: bool,
    elderly: bool,
    people_count: int,
    feels_like_c: float | None,
    waited_s: int,
) -> Priority:
    reasons: dict[str, int] = {}
    if unresponsive:
        reasons["unresponsive"] = POINTS_UNRESPONSIVE
    if child:
        reasons["child"] = POINTS_CHILD
    if elderly:
        reasons["elderly"] = POINTS_ELDERLY

    extra_people = min(max(people_count - 1, 0), MAX_EXTRA_PEOPLE_COUNTED)
    if extra_people:
        reasons["more_people"] = extra_people * POINTS_PER_EXTRA_PERSON

    if feels_like_c is not None and feels_like_c < COLD_REFERENCE_C:
        degrees_below = COLD_REFERENCE_C - feels_like_c
        reasons["cold"] = min(round(degrees_below * POINTS_PER_COLD_DEGREE), MAX_COLD_POINTS)

    waiting = min(waited_s // SECONDS_PER_WAITING_POINT, MAX_WAITING_POINTS)
    if waiting:
        reasons["waiting"] = waiting

    score = sum(reasons.values())
    if score >= URGENT_FROM:
        band = "URGENT"
    elif score >= HIGH_FROM:
        band = "HIGH"
    else:
        band = "NORMAL"
    return Priority(score=score, band=band, reasons=reasons)
