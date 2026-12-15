"""RFC 3339 instants with explicit offsets, and the local recording clock.

- ``captured_at`` is an *asserted* instant: it is validated and stored exactly
  as supplied, never rewritten to UTC or another format.
- ``recorded_utc`` is the service's own clock at the write transaction. It is
  a recording timestamp, not scientific event time, and like any wall clock it
  may be wrong; ordering uses the clock-independent ``commit_log.seq``.
- Nothing here guesses a timezone, invents an offset or converts a relative
  literal into an absolute instant.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .errors import PrimsError

_RFC3339_RE = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})", re.ASCII
)  # ASCII digits only (CAN-08)
_OFFSET_RE = re.compile(r"Z|[+-](\d{2}):(\d{2})", re.ASCII)


def parse_rfc3339(value: Any, field: str, code: str = "VAL_INVALID") -> datetime:
    """Validate an RFC 3339 instant with an explicit offset; return an aware
    datetime for comparison only (the caller stores the original string)."""
    if not isinstance(value, str) or _RFC3339_RE.fullmatch(value) is None:
        raise PrimsError(code, "instant must be RFC 3339 with an explicit offset", field=field)
    m = _RFC3339_RE.fullmatch(value)
    assert m is not None
    offset = m.group(8)
    if offset != "Z":
        hh, mm = int(offset[1:3]), int(offset[4:6])
        if hh > 23 or mm > 59:
            raise PrimsError(code, "invalid offset", field=field)
    frac = m.group(7) or ""
    # Python accepts at most 6 fractional digits; deeper precision is kept in the
    # stored literal but compared at microsecond resolution (never rounded up).
    frac6 = frac[:7]
    text = f"{m.group(1)}-{m.group(2)}-{m.group(3)}T{m.group(4)}:{m.group(5)}:{m.group(6)}{frac6}"
    text += "+00:00" if offset == "Z" else offset
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise PrimsError(code, "invalid calendar instant", field=field) from None
    if parsed.tzinfo is None:  # pragma: no cover - regex guarantees an offset
        raise PrimsError(code, "offset required", field=field)
    return parsed


def is_offset(value: Any) -> bool:
    if not isinstance(value, str) or _OFFSET_RE.fullmatch(value) is None:
        return False
    if value == "Z":
        return True
    return int(value[1:3]) <= 23 and int(value[4:6]) <= 59


def utc_now() -> str:
    """Recording timestamp (UTC, microseconds)."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def to_utc_micros(value: datetime) -> int:
    """Exact UTC microseconds since the epoch of an aware datetime."""
    delta = value - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds
