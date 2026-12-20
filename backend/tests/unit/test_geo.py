from __future__ import annotations

import random
from math import cos, radians, sin

import pytest

from alaav.domain import geo
from alaav.domain.policy import DispatchPolicy

_METRES_PER_DEGREE = 111_320


def test_geohash_matches_the_published_example() -> None:
    # The worked example from the Wikipedia article on geohash.
    assert geo.geohash(57.64911, 10.40744, 11) == "u4pruydqqvj"


def test_geohash_of_the_origin() -> None:
    assert geo.geohash(0.0, 0.0, 5) == "s0000"


def test_distance_of_one_degree_of_latitude() -> None:
    assert geo.distance_m(25.0, 85.0, 26.0, 85.0) == pytest.approx(111_195, rel=0.001)


def test_a_cell_has_eight_distinct_neighbours() -> None:
    cells = geo.cell_and_neighbours(25.61, 85.14, geo.CASE_CELL)
    assert len(cells) == 9
    assert len(set(cells)) == 9
    assert geo.geohash(25.61, 85.14, geo.CASE_CELL) in cells


def _point_at(lat: float, lon: float, metres: float, bearing: float) -> tuple[float, float]:
    north = metres * cos(bearing) / _METRES_PER_DEGREE
    east = metres * sin(bearing) / (_METRES_PER_DEGREE * cos(radians(lat)))
    return lat + north, lon + east


@pytest.mark.parametrize("latitude", [8.5, 19.0, 25.6, 28.6, 34.0])
def test_volunteer_search_cannot_miss_anyone_within_the_widest_radius(latitude: float) -> None:
    """The nearby search looks at a 3x3 block of cells. That is only complete if
    the widest dispatch radius fits inside one cell width, anywhere in India."""
    widest = max(rules.radius_m for rules in DispatchPolicy().rounds)
    rng = random.Random(1)
    for _ in range(2000):
        lat = latitude + rng.uniform(-0.2, 0.2)
        lon = 80 + rng.uniform(-5, 5)
        other_lat, other_lon = _point_at(lat, lon, widest, rng.uniform(0, 6.283))
        block = geo.cell_and_neighbours(lat, lon, geo.VOLUNTEER_CELL)
        assert geo.geohash(other_lat, other_lon, geo.VOLUNTEER_CELL) in block


def test_case_search_cannot_miss_a_case_within_the_merge_radius() -> None:
    merge_radius = DispatchPolicy().merge_radius_m
    rng = random.Random(2)
    for _ in range(2000):
        lat = 34.0 + rng.uniform(-0.1, 0.1)
        lon = 77 + rng.uniform(-1, 1)
        other_lat, other_lon = _point_at(lat, lon, merge_radius, rng.uniform(0, 6.283))
        block = geo.cell_and_neighbours(lat, lon, geo.CASE_CELL)
        assert geo.geohash(other_lat, other_lon, geo.CASE_CELL) in block
