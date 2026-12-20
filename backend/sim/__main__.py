"""Run a simulated night from the command line.

    cd backend
    python -m sim                 # the default scenario
    python -m sim --seed 3 --minutes 180 --volunteers 6

Needs the dev requirements (it uses an in-memory DynamoDB). No AWS account.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace

import boto3
from moto import mock_aws

from alaav.engine.services import Services
from alaav.store.schema import table_definition
from alaav.store.table import Table
from sim.night import Scenario, SimClock, run

_ASSUMED_FEELS_LIKE_C = 6.0


class _FixedWeather:
    def feels_like_c(self, lat: float, lon: float) -> float | None:
        return _ASSUMED_FEELS_LIKE_C


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulate a night of reports and volunteers.")
    for name in ("seed", "minutes", "volunteers", "sightings"):
        parser.add_argument(f"--{name}", type=int)
    chosen = {name: value for name, value in vars(parser.parse_args()).items() if value is not None}
    scenario = replace(Scenario(), **chosen)

    os.environ.setdefault("AWS_ACCESS_KEY_ID", "simulation")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "simulation")
    with mock_aws():
        client = boto3.client("dynamodb", region_name="ap-south-1")
        client.create_table(**table_definition("alaav-sim"))
        clock = SimClock()
        svc = Services(
            table=Table(client, "alaav-sim"),
            clock=clock,
            weather=_FixedWeather(),
            pause=lambda seconds: None,
        )
        result = run(svc, clock, scenario)

    print(result.summary())
    for violation in result.violations:
        print("  VIOLATION:", violation)
    return 1 if result.violations else 0


if __name__ == "__main__":
    sys.exit(main())
