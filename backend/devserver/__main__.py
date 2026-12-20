"""The whole backend on your laptop, for building and trying the frontend.

    cd backend
    python -m devserver            # serves http://localhost:8787
    python -m devserver --fast     # short timers, to watch re-dispatch happen

What is real: the engine, the API routes and every rule. It is the same code
that runs on AWS.

What is a stand-in: DynamoDB (held in memory, gone when the server stops) and
Step Functions (a thread that ticks each active case). Nothing here touches
an AWS account.
"""

from __future__ import annotations

import argparse
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import boto3
from moto import mock_aws

from alaav import runtime
from alaav.adapters.weather import OpenMeteo
from alaav.api.app import app
from alaav.domain.models import ACTIVE_STATUSES
from alaav.engine import reconcile
from alaav.engine.services import NoWeather, Services, SystemClock, WeatherSource
from alaav.store import cases
from alaav.store.schema import table_definition
from alaav.store.table import Table

TABLE = "alaav-local"
JOIN_CODE = "warm-hands"
COORDINATOR_CODE = "night-desk-42"

_CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "authorization, content-type",
    "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
}


class _OneCallAtATime:
    """The in-memory DynamoDB is not safe to call from several threads at once.
    Real DynamoDB applies each request atomically; this lock gives the stand-in
    the same property."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._lock = threading.Lock()

    def __getattr__(self, name: str) -> Any:
        method = getattr(self._client, name)

        def call(*args: Any, **kwargs: Any) -> Any:
            with self._lock:
                return method(*args, **kwargs)

        return call


class _LambdaContext:
    function_name = "alaav-local"
    memory_limit_in_mb = 512
    invoked_function_arn = "arn:aws:lambda:local:000000000000:function:alaav-local"
    aws_request_id = "local"


class _Handler(BaseHTTPRequestHandler):
    """Turns each HTTP request into the event API Gateway would send, and back."""

    def _serve(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length).decode() if length else None
        path, _, query = self.path.partition("?")
        event = {
            "version": "2.0",
            "routeKey": "$default",
            "rawPath": path,
            "rawQueryString": query,
            "headers": {name.lower(): value for name, value in self.headers.items()},
            "requestContext": {
                "http": {"method": self.command, "path": path, "sourceIp": self.client_address[0]},
                "requestId": "local",
                "stage": "$default",
            },
            "body": body,
            "isBase64Encoded": False,
        }
        response = app.resolve(event, _LambdaContext())
        payload = (response.get("body") or "").encode()
        self.send_response(response["statusCode"])
        for name, value in {**response.get("headers", {}), **_CORS}.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self) -> None:  # the name is fixed by http.server
        self.send_response(204)
        for name, value in _CORS.items():
            self.send_header(name, value)
        self.end_headers()

    do_GET = do_POST = do_PUT = _serve

    def log_message(self, format: str, *args: Any) -> None:
        if self.command in ("POST", "PUT") and "/me/location" not in self.path:
            print(f"  {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")


def _tick_cases_forever(svc: Services) -> None:
    """Stands in for the Step Functions workflow: look at each active case when it is due."""
    due: dict[str, int] = {}
    while True:
        time.sleep(1)
        now = svc.clock.now()
        active = [
            case.case_id
            for status in ACTIVE_STATUSES
            for case in cases.with_status(svc.table, "live", status)
        ]
        for case_id in active:
            if due.get(case_id, 0) > now:
                continue
            try:
                result = reconcile.tick(svc, case_id)
            except Exception as error:  # keep ticking the other cases
                print(f"  tick failed for {case_id}: {error}")
                continue
            due[case_id] = now + result.wait_seconds
        for case_id in set(due) - set(active):
            del due[case_id]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Alaav's backend locally.")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--fast", action="store_true", help="20 s rounds, 45 s silence limit")
    parser.add_argument("--no-weather", action="store_true", help="do not call Open-Meteo")
    args = parser.parse_args()

    os.environ.setdefault("AWS_ACCESS_KEY_ID", "local")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "local")
    os.environ.setdefault("POWERTOOLS_LOG_LEVEL", "WARNING")
    mock_aws().start()
    client = boto3.client("dynamodb", region_name="ap-south-1")
    client.create_table(**table_definition(TABLE))

    table = Table(_OneCallAtATime(client), TABLE)
    clock = SystemClock()
    weather: WeatherSource = NoWeather() if args.no_weather else OpenMeteo(table, clock)
    timers = {"ALAAV_ROUND_TIMEOUT_S": "20", "ALAAV_SILENCE_LIMIT_S": "45"} if args.fast else {}
    svc = Services(table=table, clock=clock, weather=weather, policy=runtime.policy_from(timers))

    # Point the API at these local services instead of reading AWS settings.
    runtime.services = lambda: svc
    runtime.settings = lambda: runtime.Settings(
        table_name=TABLE,
        session_secret="local-secret-not-for-production-use-0000",
        volunteer_join_code=JOIN_CODE,
        coordinator_code=COORDINATOR_CODE,
        state_machine_arn="",
    )

    threading.Thread(target=_tick_cases_forever, args=(svc,), daemon=True).start()
    print(f"Alaav backend at http://localhost:{args.port}  (in memory; stops when you stop it)")
    print(f"  volunteer join code:  {JOIN_CODE}")
    print(f"  coordinator code:     {COORDINATOR_CODE}")
    if args.fast:
        print("  fast timers: 20 s offer rounds, 45 s silence limit")
    ThreadingHTTPServer(("0.0.0.0", args.port), _Handler).serve_forever()


if __name__ == "__main__":
    main()
