"""Safe, typed errors surfaced by the orchestration layer (no internal exception details leak to clients)."""

from __future__ import annotations


class WorkflowFailure(Exception):
    """A workflow step failed safely; the message is safe to send to the user."""


class WorkflowTimeoutError(WorkflowFailure):
    """The run exceeded its wall-clock budget."""


class RoleNotAllowedError(Exception):
    """The demo role is not allowed to perform this action (HTTP 403)."""


class WorkflowNotFoundError(Exception):
    """No checkpoint exists for the requested run or waiver (HTTP 404)."""


class WaiverDecisionConflictError(Exception):
    """The operations service rejected an approval/rejection transition (HTTP 409)."""

    def __init__(self, message: str, *, code: str = "decision_conflict", status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class InvalidDecisionError(Exception):
    """A decision request is invalid, for example a rejection without a comment (HTTP 400)."""

    def __init__(self, message: str, *, code: str = "validation_failed") -> None:
        super().__init__(message)
        self.code = code
