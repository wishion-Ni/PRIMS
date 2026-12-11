"""Canonical JSON digests and strict, bounded parsing of untrusted JSON."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

# Bounds for untrusted proposal payloads (OP02). Exploration values, not tuned.
MAX_BYTES = 64 * 1024
MAX_DEPTH = 12
MAX_LIST_ITEMS = 200
MAX_OBJECT_KEYS = 64
MAX_STRING_CHARS = 4000
MAX_INT_DIGITS = 16  # 2**53 has 16 decimal digits; longer literals are never converted
INT_LIMIT = 2 ** 53


class StrictJSONError(ValueError):
    """Untrusted JSON violated a structural bound; nothing is coerced."""


def canonical_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def digest(obj: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(obj)).hexdigest()


def sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _reject_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise StrictJSONError(f"duplicate key: {key!r}")
        out[key] = value
    return out


def _reject_constant(name):
    raise StrictJSONError(f"non-finite number: {name}")


def _check_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise StrictJSONError(f"non-finite number: {text}")
    return value


def _check_int(text):
    """Bounded integer conversion: digit count is checked before int() runs, so an
    oversized literal is a typed rejection, never Python's own digit-limit ValueError.
    The global int_max_str_digits setting is not touched."""
    digits = text[1:] if text[:1] == "-" else text
    if len(digits) > MAX_INT_DIGITS:
        raise StrictJSONError("integer outside exact interchange range")
    value = int(text)
    if abs(value) > INT_LIMIT:
        raise StrictJSONError("integer outside exact interchange range")
    return value


def is_utf8_text(value: str) -> bool:
    """False for strings holding unpaired surrogates (e.g. JSON-escaped "\\ud800")."""
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        return False
    return True


def _check_string(value: str, what: str) -> None:
    if len(value) > MAX_STRING_CHARS:
        raise StrictJSONError(f"{what} too long")
    if not is_utf8_text(value):
        raise StrictJSONError(f"{what} contains an unpaired surrogate")


def _check_bounds(value: Any, depth: int = 0, max_list_items: int = MAX_LIST_ITEMS) -> None:
    if depth > MAX_DEPTH:
        raise StrictJSONError("nesting too deep")
    if isinstance(value, dict):
        if len(value) > MAX_OBJECT_KEYS:
            raise StrictJSONError("too many object keys")
        for key, item in value.items():
            _check_string(key, "key")
            _check_bounds(item, depth + 1, max_list_items)
    elif isinstance(value, list):
        if len(value) > max_list_items:
            raise StrictJSONError("list too long")
        for item in value:
            _check_bounds(item, depth + 1, max_list_items)
    elif isinstance(value, str):
        _check_string(value, "string")
    elif isinstance(value, int) and not isinstance(value, bool):
        if abs(value) > INT_LIMIT:
            raise StrictJSONError("integer outside exact interchange range")


def strict_loads(raw: bytes | str, max_bytes: int = MAX_BYTES, max_list_items: int = MAX_LIST_ITEMS) -> Any:
    """Parse untrusted JSON: size, duplicate keys, NaN/Infinity, bounded integers,
    depth/width bounds. Other callers (e.g. backup manifests) may widen size/list bounds."""
    if isinstance(raw, str):
        if not is_utf8_text(raw):
            raise StrictJSONError("payload contains an unpaired surrogate")
        data = raw.encode("utf-8")
    else:
        data = bytes(raw)
    if len(data) > max_bytes:
        raise StrictJSONError(f"payload exceeds {max_bytes} bytes")
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise StrictJSONError("payload is not valid UTF-8") from exc
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicates,
            parse_constant=_reject_constant,
            parse_float=_check_float,
            parse_int=_check_int,
        )
    except StrictJSONError:
        raise
    except json.JSONDecodeError as exc:
        raise StrictJSONError(f"malformed JSON: {exc.msg} at char {exc.pos}") from exc
    except (ValueError, RecursionError) as exc:  # any other conversion fault: typed, message not echoed
        raise StrictJSONError(f"malformed JSON: {type(exc).__name__}") from exc
    _check_bounds(value, 0, max_list_items)
    try:
        canonical_bytes(value)  # must re-serialize exactly; no later encoding surprises
    except (ValueError, TypeError) as exc:
        raise StrictJSONError(f"payload not canonically serializable: {type(exc).__name__}") from exc
    return value
