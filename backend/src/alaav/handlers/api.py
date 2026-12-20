"""Lambda entry point for every HTTP request."""

from __future__ import annotations

from typing import Any

from alaav.api.app import app, log


@log.inject_lambda_context
def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return app.resolve(event, context)
