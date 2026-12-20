"""A short simulated night, with the table checked for consistency throughout.

Kept small so the test suite stays quick. `python -m sim` runs a longer one.
"""

from __future__ import annotations

import boto3
import pytest
from moto import mock_aws

from alaav.engine.services import Services
from alaav.store.schema import table_definition
from alaav.store.table import Table
from sim.night import NightResult, Scenario, SimClock, run
from support import TABLE_NAME, FixedWeather

SHORT_NIGHT = Scenario(minutes=40, volunteers=6, sightings=12)


def play(scenario: Scenario) -> NightResult:
    with mock_aws():
        client = boto3.client("dynamodb", region_name="ap-south-1")
        client.create_table(**table_definition(TABLE_NAME))
        clock = SimClock()
        svc = Services(
            table=Table(client, TABLE_NAME),
            clock=clock,
            weather=FixedWeather(6.0),
            pause=lambda seconds: None,
        )
        return run(svc, clock, scenario)


@pytest.mark.parametrize("seed", [1, 2])
def test_a_messy_night_never_breaks_an_invariant(seed: int) -> None:
    result = play(Scenario(**{**SHORT_NIGHT.__dict__, "seed": seed}))

    assert result.violations == []
    assert result.invariant_checks >= 20
    # Two sightings that happen to fall in one map cell share a case.
    assert 0 < result.cases_opened <= SHORT_NIGHT.sightings
    assert result.reports_sent == result.cases_opened + result.reports_merged
    assert result.resolved > 0


def test_the_same_seed_plays_out_the_same_way() -> None:
    tiny = Scenario(minutes=15, volunteers=4, sightings=5, seed=11)

    first, second = play(tiny), play(tiny)

    assert first.seconds_to_first_assignment == second.seconds_to_first_assignment
    assert first.resolved == second.resolved
