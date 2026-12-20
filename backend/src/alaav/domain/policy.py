"""Every number that shapes dispatch, in one place.

These are starting values chosen by reasoning, not measured in the field.
They are meant to be tuned with a real volunteer group. Each can be overridden
with an environment variable (see runtime.py) so a demo can use short timers.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Round:
    radius_m: int  # how far from the case we look for volunteers
    fan_out: int  # how many volunteers get the offer at once
    timeout_s: int  # how long they have before we widen the search


@dataclass(frozen=True)
class DispatchPolicy:
    # Start close and small, then widen. Offering to everyone at once would be
    # faster on paper but teaches volunteers to ignore their phones.
    # The widest radius must stay under the width of a volunteer cell (about
    # 4.0 km at 35 degrees north) or the nearby search can miss people.
    # tests/unit/test_geo.py checks this.
    rounds: tuple[Round, ...] = (
        Round(radius_m=1000, fan_out=3, timeout_s=60),
        Round(radius_m=2500, fan_out=4, timeout_s=60),
        Round(radius_m=4000, fan_out=6, timeout_s=90),
    )
    urgent_extra_fan_out: int = 2  # urgent cases are offered to more people per round

    # Reports closer than this to an open case in a neighbouring cell join it.
    merge_radius_m: int = 60

    # A volunteer whose last ping is older than this is not offered anything.
    volunteer_fresh_s: int = 120

    # An assigned volunteer who stops pinging for this long loses the case.
    # Generous on purpose: a phone in a pocket on a bike does not ping.
    silence_limit_s: int = 600

    # With no volunteer in range we look again after this long, backing off to the max.
    open_retry_s: int = 30
    open_retry_max_s: int = 120

    # How often an assigned or on-scene case is looked at.
    watch_interval_s: int = 60

    # Coordinators are alerted when a case sits unassigned, or a volunteer is slow.
    attention_after_waiting_s: int = 300
    attention_after_travelling_s: int = 1200
    attention_after_on_scene_s: int = 1800

    # The night is over. An unassigned case this old is closed as EXPIRED.
    max_case_age_s: int = 12 * 3600

    def round_number(self, number: int) -> Round:
        """Rules for the nth round (1-based). After the last one we keep using the widest."""
        return self.rounds[min(number, len(self.rounds)) - 1]
