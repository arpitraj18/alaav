"""A simulated night, to check that the engine's guarantees survive messy behaviour.

What is simulated
    Volunteers who answer slowly, ignore offers, decline, or vanish after
    accepting. Several passers-by reporting the same person. Timers that fire
    late or twice.

What is not
    Real travel times, real phones, real networks, or real DynamoDB
    concurrency (sandbox/storm.py covers that against the deployed table).

So the numbers this prints describe the simulator's assumptions, not the real
world. The part that carries over is the invariant check: after every stretch
of simulated time, the whole table is read and verified (see invariants.py).

The run is driven by a seeded random generator, so the same scenario always
plays out the same way and a failure can be replayed.
"""

from __future__ import annotations

import heapq
import itertools
import random
from dataclasses import dataclass, field
from math import cos, radians
from statistics import median
from typing import Any

from alaav.domain import geo
from alaav.domain.models import NewReport, Outcome
from alaav.engine import closing, dispatch, fieldwork, intake, reconcile, views
from alaav.engine.errors import AlreadyTaken, VolunteerBusy
from alaav.engine.services import Services
from alaav.store import cases as case_store
from sim import invariants

CENTRE_LAT, CENTRE_LON = 25.6100, 85.1400  # Patna
_METRES_PER_DEGREE = 111_320


@dataclass(frozen=True)
class Scenario:
    seed: int = 7
    minutes: int = 120
    volunteers: int = 10
    sightings: int = 40  # distinct people needing help over the night
    area_m: int = 2000  # everything happens within this distance of the centre
    max_extra_reports: int = 2  # each sighting is reported 1 to (1 + this) times

    # Volunteer behaviour.
    poll_every_s: int = 10
    p_ignore_offer: float = 0.25
    p_decline_offer: float = 0.10
    answer_delay_s: tuple[int, int] = (5, 40)
    p_vanish_after_accept: float = 0.08
    vanish_minutes: int = 25
    travel_speed_mps: float = 4.0
    on_scene_s: tuple[int, int] = (120, 420)

    # Timer misbehaviour.
    tick_late_by_s: int = 5
    p_extra_tick: float = 0.10

    check_every_s: int = 120


@dataclass
class NightResult:
    scenario: Scenario
    reports_sent: int = 0
    reports_merged: int = 0
    cases_opened: int = 0
    resolved: int = 0
    still_open_at_end: int = 0
    volunteers_dropped_for_silence: int = 0
    seconds_to_first_assignment: list[int] = field(default_factory=list)
    seconds_to_close: list[int] = field(default_factory=list)
    assigned_in_round: dict[int, int] = field(default_factory=dict)
    invariant_checks: int = 0
    violations: list[str] = field(default_factory=list)

    def summary(self) -> str:
        to_assign = sorted(self.seconds_to_first_assignment)
        lines = [
            "SIMULATION (seeded, in-memory). These are not field results.",
            f"  seed {self.scenario.seed}, {self.scenario.minutes} simulated minutes, "
            f"{self.scenario.volunteers} volunteers, {self.scenario.sightings} sightings",
            f"  reports sent                 {self.reports_sent}",
            f"  merged into an open case     {self.reports_merged}",
            f"  cases opened                 {self.cases_opened}",
            f"  resolved                     {self.resolved}",
            f"  still open when the run ends {self.still_open_at_end}",
            f"  volunteers dropped (silent)  {self.volunteers_dropped_for_silence}",
        ]
        if to_assign:
            p90 = to_assign[min(len(to_assign) - 1, int(len(to_assign) * 0.9))]
            lines += [
                f"  report to first assignment   median {median(to_assign):.0f} s, p90 {p90} s",
                f"  assigned in round            {dict(sorted(self.assigned_in_round.items()))}",
            ]
        if self.seconds_to_close:
            lines.append(
                f"  report to resolved           median {median(self.seconds_to_close):.0f} s"
            )
        lines.append(
            f"  invariant checks             {self.invariant_checks} run, "
            f"{len(self.violations)} violations"
        )
        return "\n".join(lines)


class SimClock:
    def __init__(self, start: int = 1_766_000_000) -> None:
        self.time = start

    def now(self) -> int:
        return self.time


@dataclass
class _Person:
    """One simulated volunteer's private state: where they are and what they have decided."""

    volunteer_id: str
    lat: float
    lon: float
    away_until: int = 0
    case_id: str | None = None
    arrive_at: int = 0
    finish_at: int | None = None
    passed_on: set[tuple[str, int]] = field(default_factory=set)  # (case, round) ignored
    will_answer_at: dict[tuple[str, int], int] = field(default_factory=dict)


def run(svc: Services, clock: SimClock, scenario: Scenario) -> NightResult:
    return _Night(svc, clock, scenario).play()


class _Night:
    def __init__(self, svc: Services, clock: SimClock, scenario: Scenario) -> None:
        self.svc = svc
        self.clock = clock
        self.scenario = scenario
        self.rng = random.Random(scenario.seed)
        self.result = NightResult(scenario)
        self.people: list[_Person] = []
        self._queue: list[tuple[int, int, str, Any]] = []
        self._order = itertools.count()

    # -- the event loop --------------------------------------------------------------

    def play(self) -> NightResult:
        start = self.clock.now()
        end = start + self.scenario.minutes * 60
        self._set_the_scene(start, end)

        actions = {
            "report": self._report,
            "tick": lambda case_id: self._tick(case_id, reschedule=True),
            "extra-tick": lambda case_id: self._tick(case_id, reschedule=False),
            "poll": self._poll,
            "check": self._check,
        }
        while self._queue:
            at, _, kind, payload = heapq.heappop(self._queue)
            if at > end:
                break
            self.clock.time = max(self.clock.time, at)
            actions[kind](payload)

        self._check(None, reschedule=False)
        self._measure()
        return self.result

    def _later(self, at: int, kind: str, payload: Any) -> None:
        heapq.heappush(self._queue, (at, next(self._order), kind, payload))

    def _set_the_scene(self, start: int, end: int) -> None:
        s = self.scenario
        for number in range(s.volunteers):
            lat, lon = self._random_point()
            volunteer = fieldwork.register(self.svc, f"Volunteer {number + 1}")
            fieldwork.go_on_duty(self.svc, volunteer.volunteer_id, lat, lon, blankets=10)
            self.people.append(_Person(volunteer.volunteer_id, lat, lon))
            self._later(start + self.rng.randrange(s.poll_every_s), "poll", number)

        last_sighting = start + int((end - start) * 0.85)
        for number in range(s.sightings):
            seen_at = self.rng.randrange(start, last_sighting)
            lat, lon = self._random_point()
            facts = {
                "people_count": self.rng.choice([1, 1, 1, 2, 3]),
                "elderly": self.rng.random() < 0.2,
                "child": self.rng.random() < 0.05,
                "unresponsive": self.rng.random() < 0.05,
            }
            for copy in range(1 + self.rng.randint(0, s.max_extra_reports)):
                delay = 0 if copy == 0 else self.rng.randrange(1, 120)
                # Other passers-by stand a few metres away and may notice less.
                nudge = self.rng.uniform(-20, 20) / _METRES_PER_DEGREE
                said = facts if copy == 0 or self.rng.random() < 0.5 else {}
                report = NewReport(
                    client_key=f"sighting-{number:03d}-{copy}", lat=lat + nudge, lon=lon, **said
                )
                self._later(seen_at + delay, "report", report)

        self._later(start + s.check_every_s, "check", None)

    def _random_point(self) -> tuple[float, float]:
        area = self.scenario.area_m
        north = self.rng.uniform(-area, area) / _METRES_PER_DEGREE
        east = self.rng.uniform(-area, area) / (_METRES_PER_DEGREE * cos(radians(CENTRE_LAT)))
        return CENTRE_LAT + north, CENTRE_LON + east

    # -- what can happen ---------------------------------------------------------------

    def _report(self, report: NewReport) -> None:
        receipt = intake.submit_report(self.svc, report)
        self.result.reports_sent += 1
        if receipt.merged:
            self.result.reports_merged += 1
        else:
            self.result.cases_opened += 1
            self._later(self.clock.now(), "tick", receipt.case_id)

    def _tick(self, case_id: str, *, reschedule: bool) -> None:
        """Stands in for the Step Functions workflow, including its imperfections."""
        outcome = reconcile.tick(self.svc, case_id)
        if outcome.done or not reschedule:
            return
        s = self.scenario
        now = self.clock.now()
        late = self.rng.randint(0, s.tick_late_by_s)
        self._later(now + outcome.wait_seconds + late, "tick", case_id)
        if self.rng.random() < s.p_extra_tick:
            self._later(now + self.rng.randint(0, outcome.wait_seconds), "extra-tick", case_id)

    def _poll(self, number: int) -> None:
        """One volunteer's phone checking in, as the app does every few seconds."""
        me = self.people[number]
        now = self.clock.now()
        self._later(now + self.scenario.poll_every_s, "poll", number)
        if now < me.away_until:
            return  # phone is off: no pings, no answers

        view = views.inbox(self.svc, me.volunteer_id)
        status = view["me"]["status"]
        if status == "OFF_DUTY":
            # We were dropped for being silent. Come back on duty.
            me.case_id = None
            fieldwork.go_on_duty(self.svc, me.volunteer_id, me.lat, me.lon, view["me"]["blankets"])
            dispatch.offer_waiting_cases(self.svc)
            return

        fieldwork.ping(self.svc, me.volunteer_id, me.lat, me.lon)
        if status == "BUSY" and view["current_case"]:
            self._work_on(me, view["current_case"])
        else:
            me.case_id = None
            self._consider(me, view["offers"])

    def _consider(self, me: _Person, offers: list[dict[str, Any]]) -> None:
        s = self.scenario
        now = self.clock.now()
        for offer in offers:
            this = (offer["case_id"], offer["round"])
            if this in me.passed_on:
                continue
            if this in me.will_answer_at:
                if now < me.will_answer_at[this]:
                    continue  # still reaching for the phone
                del me.will_answer_at[this]
                try:
                    dispatch.accept(self.svc, offer["case_id"], me.volunteer_id)
                except (AlreadyTaken, VolunteerBusy):
                    continue
                return

            roll = self.rng.random()
            if roll < s.p_ignore_offer:
                me.passed_on.add(this)
            elif roll < s.p_ignore_offer + s.p_decline_offer:
                me.passed_on.add(this)
                dispatch.decline(self.svc, offer["case_id"], me.volunteer_id)
            else:
                me.will_answer_at[this] = now + self.rng.randint(*s.answer_delay_s)

    def _work_on(self, me: _Person, case: dict[str, Any]) -> None:
        s = self.scenario
        now = self.clock.now()

        if me.case_id != case["case_id"]:  # just accepted
            me.case_id = case["case_id"]
            distance = geo.distance_m(me.lat, me.lon, case["lat"], case["lon"])
            me.arrive_at = now + int(distance / s.travel_speed_mps)
            me.finish_at = None
            if self.rng.random() < s.p_vanish_after_accept:
                me.away_until = now + s.vanish_minutes * 60
            return

        if case["status"] == "ASSIGNED" and now >= me.arrive_at:
            me.lat, me.lon = case["lat"], case["lon"]
            fieldwork.arrive(self.svc, me.case_id, me.volunteer_id)
            me.finish_at = now + self.rng.randint(*s.on_scene_s)
        elif case["status"] == "ON_SCENE" and me.finish_at is not None and now >= me.finish_at:
            outcome = self.rng.choices(
                [
                    Outcome.BLANKET_GIVEN,
                    Outcome.MOVED_TO_SHELTER,
                    Outcome.DECLINED_HELP,
                    Outcome.NOT_FOUND,
                ],
                weights=[55, 20, 15, 10],
            )[0]
            giving = 1 if outcome is Outcome.BLANKET_GIVEN else 0
            closing.resolve(self.svc, me.case_id, me.volunteer_id, outcome, blankets_given=giving)
            dispatch.offer_waiting_cases(self.svc)
            me.case_id = None

    def _check(self, _: None, *, reschedule: bool = True) -> None:
        self.result.invariant_checks += 1
        self.result.violations += invariants.check(self.svc.table)
        if reschedule:
            self._later(self.clock.now() + self.scenario.check_every_s, "check", None)

    # -- afterwards --------------------------------------------------------------------

    def _measure(self) -> None:
        """Read the results back out of the table, the way the coordinator board would."""
        for item in self.svc.table.scan():
            if item.get("entity") != "case":
                continue
            case = case_store.from_item(item)
            history = case_store.events(self.svc.table, case.case_id)
            assignments = [e for e in history if e["kind"] == "ASSIGNED"]
            if assignments:
                first = assignments[0]
                self.result.seconds_to_first_assignment.append(first["at"] - case.opened_at)
                round_number = first["detail"]["round"]
                self.result.assigned_in_round[round_number] = (
                    self.result.assigned_in_round.get(round_number, 0) + 1
                )
            self.result.volunteers_dropped_for_silence += sum(
                e["kind"] == "VOLUNTEER_SILENT" for e in history
            )
            if case.status == "RESOLVED" and case.closed_at:
                self.result.resolved += 1
                self.result.seconds_to_close.append(case.closed_at - case.opened_at)
            elif case.is_active:
                self.result.still_open_at_end += 1
        # The scan returns cases in no particular order; sort so two runs compare equal.
        self.result.seconds_to_first_assignment.sort()
        self.result.seconds_to_close.sort()
