"""Checking what clients send before the engine sees it.

Each reader takes the parsed JSON body and returns clean values, or raises
InvalidInput with a message that can be shown to the person.
"""

from __future__ import annotations

import re
from typing import Any

from alaav.domain.models import NewReport, Outcome
from alaav.engine.errors import InvalidInput

Body = dict[str, Any]

_CLIENT_KEY = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_MAX_NOTE = 280
_MAX_NAME = 40
_MAX_PEOPLE = 20
_MAX_BLANKETS = 200


def new_report(body: Body) -> NewReport:
    return NewReport(
        client_key=client_key(body),
        lat=number(body, "lat", -90, 90),
        lon=number(body, "lon", -180, 180),
        people_count=whole(body, "people_count", 1, _MAX_PEOPLE, default=1),
        unresponsive=flag(body, "unresponsive"),
        child=flag(body, "child"),
        elderly=flag(body, "elderly"),
        note=text(body, "note", _MAX_NOTE),
    )


def client_key(body: Body) -> str:
    value = body.get("client_key")
    if not isinstance(value, str) or not _CLIENT_KEY.match(value):
        raise InvalidInput("client_key must be 8 to 64 letters, digits, '-' or '_'.")
    return value


def position(body: Body) -> tuple[float, float]:
    return number(body, "lat", -90, 90), number(body, "lon", -180, 180)


def blankets(body: Body, name: str = "blankets") -> int:
    return whole(body, name, 0, _MAX_BLANKETS, default=0)


def volunteer_name(body: Body) -> str:
    name = text(body, "name", _MAX_NAME)
    if not name:
        raise InvalidInput("Please give a name.")
    return name


def outcome(body: Body) -> Outcome:
    try:
        return Outcome(str(body.get("outcome", "")))
    except ValueError:
        options = ", ".join(option.value for option in Outcome)
        raise InvalidInput(f"outcome must be one of: {options}.") from None


def number(body: Body, name: str, low: float, high: float) -> float:
    value = body.get(name)
    # bool is a kind of int in Python; True must not pass as a latitude.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidInput(f"{name} must be a number.")
    if not low <= value <= high:
        raise InvalidInput(f"{name} must be between {low} and {high}.")
    return float(value)


def whole(body: Body, name: str, low: int, high: int, *, default: int) -> int:
    value = body.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInput(f"{name} must be a whole number.")
    if not low <= value <= high:
        raise InvalidInput(f"{name} must be between {low} and {high}.")
    return value


def flag(body: Body, name: str) -> bool:
    value = body.get(name, False)
    if not isinstance(value, bool):
        raise InvalidInput(f"{name} must be true or false.")
    return value


def text(body: Body, name: str, max_length: int) -> str:
    value = body.get(name, "")
    if not isinstance(value, str):
        raise InvalidInput(f"{name} must be text.")
    value = value.strip()
    if len(value) > max_length:
        raise InvalidInput(f"{name} can be at most {max_length} characters.")
    return value
