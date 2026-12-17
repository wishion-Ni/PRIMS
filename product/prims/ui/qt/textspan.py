"""Exact source-span helpers (pure; no Qt import).

Service anchors count Unicode code points over the stored text. Qt text
positions count UTF-16 code units. A span is highlighted only when its quote
is verified against the exact displayed text; otherwise it is reported as not
located rather than approximated.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    quote: str


def parse_anchor(anchor: object) -> Span | None:
    if not isinstance(anchor, dict):
        return None
    start, end, quote = anchor.get("start"), anchor.get("end"), anchor.get("quote")
    if (type(start) is not int or type(end) is not int or not isinstance(quote, str)
            or start < 0 or end <= start):
        return None
    return Span(start, end, quote)


def verify(text: str, span: Span | None) -> bool:
    """True only when ``text[start:end]`` equals the quote exactly (code points)."""
    if span is None or not isinstance(text, str):
        return False
    return 0 <= span.start < span.end <= len(text) and text[span.start:span.end] == span.quote


def cp_to_utf16(text: str, index: int) -> int:
    """Map a code-point offset to a UTF-16 code-unit offset over the same text."""
    index = max(0, min(index, len(text)))
    return index + sum(1 for ch in text[:index] if ord(ch) > 0xFFFF)


def utf16_to_cp(text: str, units: int) -> int:
    """Map a UTF-16 code-unit offset back to a code-point offset (clamped)."""
    count = 0
    for i, ch in enumerate(text):
        if count >= units:
            return i
        count += 2 if ord(ch) > 0xFFFF else 1
    return len(text)


def qt_range(text: str, span: Span) -> tuple[int, int] | None:
    """UTF-16 [start, end) for a verified span, or None when it is not located."""
    if not verify(text, span):
        return None
    return cp_to_utf16(text, span.start), cp_to_utf16(text, span.end)


def span_from_selection(text: str, start_units: int, end_units: int) -> Span | None:
    """Build an exact code-point span from a UTF-16 selection over ``text``."""
    if end_units <= start_units:
        return None
    start = utf16_to_cp(text, start_units)
    end = utf16_to_cp(text, end_units)
    if end <= start:
        return None
    return Span(start, end, text[start:end])
