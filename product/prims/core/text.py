"""Exact text handling: Unicode scalar checks, strict UTF-8, code-point anchors.

Rules (DS-10 §2.4, SC §1 rule 10, UI-CAP-01):

- Text is stored exactly as received. No Unicode normalization (NFC/NFKC),
  no newline conversion, no trimming, no NBSP/space folding, no BOM stripping.
- Lengths and anchors count Unicode scalar values (code points). Python ``str``
  indexes code points; a string containing a lone surrogate is never scalar
  text and is rejected.
- An anchor ``{start, end, quote}`` is valid only when ``start``/``end`` are
  exact integers (never booleans), ``0 <= start < end <= len(text)`` and
  ``quote == text[start:end]``. A fabricated quote or offset is rejected.
- ``anchor_digest = digest("prims.review.anchor/1", {start, end, quote})``.
- Strict UTF-8 decoding of external bytes is lossless: ``decoded.encode()``
  reproduces the input bytes exactly (a leading U+FEFF is kept as a character).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .canonical import digest, is_scalar_text
from .errors import PrimsError

#: DS-10 §3.3 capture text limit, in Unicode scalar values.
CAPTURE_TEXT_LIMIT = 20000
#: DS-10 §3.3 string field limit.
STRING_FIELD_LIMIT = 4000


def require_text(value: Any, field: str, *, max_len: int = STRING_FIELD_LIMIT, allow_empty: bool = False,
                 code: str = "VAL_INVALID") -> str:
    """Accept only scalar text within bounds; never transform it."""
    if not isinstance(value, str):
        raise PrimsError(code, "text required", field=field)
    if not is_scalar_text(value):
        raise PrimsError(code, "text contains an unpaired surrogate", field=field)
    if not allow_empty and value == "":
        raise PrimsError(code, "text must not be empty", field=field)
    if len(value) > max_len:
        raise PrimsError(code, "text too long", field=field, limit=max_len)
    return value


def decode_utf8_exact(data: bytes) -> str:
    """Strictly decode external bytes as UTF-8; the result re-encodes to the
    identical bytes. Raises ``CAP_UNSUPPORTED_ENCODING`` otherwise."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise PrimsError("CAP_UNSUPPORTED_ENCODING", "bytes required")
    raw = bytes(data)
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise PrimsError("CAP_UNSUPPORTED_ENCODING", "input bytes are not valid UTF-8") from None
    if text.encode("utf-8") != raw:  # defensive: strict UTF-8 is a bijection here
        raise PrimsError("CAP_UNSUPPORTED_ENCODING", "input bytes do not round-trip")
    return text


@dataclass(frozen=True)
class Anchor:
    start: int
    end: int
    quote: str

    def as_wire(self) -> dict:
        return {"start": self.start, "end": self.end, "quote": self.quote}

    @property
    def digest(self) -> str:
        return anchor_digest(self.start, self.end, self.quote)


def _is_exact_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parse_anchor(value: Any, field: str = "anchor", code: str = "VAL_INVALID") -> Anchor:
    """Shape check of a wire anchor object (exactly ``start``, ``end``, ``quote``)."""
    if not isinstance(value, Mapping) or set(value.keys()) != {"start", "end", "quote"}:
        raise PrimsError(code, "anchor must have exactly start, end, quote", field=field)
    start, end, quote = value["start"], value["end"], value["quote"]
    if not _is_exact_int(start) or not _is_exact_int(end):
        raise PrimsError(code, "anchor offsets must be integers", field=field)
    if not isinstance(quote, str) or not is_scalar_text(quote) or quote == "":
        raise PrimsError(code, "anchor quote must be non-empty scalar text", field=field)
    if not (0 <= start < end):
        raise PrimsError(code, "anchor range invalid", field=field)
    return Anchor(start, end, quote)


def check_anchor(text: str, anchor: Anchor, field: str = "anchor", code: str = "VAL_INVALID") -> Anchor:
    """Verify an anchor against the exact stored text (code points, no normalization)."""
    if anchor.end > len(text):
        raise PrimsError(code, "anchor outside source text", field=field)
    if text[anchor.start:anchor.end] != anchor.quote:
        raise PrimsError(code, "anchor quote does not match source text", field=field)
    if anchor.end - anchor.start != len(anchor.quote):
        raise PrimsError(code, "anchor length mismatch", field=field)
    return anchor


def anchor_digest(start: int, end: int, quote: str) -> str:
    return digest("prims.review.anchor/1", {"start": start, "end": end, "quote": quote})


def find_anchor(text: str, quote: str, occurrence: int = 0) -> Anchor:
    """Locate the ``occurrence``-th exact occurrence of ``quote`` (test/CLI helper)."""
    if not quote:
        raise PrimsError("VAL_INVALID", "empty quote", field="quote")
    index = -1
    for _ in range(occurrence + 1):
        index = text.find(quote, index + 1)
        if index < 0:
            raise PrimsError("VAL_INVALID", "quote not found", field="quote")
    return Anchor(index, index + len(quote), quote)
