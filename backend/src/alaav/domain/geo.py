"""Distances and geohash cells.

A geohash names a rectangle on the map. Longer geohash, smaller rectangle.
We use two sizes:

    CASE_CELL       7 characters, about 150 m across. Reports in the same cell
                    are treated as the same case.
    VOLUNTEER_CELL  5 characters, about 4.9 km across. Volunteers are indexed
                    by this cell so "who is nearby" is a handful of queries
                    instead of a scan.

Written out here instead of pulled from a library because it is forty lines
and the Lambda package stays pure Python.
"""

from __future__ import annotations

from math import asin, cos, radians, sin, sqrt

CASE_CELL = 7
VOLUNTEER_CELL = 5

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"
_EARTH_RADIUS_M = 6_371_000


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres (haversine)."""
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * _EARTH_RADIUS_M * asin(sqrt(a))


def geohash(lat: float, lon: float, precision: int) -> str:
    """Standard geohash: halve the world repeatedly, longitude first."""
    lat_range = [-90.0, 90.0]
    lon_range = [-180.0, 180.0]
    chars: list[str] = []
    bits = 0
    value = 0
    use_lon = True
    while len(chars) < precision:
        bounds, coordinate = (lon_range, lon) if use_lon else (lat_range, lat)
        middle = (bounds[0] + bounds[1]) / 2
        if coordinate >= middle:
            value = value * 2 + 1
            bounds[0] = middle
        else:
            value = value * 2
            bounds[1] = middle
        use_lon = not use_lon
        bits += 1
        if bits == 5:
            chars.append(_BASE32[value])
            bits = 0
            value = 0
    return "".join(chars)


def cell_size_degrees(precision: int) -> tuple[float, float]:
    """Height and width of one cell, in degrees of latitude and longitude."""
    total_bits = precision * 5
    lon_bits = (total_bits + 1) // 2
    lat_bits = total_bits // 2
    return 180 / 2**lat_bits, 360 / 2**lon_bits


def cell_and_neighbours(lat: float, lon: float, precision: int) -> list[str]:
    """The cell containing the point plus the eight cells around it.

    Anything within one cell-width of the point is guaranteed to be in this
    block, which is why search radii must stay below the cell size.
    """
    height, width = cell_size_degrees(precision)
    # Step from the centre of the home cell so each step lands inside a neighbour.
    centre_lat = (lat + 90) // height * height - 90 + height / 2
    centre_lon = (lon + 180) // width * width - 180 + width / 2
    cells: list[str] = []
    for lat_step in (-1, 0, 1):
        for lon_step in (-1, 0, 1):
            cell_lat = max(-90.0, min(90.0, centre_lat + lat_step * height))
            cell_lon = (centre_lon + lon_step * width + 180) % 360 - 180
            cell = geohash(cell_lat, cell_lon, precision)
            if cell not in cells:
                cells.append(cell)
    return cells
