from __future__ import annotations

from typing import Any

from alaav.domain import priority


def assess(**facts: Any) -> priority.Priority:
    defaults: dict[str, Any] = {
        "unresponsive": False,
        "child": False,
        "elderly": False,
        "people_count": 1,
        "feels_like_c": None,
        "waited_s": 0,
    }
    return priority.assess(**{**defaults, **facts})


def test_nothing_known_is_normal_with_no_reasons() -> None:
    result = assess()
    assert (result.score, result.band, result.reasons) == (0, "NORMAL", {})


def test_an_unresponsive_person_on_a_cold_night_is_urgent() -> None:
    result = assess(unresponsive=True, feels_like_c=5.0)
    assert result.band == "URGENT"
    assert result.reasons == {"unresponsive": 60, "cold": 21}


def test_not_responding_is_urgent_even_when_the_weather_is_unknown() -> None:
    assert assess(unresponsive=True, feels_like_c=None).band == "URGENT"


def test_cold_alone_is_capped() -> None:
    assert assess(feels_like_c=-30.0).reasons["cold"] == priority.MAX_COLD_POINTS


def test_mild_weather_adds_nothing() -> None:
    assert "cold" not in assess(feels_like_c=15.0).reasons


def test_missing_weather_is_not_an_error() -> None:
    assert assess(elderly=True, feels_like_c=None).reasons == {"elderly": 15}


def test_waiting_raises_priority_up_to_a_limit() -> None:
    assert assess(waited_s=600).reasons["waiting"] == 5
    assert assess(waited_s=100_000).reasons["waiting"] == priority.MAX_WAITING_POINTS


def test_only_the_first_few_extra_people_count() -> None:
    assert assess(people_count=3).reasons["more_people"] == 10
    assert assess(people_count=20).reasons["more_people"] == 15
