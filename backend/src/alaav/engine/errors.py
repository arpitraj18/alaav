"""What can go wrong from a user's point of view. The API turns these into HTTP codes."""

from __future__ import annotations


class DomainError(Exception):
    code = "error"


class NotFound(DomainError):
    code = "not_found"


class InvalidInput(DomainError):
    code = "invalid_input"


class NotAllowed(DomainError):
    """The request makes sense, but not in the current state."""

    code = "not_allowed"


class AlreadyTaken(NotAllowed):
    """Another volunteer accepted the case first, or the offer has ended."""

    code = "already_taken"


class VolunteerBusy(NotAllowed):
    code = "volunteer_busy"


class TooBusy(DomainError):
    """We kept losing the race to write. Nothing was changed; trying again is safe."""

    code = "too_busy"
