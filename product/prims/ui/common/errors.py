"""Sanitized user-facing errors for the bounded WP06 workspace.

No exception text, payload value, identifier or secret is forwarded by default.
Typed PrimsError fields are already safe; a small code-to-message map improves
readability without exposing lower-layer detail.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from prims.core.errors import PrimsError


@dataclass(frozen=True)
class UserError:
    code: str
    message: str
    outcome: str | None = None
    retryable: bool = False
    user_action: str | None = None
    path: str | None = None

    def as_dict(self) -> dict:
        out = {"code": self.code, "message": self.message}
        for name in ("outcome", "retryable", "user_action", "path"):
            value = getattr(self, name)
            if value is not None:
                out[name] = value
        return out


class WorkspaceError(Exception):
    """A local application-coordination refusal, not a service/DB write."""

    def __init__(self, message: str, *, code: str = "UI_INPUT",
                 user_action: str = "edit") -> None:
        self.code = code
        self.message = message
        self.user_action = user_action
        super().__init__(message)


_MESSAGES = {
    "AUTH_NOT_FOUND_OR_DENIED": "Current authority is missing or denied for this operation.",
    "CAP_SCOPE_DENIED": "Authority is missing or denied for this capture.",
    "CAP_PAYLOAD_TOO_LARGE": "The note exceeds the supported capture size.",
    "CAP_NOT_DURABLE": "The capture could not be confirmed durable. Retry the same operation.",
    "CAP_OPERATION_CONFLICT": "This capture operation identity is already bound to different content.",
    "REV_STALE_GROUP": "The proposal or group changed. The current authorized state was reloaded; retry the action.",
    "APPR_DIGEST_MISMATCH": "The required review acknowledgments or current bindings did not match.",
    "APPR_STALE": "An active approval already exists for this group.",
    "GROUP_REJECTED_LOCKED": "The group is rejected and locked until it is reopened.",
    "GROUP_IDENTITY_MISMATCH": "The proposal or group identity changed. The current authorized state was reloaded.",
    "GROUP_SEMANTIC": "The group content is not valid for this action.",
    "GROUP_ANCHOR": "The group has an invalid or missing source anchor.",
    "GROUP_REF_UNAVAILABLE": "A required identity is not in the disclosed candidate snapshot.",
    "GROUP_TRUSTED_CONTEXT": "A trusted-context reference is not available.",
    "ADM_GROUP_ALREADY_ADMITTED": "The group is already admitted.",
    "ADM_STALE_BASE": "Admission bindings are stale; refresh the review state.",
    "ADM_APPROVAL_MISMATCH": "The approval does not bind this group revision.",
    "ADM_AUTHORITY_REVOKED": "Current admission authority is missing or was revoked.",
    "REQ_CONTEXT_STALE": "The source or catalog changed after the request was prepared.",
    "REQ_NOT_SENDABLE": "The prepared request cannot be dispatched in its current state.",
    "NO_REVIEWABLE_GROUP": "Every group is blocked; no proposal was created.",
    "OP_UNKNOWN_OUTCOME": "The operation outcome is unknown. Check the operation instead of blindly resubmitting.",
    "OP_IN_PROGRESS": "The operation is still in progress. Check again shortly.",
    "OP_CONFLICT": "The operation identity conflicts with an existing operation.",
    "WP_NOT_IMPLEMENTED": "This operation is not implemented at the current checkpoint.",
    "STORE_LOCKED": "The synthetic store is locked by another writer.",
    "STORE_NOT_WRITABLE": "The synthetic store is not writable in its current state.",
    "QRY_INVALID": "The query is outside the supported bounds.",
    "VAL_INVALID": "A supplied value is invalid.",
}

_GENERIC = "The operation was refused."


def sanitize_error(exc: BaseException) -> UserError:
    """Return a bounded, safe user-facing error; never forward raw exception text."""
    if isinstance(exc, WorkspaceError):
        return UserError(code=exc.code, message=exc.message, outcome="rejected",
                         retryable=False, user_action=exc.user_action)
    if isinstance(exc, PrimsError):
        message = _MESSAGES.get(exc.code, _GENERIC)
        detail = getattr(exc, "detail", {}) or {}
        path = detail.get("path") if isinstance(detail, dict) else None
        if isinstance(path, str) and not _safe_locator(path):
            path = None
        return UserError(code=exc.code, message=message, outcome=exc.outcome,
                         retryable=exc.retryable, user_action=exc.user_action,
                         path=path)
    # Do not include type message or repr: an arbitrary exception can carry values.
    return UserError(code="UI_UNEXPECTED",
                     message="An unexpected workspace error occurred. No success is implied.",
                     outcome="failed", retryable=False, user_action="none")


def _safe_locator(text: str) -> bool:
    return 0 < len(text) <= 120 and all(ch.isascii() and (ch.isalnum() or ch in "_.$[]:-")
                                        for ch in text)
