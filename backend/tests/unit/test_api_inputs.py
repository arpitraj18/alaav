"""Session tokens, request checks and environment overrides. No table needed."""

from __future__ import annotations

from typing import Any

import pytest

from alaav import runtime
from alaav.api import requests, sessions
from alaav.domain.models import Outcome
from alaav.engine.errors import InvalidInput

SECRET = "a-test-secret-that-is-long-enough-000"
NOW = 1_766_000_000


# -- sessions ----------------------------------------------------------------------


def test_a_token_round_trips() -> None:
    token = sessions.issue(SECRET, "vol-1", sessions.VOLUNTEER, NOW)
    assert sessions.verify(SECRET, token, NOW + 60) == sessions.Session("vol-1", "volunteer")


def test_a_token_stops_working_after_its_lifetime() -> None:
    token = sessions.issue(SECRET, "vol-1", sessions.VOLUNTEER, NOW)
    with pytest.raises(sessions.NotSignedIn):
        sessions.verify(SECRET, token, NOW + 17 * 3600)


def test_an_edited_token_is_rejected() -> None:
    volunteer = sessions.issue(SECRET, "vol-1", sessions.VOLUNTEER, NOW)
    coordinator = sessions.issue(SECRET, "vol-1", sessions.COORDINATOR, NOW)
    # Swap in a payload that claims more, keeping the old signature.
    forged = coordinator.split(".")[0] + "." + volunteer.split(".")[1]
    with pytest.raises(sessions.NotSignedIn):
        sessions.verify(SECRET, forged, NOW)


def test_a_token_signed_with_another_secret_is_rejected() -> None:
    token = sessions.issue("some-other-secret", "vol-1", sessions.VOLUNTEER, NOW)
    with pytest.raises(sessions.NotSignedIn):
        sessions.verify(SECRET, token, NOW)


@pytest.mark.parametrize("junk", ["", "abc", "a.b", "....", "no-dot-here"])
def test_junk_is_rejected(junk: str) -> None:
    with pytest.raises(sessions.NotSignedIn):
        sessions.verify(SECRET, junk, NOW)


# -- request checks ------------------------------------------------------------------


def _report(**changes: Any) -> dict[str, Any]:
    return {"client_key": "abcdef123456", "lat": 25.61, "lon": 85.14, **changes}


def test_a_minimal_report_gets_sensible_defaults() -> None:
    report = requests.new_report(_report())
    assert (report.people_count, report.unresponsive, report.note) == (1, False, "")


@pytest.mark.parametrize(
    "changes",
    [
        {"lat": 91},
        {"lon": "85.14"},
        {"lat": True},
        {"people_count": 0},
        {"people_count": 2.5},
        {"unresponsive": "yes"},
        {"note": "x" * 281},
        {"client_key": "short"},
        {"client_key": "has spaces in it"},
    ],
)
def test_bad_reports_are_refused_with_a_message(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidInput) as refusal:
        requests.new_report(_report(**changes))
    assert str(refusal.value)


def test_outcome_must_be_one_we_know() -> None:
    assert requests.outcome({"outcome": "BLANKET_GIVEN"}) is Outcome.BLANKET_GIVEN
    with pytest.raises(InvalidInput):
        requests.outcome({"outcome": "TELEPORTED"})
    with pytest.raises(InvalidInput):
        requests.outcome({})


# -- policy overrides ----------------------------------------------------------------


def test_policy_defaults_when_nothing_is_set() -> None:
    assert runtime.policy_from({}) == runtime.DispatchPolicy()


def test_empty_values_are_treated_as_unset() -> None:
    env = {"ALAAV_SILENCE_LIMIT_S": "", "ALAAV_ROUND_TIMEOUT_S": ""}
    assert runtime.policy_from(env) == runtime.DispatchPolicy()


def test_overrides_are_applied() -> None:
    policy = runtime.policy_from({"ALAAV_SILENCE_LIMIT_S": "45", "ALAAV_ROUND_TIMEOUT_S": "20"})
    assert policy.silence_limit_s == 45
    assert {rules.timeout_s for rules in policy.rounds} == {20}
    assert policy.rounds[0].radius_m == 1000  # everything else is untouched
