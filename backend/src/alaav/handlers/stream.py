"""Lambda entry point fed by the table's change stream.

When a new case appears in the table, start its workflow. Doing this from the
stream, instead of from the request that created the case, means a case can
never be saved without its workflow eventually starting: if this function
fails, the stream delivers the record again. (This is the "outbox" pattern.)

The stream filter in infra/template.yaml only lets through inserts of live
cases, so every record here is one.
"""

from __future__ import annotations

from typing import Any

from alaav import runtime
from alaav.adapters.workflow import start_case_workflow


def handler(event: dict[str, Any], context: Any) -> None:
    arn = runtime.settings().state_machine_arn
    for record in event["Records"]:
        case_id = record["dynamodb"]["NewImage"]["case_id"]["S"]
        start_case_workflow(runtime.stepfunctions(), arn, case_id)
