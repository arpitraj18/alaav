"""Feels-like temperature from Open-Meteo, cached in the table.

Open-Meteo's free API needs no key. Its terms allow non-commercial use within
daily limits and require attribution (the data is CC BY 4.0), which the README
and the app footer carry.

Weather only adjusts a case's priority. If the lookup fails or is slow, the
report must still go through, so every failure here ends in "unknown" (None),
never in an error.
"""

from __future__ import annotations

import json
import logging
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from alaav.domain import geo
from alaav.engine.services import Clock
from alaav.store import keys
from alaav.store.table import Conflict, Put, Table

log = logging.getLogger(__name__)

_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat:.2f}&longitude={lon:.2f}&current=apparent_temperature"
)
_TIMEOUT_S = 2
_CACHE_S = 15 * 60
_CACHE_CELL = 4  # about 39 km by 20 km; one reading serves a whole city
_CLEANUP_S = 24 * 3600

Fetch = Callable[[str], dict[str, Any]]


def _http_get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=_TIMEOUT_S) as response:
        return json.loads(response.read())  # type: ignore[no-any-return]


class OpenMeteo:
    def __init__(self, table: Table, clock: Clock, fetch: Fetch = _http_get_json) -> None:
        self._table = table
        self._clock = clock
        self._fetch = fetch

    def feels_like_c(self, lat: float, lon: float) -> float | None:
        now = self._clock.now()
        key = keys.weather(geo.geohash(lat, lon, _CACHE_CELL))
        cached = self._table.get(key)
        if cached and now - cached["fetched_at"] < _CACHE_S:
            return float(cached["feels_like_c"])

        try:
            reading = float(
                self._fetch(_URL.format(lat=lat, lon=lon))["current"]["apparent_temperature"]
            )
        except Exception:  # any failure at all means "unknown"
            log.warning("weather lookup failed", exc_info=True)
            # An old reading is better than none for a slow-moving thing like temperature.
            return float(cached["feels_like_c"]) if cached else None

        # If someone else cached it at the same moment, theirs is as good as ours.
        with suppress(Conflict):
            self._table.commit(
                [
                    Put(
                        {
                            "pk": key[0],
                            "sk": key[1],
                            "entity": "weather",
                            "feels_like_c": reading,
                            "fetched_at": now,
                            "ttl": now + _CLEANUP_S,
                        }
                    )
                ]
            )
        return reading
