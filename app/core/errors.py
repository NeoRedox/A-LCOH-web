"""Centralized error sanitization for end-user surfaces.

Policy: error messages reaching the frontend must never reveal internal
structure (field names, file paths, SQL state, tracebacks). They must use
display labels and natural language.

How to use:
- Raise `UserFacingError("Electricity Price is required.")` from validation
  paths. The message is shown verbatim.
- Any other exception is replaced by a generic message + an 8-char reference
  id. The full traceback is logged with that id so operators can correlate.

Cyclomatic complexity: UserFacingError.__init__ = 1
Algorithmic complexity: every helper here is O(1)
"""
from __future__ import annotations

import logging
import secrets
from typing import Any


GENERIC_ERROR_TEMPLATE = (
    "We couldn't complete this request. Reference: {ref}. "
    "Please try again, or contact support if the problem persists."
)


class UserFacingError(Exception):
    """Exception whose message is safe to render verbatim to end users.

    The message MUST be:
    - In English (UI copy convention for /srv/docker apps).
    - Phrased with display labels, not internal field/variable names.
    - Free of file paths, SQL, JSON keys, or stack-trace context.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def make_reference_id() -> str:
    """Return an 8-char hex id used to correlate user-visible errors to logs.

    Not security-sensitive (no PII, not for auth); collision risk is acceptable
    because the id is short-lived and always paired with a log entry.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return secrets.token_hex(4)


def sanitize_exception(
    exc: BaseException,
    logger: logging.Logger,
    *,
    context: dict[str, Any] | None = None,
) -> tuple[str, str | None]:
    """Return (message_for_user, reference_id_or_none) for `exc`.

    - `UserFacingError`: message returned verbatim, no reference id.
    - Anything else: a generic message with a fresh reference id; the full
      exception is logged at ERROR level with that id and optional context.

    `context` is logged but never returned to the caller, so it cannot reach
    the frontend through this function.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if isinstance(exc, UserFacingError):
        return exc.message, None

    ref = make_reference_id()
    logger.error(
        "Sanitized exception ref=%s context=%r",
        ref,
        context or {},
        exc_info=exc,
    )
    return GENERIC_ERROR_TEMPLATE.format(ref=ref), ref
