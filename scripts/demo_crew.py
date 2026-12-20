"""Simulated volunteers, so one person can try or film a busy night.

Each simulated volunteer behaves like a phone running the volunteer app. It
joins with the group's code, goes on duty, sends its position, answers offers
after a human-sized delay, travels to the case, and closes it. It uses the
same public API as the real app, so every request goes through the real
backend. Nothing is written to the database behind its back.

    python scripts/demo_crew.py --api http://localhost:8787 --join-code warm-hands
    python scripts/demo_crew.py --api https://xxxx.execute-api.ap-south-1.amazonaws.com \
        --join-code YOUR-CODE --lat 25.61 --lon 85.14 --count 5 --vanish-one

If you use this in a demo video, say so. Their names end in "(sim)" for that reason.

Standard library only. Stop it with Ctrl+C; the volunteers go off duty.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import threading
import time
import urllib.error
import urllib.request
from typing import Any

NAMES = ["Asha", "Bilal", "Chitra", "Dev", "Esha", "Farhan", "Gita", "Harsh", "Imran", "Jyoti"]
METRES_PER_DEGREE = 111_320
POLL_S = 3
ARRIVED_WITHIN_M = 25
OUTCOMES = [
    ("BLANKET_GIVEN", 60),
    ("MOVED_TO_SHELTER", 20),
    ("DECLINED_HELP", 12),
    ("NOT_FOUND", 8),
]

stop = threading.Event()


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body: Any = None, token: str = "") -> Any:
        """Returns the parsed JSON, or None if the server said no (409, 404 and so on)."""
        request = urllib.request.Request(self.base + path, method=method)
        request.add_header("content-type", "application/json")
        if token:
            request.add_header("authorization", f"Bearer {token}")
        data = json.dumps(body).encode() if body is not None else None
        try:
            with urllib.request.urlopen(request, data=data, timeout=20) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as refusal:
            if refusal.code in (401, 403):
                raise SystemExit(f"{path}: {refusal.read().decode()}") from None
            return None
        except (urllib.error.URLError, TimeoutError):
            return None  # a network blip; the next poll will try again


def metres_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    north = (lat2 - lat1) * METRES_PER_DEGREE
    east = (lon2 - lon1) * METRES_PER_DEGREE * math.cos(math.radians(lat1))
    return math.hypot(north, east)


class Volunteer(threading.Thread):
    def __init__(self, api: Api, name: str, lat: float, lon: float, options: argparse.Namespace):
        super().__init__(daemon=True)
        self.api = api
        self.label = f"{name} (sim)"
        self.lat, self.lon = lat, lon
        self.options = options
        self.rng = random.Random(name)
        self.token = ""
        self.will_vanish = False
        self.answer_within = (4.0, 14.0)  # seconds before tapping accept
        self.passed_on: set[tuple[str, int]] = set()
        self.answer_at: dict[tuple[str, int], float] = {}
        self.arrived_at: float | None = None
        self.last_ping = 0.0

    def say(self, text: str) -> None:
        print(f"{time.strftime('%H:%M:%S')}  {self.label:<14} {text}", flush=True)

    def run(self) -> None:
        joined = self.api.call(
            "POST", "/volunteers/join", {"name": self.label, "join_code": self.options.join_code}
        )
        if not joined:
            self.say("could not join")
            return
        self.token = joined["token"]
        self.duty(on=True)
        self.say("on duty")

        while not stop.wait(POLL_S):
            inbox = self.api.call("GET", "/me/inbox", token=self.token)
            if not inbox:
                continue
            if inbox["me"]["status"] == "OFF_DUTY":
                self.duty(on=True)  # we were dropped for silence earlier; come back
            elif inbox["current_case"]:
                if not self.work_on(inbox["current_case"]):
                    return  # vanished
            else:
                self.arrived_at = None
                self.ping()
                self.consider(inbox["offers"])
        self.duty(on=False)

    def duty(self, *, on: bool) -> None:
        body = (
            {"on": True, "lat": self.lat, "lon": self.lon, "blankets": 6} if on else {"on": False}
        )
        self.api.call("POST", "/me/duty", body, self.token)

    def ping(self, *, force: bool = False) -> None:
        if force or time.time() - self.last_ping >= 15:
            self.api.call("PUT", "/me/location", {"lat": self.lat, "lon": self.lon}, self.token)
            self.last_ping = time.time()

    def consider(self, offers: list[dict[str, Any]]) -> None:
        for offer in offers:
            this = (offer["case_id"], offer["round"])
            if this in self.passed_on:
                continue
            if this not in self.answer_at:
                if self.rng.random() < self.options.ignore_rate:
                    self.passed_on.add(this)
                    self.say("does not notice an offer")
                else:
                    self.answer_at[this] = time.time() + self.rng.uniform(*self.answer_within)
                continue
            if time.time() < self.answer_at[this]:
                continue
            del self.answer_at[this]
            if self.api.call("POST", f"/cases/{offer['case_id']}/accept", token=self.token):
                self.say(f"accepts a case {offer['distance_m']} m away")
                return
            self.say("accepts, but someone else was quicker")

    def work_on(self, case: dict[str, Any]) -> bool:
        """One step of travelling to, or helping at, the case. False if we vanish."""
        if self.will_vanish:
            self.say("phone dies (stops responding)")
            return False

        distance = metres_between(self.lat, self.lon, case["lat"], case["lon"])
        if case["status"] == "ASSIGNED":
            step = self.options.speed_mps * POLL_S
            if distance <= max(step, ARRIVED_WITHIN_M):
                self.lat, self.lon = case["lat"], case["lon"]
                self.ping(force=True)
                self.api.call("POST", f"/cases/{case['case_id']}/arrive", token=self.token)
                self.arrived_at = time.time()
                self.say("arrives")
            else:
                share = step / distance
                self.lat += (case["lat"] - self.lat) * share
                self.lon += (case["lon"] - self.lon) * share
                self.ping(force=True)
        elif self.arrived_at and time.time() - self.arrived_at >= self.options.on_scene_s:
            outcome = self.rng.choices([o for o, _ in OUTCOMES], [w for _, w in OUTCOMES])[0]
            body = {"outcome": outcome, "blankets_given": 1 if outcome == "BLANKET_GIVEN" else 0}
            self.api.call("POST", f"/cases/{case['case_id']}/resolve", body, self.token)
            self.arrived_at = None
            self.say(f"closes the case: {outcome.replace('_', ' ').lower()}")
        elif self.arrived_at is None:
            self.arrived_at = time.time()  # we restarted while on scene
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulated volunteers for Alaav.")
    parser.add_argument("--api", required=True, help="base URL of the API")
    parser.add_argument("--join-code", required=True)
    parser.add_argument("--lat", type=float, default=25.6100, help="centre of the area")
    parser.add_argument("--lon", type=float, default=85.1400)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument(
        "--spread-m", type=float, default=1500, help="how far from the centre they start"
    )
    parser.add_argument(
        "--speed-mps", type=float, default=8, help="travel speed; 8 is a brisk scooter"
    )
    parser.add_argument("--on-scene-s", type=float, default=20, help="time spent with the person")
    parser.add_argument(
        "--ignore-rate", type=float, default=0.25, help="share of offers not noticed"
    )
    parser.add_argument(
        "--vanish-one",
        action="store_true",
        help=(
            "the first volunteer waits exactly at the centre, answers within two seconds, and goes"
            " silent after accepting: report a case at the centre to show it being re-dispatched"
        ),
    )
    options = parser.parse_args()

    api = Api(options.api)
    if not api.call("GET", "/health"):
        raise SystemExit(f"Cannot reach {options.api}/health")

    placement = random.Random(options.count)
    crew: list[Volunteer] = []
    for number in range(options.count):
        north = placement.uniform(-options.spread_m, options.spread_m) / METRES_PER_DEGREE
        east = placement.uniform(-options.spread_m, options.spread_m) / (
            METRES_PER_DEGREE * math.cos(math.radians(options.lat))
        )
        name = NAMES[number % len(NAMES)] + (
            f" {number // len(NAMES) + 1}" if number >= len(NAMES) else ""
        )
        crew.append(Volunteer(api, name, options.lat + north, options.lon + east, options))
    if options.vanish_one and crew:
        # Made predictable for a demo: the case reported at the centre goes to this
        # volunteer first (nearest, never misses an offer, answers fastest).
        silent = crew[0]
        silent.lat, silent.lon = options.lat, options.lon
        silent.will_vanish = True
        silent.answer_within = (1.0, 2.0)
        silent.options = argparse.Namespace(**{**vars(options), "ignore_rate": 0.0})
        silent.say(
            f"waits at {options.lat:.5f}, {options.lon:.5f} and will go silent after accepting"
        )

    for volunteer in crew:
        volunteer.start()
        time.sleep(0.3)
    try:
        while any(volunteer.is_alive() for volunteer in crew):
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping; volunteers are going off duty.")
        stop.set()
        for volunteer in crew:
            volunteer.join(timeout=10)


if __name__ == "__main__":
    main()
