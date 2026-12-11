"""Canonical JSON profile ``prims.canonical/python-sorted-json/1`` and digests.

Exact rules (DS-10 §3.1–§3.2):

- UTF-8, no BOM; ``ensure_ascii=False``; separators ``,``/``:``; keys sorted
  by Unicode code point; no Unicode normalization; no duplicate keys; no
  unpaired surrogates; control characters JSON-escaped (Python ``json``
  behaviour, which defines this profile — it is **not** RFC 8785 JCS).
- Logical types: ``null``, boolean, string, array, object, integer with
  ``|n| <= 2**53``. No floats anywhere (rejected, never coerced). A Python
  ``bool`` is never accepted where an integer is required by a typed check;
  in generic JSON it is serialized as ``true``/``false`` and is never turned
  into ``1``/``0``.
- ``digest(domain, value) = "sha256:" || SHA-256(domain_utf8 || "\\n" ||
  canonical_bytes(value))``.
- ``raw_sha256(bytes) = "sha256:" || SHA-256(bytes)`` — byte identity only.

Canonicalization never repairs or normalizes valid content. Parsing of
untrusted input is bounded *before* the decoder runs (size, nesting depth)
so maliciously structured input yields a typed rejection, not a crash.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable

from .errors import CanonicalError

CANONICAL_PROFILE = "prims.canonical/python-sorted-json/1"
INT_LIMIT = 2 ** 53
_MAX_INT_DIGITS = len(str(INT_LIMIT))  # 16; longer literals are never converted

#: Digest domains defined by DS-10 §3.2 (wire/logical bindings).
WIRE_DIGEST_DOMAINS = frozenset({
    "prims.capture.request/1",
    "prims.catalog/1",
    "prims.request.context/1",
    "prims.request.authority/1",
    "prims.proposal.payload/1",
    "prims.review.group/1",
    "prims.review.anchor/1",
    "prims.approval/1",
    "prims.admission.operation/1",
    "prims.admission.receipt/1",
})

#: Physical-only integrity digests (SC §1 rule 11). They never appear in a
#: DS-09/10 binding and always use the ``prims.store.`` prefix.
STORE_DIGEST_DOMAINS = frozenset({
    "prims.store.approval_ack/1",      # SC §9.1
    "prims.store.capture_receipt/1",   # WP01 capture receipt (DS-09 ack shape)
    "prims.store.manual_receipt/1",    # WP01 manual create/revise receipt
    "prims.store.local_receipt/1",     # WP01 genesis/catalog/grant/actor receipts
    "prims.store.operation_payload/1",  # WP01 local operation payloads
    "prims.store.semantic/1",          # reserved: semantic fingerprint (I-2)
})

DIGEST_DOMAINS = WIRE_DIGEST_DOMAINS | STORE_DIGEST_DOMAINS


@dataclass(frozen=True)
class Limits:
    """Bounds for strict parsing (DS-10 §3.3 V1 defaults)."""

    max_bytes: int = 64 * 1024
    max_depth: int = 12          # number of nested containers; root container = 1
    max_object_keys: int = 64
    max_list_items: int = 200
    max_string: int = 4000       # Unicode scalar values per string (keys included)


V1_LIMITS = Limits()


# ---------------------------------------------------------------------------
# Canonical serialization

def _check_canonical(value: Any, depth: int, limits: Limits | None) -> None:
    if value is None or value is True or value is False:
        return
    if isinstance(value, str):
        _check_str(value, limits)
        return
    if isinstance(value, int):  # bool handled above
        if abs(value) > INT_LIMIT:
            raise CanonicalError("CANON_INT_RANGE", "integer outside |n| <= 2^53")
        return
    if isinstance(value, float):
        raise CanonicalError("CANON_FLOAT_FORBIDDEN", "floating-point values are not permitted")
    if isinstance(value, list):
        if limits is not None:
            if depth + 1 > limits.max_depth:
                raise CanonicalError("CANON_DEPTH", "nesting too deep", limit=limits.max_depth)
            if len(value) > limits.max_list_items:
                raise CanonicalError("CANON_SIZE", "list too long", limit=limits.max_list_items)
        for item in value:
            _check_canonical(item, depth + 1, limits)
        return
    if isinstance(value, dict):
        if limits is not None:
            if depth + 1 > limits.max_depth:
                raise CanonicalError("CANON_DEPTH", "nesting too deep", limit=limits.max_depth)
            if len(value) > limits.max_object_keys:
                raise CanonicalError("CANON_SIZE", "too many object keys", limit=limits.max_object_keys)
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalError("CANON_UNSUPPORTED_TYPE", "object keys must be strings")
            _check_str(key, limits)
            _check_canonical(item, depth + 1, limits)
        return
    raise CanonicalError("CANON_UNSUPPORTED_TYPE", "unsupported value type")


def _check_str(value: str, limits: Limits | None) -> None:
    if not is_scalar_text(value):
        raise CanonicalError("CANON_SURROGATE", "string contains an unpaired surrogate")
    if limits is not None and len(value) > limits.max_string:
        raise CanonicalError("CANON_SIZE", "string too long", limit=limits.max_string)


def canonical_bytes(value: Any, limits: Limits | None = None) -> bytes:
    """Exact canonical bytes of a logical value. ``limits`` optionally
    enforces V1 bounds on the value as well (the encoding itself is the same)."""
    _check_canonical(value, 0, limits)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def canonical_text(value: Any, limits: Limits | None = None) -> str:
    return canonical_bytes(value, limits).decode("utf-8")


def _check_domain(domain: str) -> None:
    if domain not in DIGEST_DOMAINS:
        raise CanonicalError("CANON_UNSUPPORTED_TYPE", "unregistered digest domain")


def digest(domain: str, value: Any) -> str:
    """Domain-separated digest of a canonical logical value (DS-10 §3.2)."""
    _check_domain(domain)
    h = hashlib.sha256()
    h.update(domain.encode("utf-8"))
    h.update(b"\n")
    h.update(canonical_bytes(value))
    return "sha256:" + h.hexdigest()


def digest_canonical_text(domain: str, text: str) -> str:
    """Digest over already-canonical text, after verifying it *is* canonical.

    Used to recompute digests of stored canonical rows without trusting that the
    stored text was canonical: a noncanonical row is rejected, never repaired.
    """
    value = strict_loads(text.encode("utf-8"), Limits(max_bytes=16 * 1024 * 1024, max_depth=64,
                                                       max_object_keys=100000, max_list_items=1000000,
                                                       max_string=10 ** 7))
    if canonical_text(value) != text:
        raise CanonicalError("CANON_UNSUPPORTED_TYPE", "stored text is not canonical")
    return digest(domain, value)


def raw_sha256(data: bytes) -> str:
    """Byte-identity hash (not a logical digest, proves nothing else)."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise CanonicalError("CANON_UNSUPPORTED_TYPE", "raw_sha256 requires bytes")
    return "sha256:" + hashlib.sha256(bytes(data)).hexdigest()


def text_sha256(text: str) -> str:
    """SHA-256 of the exact UTF-8 encoding of scalar text (DS-10 ``text_sha256``)."""
    if not isinstance(text, str) or not is_scalar_text(text):
        raise CanonicalError("CANON_SURROGATE", "text is not valid Unicode scalar text")
    return raw_sha256(text.encode("utf-8"))


def is_digest_string(value: Any) -> bool:
    return (isinstance(value, str) and len(value) == 71 and value.startswith("sha256:")
            and all(c in "0123456789abcdef" for c in value[7:]))


# ---------------------------------------------------------------------------
# Strict bounded parsing of untrusted JSON

def is_scalar_text(value: str) -> bool:
    """True when ``value`` contains only Unicode scalar values (no surrogates)."""
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        return False
    return True


def _prescan(data: bytes, limits: Limits) -> None:
    """Bound nesting depth before the recursive decoder runs."""
    depth = 0
    in_string = False
    escape = False
    for byte in data:
        if in_string:
            if escape:
                escape = False
            elif byte == 0x5C:  # backslash
                escape = True
            elif byte == 0x22:  # quote
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):  # [ {
            depth += 1
            if depth > limits.max_depth:
                raise CanonicalError("CANON_DEPTH", "nesting too deep", limit=limits.max_depth)
        elif byte in (0x5D, 0x7D):
            depth -= 1


def _pairs_hook(pairs: Iterable[tuple[str, Any]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise CanonicalError("CANON_DUPLICATE_KEY", "duplicate object key")
        out[key] = value
    return out


def _reject_constant(_name: str):
    raise CanonicalError("CANON_FLOAT_FORBIDDEN", "non-finite numbers are not permitted")


def _reject_float(_text: str):
    raise CanonicalError("CANON_FLOAT_FORBIDDEN", "floating-point values are not permitted")


def _parse_int(text: str) -> int:
    digits = text[1:] if text.startswith("-") else text
    if len(digits) > _MAX_INT_DIGITS:
        raise CanonicalError("CANON_INT_RANGE", "integer outside |n| <= 2^53")
    value = int(text)
    if abs(value) > INT_LIMIT:
        raise CanonicalError("CANON_INT_RANGE", "integer outside |n| <= 2^53")
    return value


def strict_loads(raw: bytes, limits: Limits = V1_LIMITS) -> Any:
    """Parse untrusted JSON bytes under the canonical profile and bounds.

    Rejects (never repairs): non-bytes input, BOM, invalid UTF-8, oversize,
    excessive nesting, duplicate keys, floats/NaN/Infinity, out-of-range or
    over-long integers, lone surrogates (including escaped ``\\ud800``),
    oversize strings/objects/arrays and malformed syntax.
    """
    if isinstance(raw, str) or not isinstance(raw, (bytes, bytearray, memoryview)):
        raise CanonicalError("JSON_ENCODING", "input must be UTF-8 bytes")
    data = bytes(raw)
    if len(data) > limits.max_bytes:
        raise CanonicalError("CANON_SIZE", "payload too large", limit=limits.max_bytes)
    if data.startswith(b"\xef\xbb\xbf"):
        raise CanonicalError("JSON_ENCODING", "byte order mark is not permitted")
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise CanonicalError("JSON_ENCODING", "payload is not valid UTF-8") from None
    _prescan(data, limits)
    try:
        value = json.loads(text, object_pairs_hook=_pairs_hook, parse_constant=_reject_constant,
                           parse_float=_reject_float, parse_int=_parse_int)
    except CanonicalError:
        raise
    except json.JSONDecodeError:
        raise CanonicalError("JSON_MALFORMED", "malformed JSON") from None
    except (ValueError, RecursionError, OverflowError):
        raise CanonicalError("JSON_MALFORMED", "malformed JSON") from None
    _check_canonical(value, 0, limits)
    return value


def loads_canonical(raw: bytes, limits: Limits = V1_LIMITS) -> Any:
    """Parse and additionally require that ``raw`` is already canonical bytes."""
    value = strict_loads(raw, limits)
    if canonical_bytes(value) != bytes(raw):
        raise CanonicalError("CANON_UNSUPPORTED_TYPE", "input is not in canonical form")
    return value
