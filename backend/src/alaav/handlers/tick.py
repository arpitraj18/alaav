"""Lambda entry point called by the case workflow (infra/case_workflow.asl.json).

Input:  {"case_id": "..."}
Output: {"done": bool, "wait_seconds": int}   the workflow sleeps that long, then calls again
"""

from __future__ import annotations

from typing import Any

from alaav import runtime
from alaav.engine import reconcile


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    result = reconcile.tick(runtime.services(), event["case_id"])
    return {"done": result.done, "wait_seconds": result.wait_seconds}
