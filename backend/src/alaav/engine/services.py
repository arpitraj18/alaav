"""What the engine needs from the outside world, bundled so it can be swapped in tests."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from alaav.domain.policy import DispatchPolicy
from alaav.store.table import Table


class Clock(Protocol):
    def now(self) -> int:
        """Whole seconds since the Unix epoch."""
        ...


class SystemClock:
    def now(self) -> int:
        return int(time.time())


class WeatherSource(Protocol):
    def feels_like_c(self, lat: float, lon: float) -> float | None:
        """Feels-like temperature in Celsius, or None if it cannot be had right now."""
        ...


class NoWeather:
    def feels_like_c(self, lat: float, lon: float) -> float | None:
        return None


@dataclass(frozen=True)
class Services:
    table: Table
    clock: Clock
    weather: WeatherSource
    policy: DispatchPolicy = field(default_factory=DispatchPolicy)
    pause: Callable[[float], None] = time.sleep  # the wait between lock retries
