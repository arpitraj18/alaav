from __future__ import annotations

import os
from collections.abc import Iterator

import boto3
import pytest
from moto import mock_aws

from alaav.engine.services import Services
from alaav.store.schema import table_definition
from alaav.store.table import Table
from support import TABLE_NAME, FakeClock, FixedWeather, OneCallAtATime

# The mock never talks to AWS, but boto3 still wants to see credentials.
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def svc(clock: FakeClock) -> Iterator[Services]:
    """The engine wired to an in-memory DynamoDB, a clock we control and 6 C weather."""
    with mock_aws():
        client = boto3.client("dynamodb", region_name="ap-south-1")
        client.create_table(**table_definition(TABLE_NAME))
        yield Services(
            table=Table(OneCallAtATime(client), TABLE_NAME),
            clock=clock,
            weather=FixedWeather(6.0),
            pause=lambda seconds: None,  # no real waiting between lock retries
        )
