"""Raw response bytes -> parsed JSON (the strict V1 response parsing boundary).

Three stages are kept as distinct types so one cannot be mistaken for another:

1. ``RawResponse``     exact received bytes + ``raw_sha256`` (byte identity only; DS-10 §3.2).
2. ``ParsedResponse``  JSON that passed the structural limits; still untrusted, unvalidated.
3. ``ValidatedProposal`` (see ``pipeline``) semantic content after envelope/group validation.

This module classifies *structure* faults as ``rejected/RESP_STRUCTURE`` (DS-10 §4.2).
The internal ``detail`` token reuses the existing ``CANON_*`` names (§3.1). It does
**not** serialize or digest logical objects: canonical serialization and
``digest(domain, value)`` belong to WP01 (see ``ports.DigestPort``). Parsing a hostile
document under the §3.1/§3.3 restrictions is a response-boundary duty, not a second
canonicalizer; if WP01 later exposes a shared strict parser, this module should delegate
and keep only the finding mapping (recorded as compatibility request CR-04).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from . import codes
from .limits import V1_LIMITS, Limits


@dataclass(frozen=True)
class RawResponse:
    data: bytes
    raw_sha256: str

    @classmethod
    def of(cls, data: bytes) -> "RawResponse":
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("raw response must be bytes")
        data = bytes(data)
        return cls(data, "sha256:" + hashlib.sha256(data).hexdigest())


@dataclass(frozen=True)
class ParsedResponse:
    """Untrusted parsed JSON object (top level is always an object)."""

    value: dict
    raw_sha256: str


@dataclass(frozen=True)
class ParseFailure:
    finding: codes.Finding


class _Reject(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def _scan_depth(text: str, max_depth: int) -> None:
    """String-aware bracket depth scan; bounds recursion before ``json`` is invoked."""
    depth = 0
    in_str = False
    esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
            if depth > max_depth:
                raise _Reject(codes.CANON_DEPTH)
        elif ch in "}]":
            depth -= 1


def _no_dupes(pairs: list[tuple[str, Any]]) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise _Reject(codes.CANON_DUPLICATE_KEY)
        out[k] = v
    return out


def _reject_float(_s: str):
    raise _Reject(codes.CANON_FLOAT_FORBIDDEN)


def _reject_constant(_s: str):
    # NaN / Infinity / -Infinity: non-finite JSON
    raise _Reject(codes.CANON_FLOAT_FORBIDDEN)


def _bounded_int(limits: Limits):
    max_digits = len(str(limits.integer_abs))

    def parse(s: str) -> int:
        digits = s.lstrip("-")
        if len(digits) > max_digits:  # reject before int() (no big-int conversion of hostile input)
            raise _Reject(codes.CANON_INT_RANGE)
        n = int(s)
        if abs(n) > limits.integer_abs:
            raise _Reject(codes.CANON_INT_RANGE)
        return n

    return parse


def _walk(node: Any, depth: int, limits: Limits) -> None:
    """``depth`` is the nesting depth of ``node`` if it is a container (top object = 1)."""
    if isinstance(node, str):
        _check_string(node, limits)
    elif isinstance(node, dict):
        if depth > limits.json_depth:
            raise _Reject(codes.CANON_DEPTH)
        if len(node) > limits.object_keys:
            raise _Reject(codes.CANON_SIZE)
        for k, v in node.items():
            _check_string(k, limits)
            _walk(v, depth + 1, limits)
    elif isinstance(node, list):
        if depth > limits.json_depth:
            raise _Reject(codes.CANON_DEPTH)
        if len(node) > limits.list_items:
            raise _Reject(codes.CANON_SIZE)
        for v in node:
            _walk(v, depth + 1, limits)
    elif node is None or isinstance(node, (bool, int)):
        return
    else:  # unreachable for json.loads output, kept fail-closed
        raise _Reject(codes.CANON_UNSUPPORTED_TYPE)


def _check_string(s: str, limits: Limits) -> None:
    if len(s) > limits.string_code_points:
        raise _Reject(codes.CANON_SIZE)
    for ch in s:
        if "\ud800" <= ch <= "\udfff":
            raise _Reject(codes.CANON_SURROGATE)


def parse_response(raw: RawResponse, limits: Limits = V1_LIMITS):
    """Return ``ParsedResponse`` or ``ParseFailure`` (``rejected/RESP_STRUCTURE``).

    Never raises on hostile input and never includes any part of the input in the
    failure. Does not apply any envelope or semantic rule.
    """

    def fail(detail: str) -> ParseFailure:
        return ParseFailure(codes.Finding(codes.RESP_STRUCTURE, "envelope", "", detail))

    try:
        data = raw.data
        if len(data) > limits.proposal_payload_bytes:
            return fail(codes.CANON_SIZE)
        if data.startswith(b"\xef\xbb\xbf"):  # canonical profile: UTF-8, no BOM
            return fail(codes.CANON_UNSUPPORTED_TYPE)
        try:
            text = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return fail(codes.CANON_UNSUPPORTED_TYPE)
        _scan_depth(text, limits.json_depth)
        decoder = json.JSONDecoder(
            object_pairs_hook=_no_dupes,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
            parse_int=_bounded_int(limits),
        )
        try:
            value = decoder.decode(text)
        except _Reject:
            raise
        except (ValueError, RecursionError):
            return fail(codes.CANON_UNSUPPORTED_TYPE)
        if not isinstance(value, dict):
            return fail(codes.CANON_UNSUPPORTED_TYPE)
        _walk(value, 1, limits)
        return ParsedResponse(value, raw.raw_sha256)
    except _Reject as r:
        return fail(r.detail)
