"""Starting the Step Functions execution that keeps ticking a case."""

from __future__ import annotations

import json
from contextlib import suppress
from typing import Any


def start_case_workflow(stepfunctions: Any, state_machine_arn: str, case_id: str) -> None:
    """Start the tick loop for a case. Safe to call more than once for the same case.

    The execution is named after the case. Step Functions refuses a second
    execution with the same name, so a redelivered stream record cannot start
    two loops.
    """
    with suppress(stepfunctions.exceptions.ExecutionAlreadyExists):
        stepfunctions.start_execution(
            stateMachineArn=state_machine_arn,
            name=case_id,
            input=json.dumps({"case_id": case_id}),
        )
