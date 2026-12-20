"""Wiring for the deployed app: reads environment variables, builds things once.

Lambda keeps a container warm between requests, so everything here is created
on the first request and reused after that.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config

from alaav.adapters.weather import OpenMeteo
from alaav.domain.policy import DispatchPolicy
from alaav.engine.services import NoWeather, Services, SystemClock, WeatherSource
from alaav.store.table import Table

# Policy numbers that can be changed per deployment without touching code.
# A demo sets short timers here; see docs/deploy.md.
_POLICY_OVERRIDES = {
    "ALAAV_SILENCE_LIMIT_S": "silence_limit_s",
    "ALAAV_VOLUNTEER_FRESH_S": "volunteer_fresh_s",
    "ALAAV_MERGE_RADIUS_M": "merge_radius_m",
}


@dataclass(frozen=True)
class Settings:
    table_name: str
    session_secret: str
    volunteer_join_code: str
    coordinator_code: str
    state_machine_arn: str


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings(
        table_name=os.environ["ALAAV_TABLE"],
        session_secret=os.environ["ALAAV_SESSION_SECRET"],
        volunteer_join_code=os.environ["ALAAV_VOLUNTEER_JOIN_CODE"],
        coordinator_code=os.environ["ALAAV_COORDINATOR_CODE"],
        state_machine_arn=os.environ.get("ALAAV_STATE_MACHINE_ARN", ""),
    )


@lru_cache(maxsize=1)
def services() -> Services:
    client = boto3.client(
        "dynamodb",
        # The contention test opens many connections at once.
        config=Config(max_pool_connections=64, retries={"max_attempts": 5, "mode": "standard"}),
    )
    table = Table(client, settings().table_name)
    clock = SystemClock()
    weather: WeatherSource = (
        OpenMeteo(table, clock) if os.environ.get("ALAAV_WEATHER", "on") == "on" else NoWeather()
    )
    return Services(table=table, clock=clock, weather=weather, policy=policy_from(os.environ))


@lru_cache(maxsize=1)
def stepfunctions() -> Any:
    return boto3.client("stepfunctions")


def policy_from(env: Mapping[str, str]) -> DispatchPolicy:
    """The default policy, with any overrides found in the environment."""
    policy = DispatchPolicy()
    changes: dict[str, Any] = {
        field_name: int(env[variable])
        for variable, field_name in _POLICY_OVERRIDES.items()
        if env.get(variable)
    }
    if env.get("ALAAV_ROUND_TIMEOUT_S"):
        timeout = int(env["ALAAV_ROUND_TIMEOUT_S"])
        changes["rounds"] = tuple(replace(rules, timeout_s=timeout) for rules in policy.rounds)
    return replace(policy, **changes)
