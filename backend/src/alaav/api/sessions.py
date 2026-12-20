"""Signed session tokens for volunteers and coordinators.

A token is "payload.signature". The payload says who you are, your role, and
when the token stops working. The signature is an HMAC-SHA256 of the payload
made with a secret that only the server holds, so a token cannot be forged or
edited. This is the same idea as an HS256 JWT, written out with the standard
library to keep the Lambda package small.

docs/decisions/0004 explains why this is here instead of Amazon Cognito and
what would change for a real deployment.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass

VOLUNTEER = "volunteer"
COORDINATOR = "coordinator"
_LIFETIME_S = 16 * 3600  # one night shift, with room to spare


class NotSignedIn(Exception):
    """No token, a bad token, or an expired one."""


class WrongRole(Exception):
    """A valid token, but not for this part of the app."""


@dataclass(frozen=True)
class Session:
    subject: str  # the volunteer id, or "coordinator"
    role: str


def issue(secret: str, subject: str, role: str, now: int) -> str:
    claims = {"sub": subject, "role": role, "exp": now + _LIFETIME_S}
    payload = _encode(json.dumps(claims, separators=(",", ":")).encode())
    return f"{payload}.{_sign(secret, payload)}"


def verify(secret: str, token: str, now: int) -> Session:
    payload, _, signature = token.partition(".")
    # compare_digest takes the same time whether or not the strings match,
    # so the check leaks nothing about how close a guess was.
    if not signature or not codes_match(signature, _sign(secret, payload)):
        raise NotSignedIn("Please sign in again.")
    claims = json.loads(_decode(payload))
    if claims["exp"] < now:
        raise NotSignedIn("Your session has ended. Please sign in again.")
    return Session(subject=claims["sub"], role=claims["role"])


def codes_match(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


def _sign(secret: str, payload: str) -> str:
    return _encode(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
