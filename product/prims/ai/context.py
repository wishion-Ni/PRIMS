"""Pure, deterministic assembly of the disclosed request context (DS-10 §6.2).

Input is a *locally supplied snapshot* (source revision, catalog, candidate pairs,
capture-clock profile). This module performs no Store discovery, candidate retrieval
or authority decision: where the snapshot came from, whether the candidates are
authorized, and whether the capture clock profile is genuine are WP01/WP02
integration dependencies. It only builds the exact allowed model-facing shape,
derives the audited ``disclosure_scope`` from the fields actually present, and keeps
every local-only authority value out of the model-facing object.

DC-01 / CK-2 clock rule (R1_ENGINEERING_ACCEPTANCE section 4) and the Owner-approved I-09 variants:

* trusted, *valid* device clock - ``source.captured_at`` carries the exact accepted timestamp literal
  and ``trusted_context`` carries the matching ``ctx:source.captured_at`` entry;
* untrusted, unknown, user-stated or unusable clock - ``source.captured_at`` and its
  ``trusted_context`` entry are *omitted* (never nulled, no other timestamp or TimeExpr kind is
  invented), the ``trusted_context`` object itself is retained (empty), the disclosure scope
  inventories the fields actually disclosed, and the original clock facts stay local in
  ``ContextSnapshot.clock_decision`` (never disclosed, never digested).

Relative scientific time that needs a reference stays unresolved at validation when no eligible
reference was disclosed. Validating the *supplied* clock facts here is not the Store's
clock-profile verification (compat request CR-06).
"""

from __future__ import annotations

import calendar
import copy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .limits import V1_LIMITS, Limits
from .ports import DigestPort

CATALOG_DOMAIN = "prims.catalog/1"
CONTEXT_DOMAIN = "prims.request.context/1"
AUTHORITY_DOMAIN = "prims.request.authority/1"

CLOCK_TRUSTED = "trusted_device"
CLOCK_SUSPECT = "suspect"
CLOCK_UNKNOWN = "unknown"
CLOCK_USER_STATED = "user_stated"
CLOCK_TRUST_CLASSES = frozenset({CLOCK_TRUSTED, CLOCK_SUSPECT, CLOCK_UNKNOWN, CLOCK_USER_STATED})

CAPTURED_AT_REF = "ctx:source.captured_at"

# RFC 3339 instant with an *explicit* offset; the offset is never inferred or defaulted. ASCII only.
_INSTANT = re.compile(
    r"\A([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]{1,9})?"
    r"(?:Z|([+-])([0-9]{2}):([0-9]{2}))\Z"
)
_NAIVE_INSTANT = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?\Z")
# Real civil offsets run from UTC-12:00 to UTC+14:00 (WP02 interpretation I-09a).
_MAX_EAST_MINUTES = 14 * 60
_MAX_WEST_MINUTES = 12 * 60


def instant_problem(value: Any) -> str | None:
    """Return a finite token if ``value`` is not a usable RFC 3339 instant with an explicit,
    usable offset; ``None`` if it is. Pure string validation; no clock is read.

    Refused: wrong shape or no offset, impossible calendar date, impossible time-of-day
    (leap second ``:60`` included), minutes of offset >= 60, offsets outside UTC-12:00..UTC+14:00
    and the RFC 3339 section 4.3 unknown-local-offset convention ``-00:00``.
    """
    if not isinstance(value, str) or not value:
        return "missing_value"
    m = _INSTANT.match(value)
    if not m:
        return "no_explicit_offset" if _NAIVE_INSTANT.match(value) else "unparseable"
    year, month, day, hour, minute, second = (int(m.group(i)) for i in range(1, 7))
    if not (1 <= year <= 9999 and 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]):
        return "calendar_invalid"
    if hour > 23 or minute > 59 or second > 59:
        return "time_invalid"
    sign = m.group(7)
    if sign is not None:
        oh, om = int(m.group(8)), int(m.group(9))
        if om > 59:
            return "offset_invalid"
        if sign == "-" and oh == 0 and om == 0:
            return "unknown_local_offset"
        minutes = oh * 60 + om
        if minutes > (_MAX_EAST_MINUTES if sign == "+" else _MAX_WEST_MINUTES):
            return "offset_out_of_range"
    return None


# Exact disclosed context fields in DS-10 §6.2 order. ``source`` is expanded to its
# sub-fields in the audited scope list.
CONTEXT_FIELDS = (
    "request_id", "domain_id", "catalog_version", "catalog_digest", "catalog",
    "source", "candidates", "trusted_context",
)
SOURCE_FIELDS = ("source_id", "revision", "captured_at", "text", "text_sha256")
REQUIRED_SOURCE_FIELDS = frozenset({"source_id", "revision", "text", "text_sha256"})
CANDIDATE_FIELDS = frozenset({"object_id", "revision", "type", "label", "aliases"})


class ContextBuildError(ValueError):
    """The locally supplied snapshot violates a precondition (never a model fault)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ContextShapeError(ValueError):
    """A context object handed to the validator is not the exact allowed shape."""


@dataclass(frozen=True)
class CaptureClockProfile:
    """The locally established capture-clock profile as supplied by the caller.

    ``trust`` is one of ``CLOCK_TRUST_CLASSES``. Mapping a real WP01 capture clock
    profile onto these four classes is an integration dependency (compat request CR-06).
    """

    value: str | None
    trust: str


@dataclass(frozen=True)
class ClockDecision:
    """Outcome of validating the *supplied* capture-clock facts (local only, never disclosed)."""

    trusted: bool
    reason: str  # finite local-diagnostic token; never disclosed to the model
    original_trust: str = ""         # the supplied trust class, retained as local clock evidence
    original_value: str | None = None  # the supplied literal, retained locally even when unusable


@dataclass(frozen=True)
class ContextInputs:
    request_id: str
    domain_id: str
    catalog: Mapping[str, Any]
    source_id: str
    source_revision: int
    source_text: str
    capture_clock: CaptureClockProfile
    candidates: Sequence[Mapping[str, Any]]


@dataclass(frozen=True)
class ContextSnapshot:
    """The disclosed ``context`` plus local-only derived metadata."""

    context: dict
    disclosure_scope: tuple[str, ...]
    catalog_digest: str
    context_digest: str
    clock_decision: ClockDecision = field(compare=False)


def text_sha256(text: str) -> str:
    """Raw SHA-256 of the exact UTF-8 source bytes (DS-10 §3.2: not a canonical digest)."""
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def decide_clock(profile: CaptureClockProfile) -> ClockDecision:
    if profile.trust not in CLOCK_TRUST_CLASSES:
        raise ContextBuildError("clock_trust_class_invalid")
    keep = {"original_trust": profile.trust, "original_value": profile.value if isinstance(profile.value, str) else None}
    if profile.trust == CLOCK_SUSPECT:
        return ClockDecision(False, "suspect_clock", **keep)
    if profile.trust == CLOCK_UNKNOWN:
        return ClockDecision(False, "unknown_clock", **keep)
    if profile.trust == CLOCK_USER_STATED:
        return ClockDecision(False, "user_stated_time", **keep)
    problem = instant_problem(profile.value)
    if problem is not None:
        return ClockDecision(False, problem, **keep)
    return ClockDecision(True, "trusted_device_profile", **keep)


def derive_disclosure_scope(context: Mapping[str, Any]) -> tuple[str, ...]:
    """Exact field-path inventory of ``context`` (DS-10 §6.2 disclosure-scope audit)."""
    scope: list[str] = []
    for name in CONTEXT_FIELDS:
        if name not in context:
            continue
        if name == "source":
            scope.extend(f"source.{k}" for k in SOURCE_FIELDS if k in context["source"])
        else:
            scope.append(name)
    return tuple(scope)


def _text(v: Any) -> bool:
    return isinstance(v, str) and bool(v)


def check_context_shape(context: Any) -> list[str]:
    """Return shape and binding problems (finite tokens) of a disclosed context; empty means exact.

    Total over arbitrary input: never raises. Beyond the exact field set it re-verifies, at the
    pure boundary, the relationships the validator relies on: the source text against its digest,
    the catalog version against the catalog, the V1 trusted-reference surface (only
    ``ctx:source.captured_at``) and the ``captured_at`` / trusted-context pairing and validity.
    This does not replace the dispatch-time authority recomputation (DS-10 section 6.2).
    """
    problems: list[str] = []
    if not isinstance(context, dict):
        return ["context_not_object"]
    if set(context) - set(CONTEXT_FIELDS):
        problems.append("context_unknown_field")
    for name in CONTEXT_FIELDS:
        if name not in context:
            problems.append(f"context_missing_{name}")
    for name in ("request_id", "domain_id", "catalog_version", "catalog_digest"):
        if name in context and not _text(context[name]):
            problems.append(f"context_field_type_{name}")
    catalog = context.get("catalog")
    if "catalog" in context:
        if not (isinstance(catalog, dict) and isinstance(catalog.get("object_types"), dict)
                and isinstance(catalog.get("relation_types"), dict)):
            problems.append("catalog_shape")
        elif catalog.get("version") != context.get("catalog_version"):
            problems.append("catalog_version_mismatch")
    src = context.get("source")
    captured = None
    if isinstance(src, dict):
        if set(src) - set(SOURCE_FIELDS):
            problems.append("source_unknown_field")
        if REQUIRED_SOURCE_FIELDS - set(src):
            problems.append("source_missing_field")
        else:
            if not (_text(src["source_id"]) and _is_int(src["revision"]) and src["revision"] >= 1
                    and isinstance(src["text"], str) and _text(src["text_sha256"])):
                problems.append("source_field_type")
            elif text_sha256_or_none(src["text"]) != src["text_sha256"]:
                problems.append("source_text_digest_mismatch")
        captured = src.get("captured_at")
    else:
        problems.append("source_not_object")
    cands = context.get("candidates")
    if isinstance(cands, list):
        seen: set[tuple[str, int]] = set()
        for c in cands:
            if not isinstance(c, dict) or set(c) != CANDIDATE_FIELDS:
                problems.append("candidate_shape")
                break
            if not (_text(c["object_id"]) and _is_int(c["revision"]) and c["revision"] >= 1
                    and _text(c["type"])):
                problems.append("candidate_identity")
                break
            if not isinstance(c["label"], str):
                problems.append("candidate_label_type")
                break
            if not isinstance(c["aliases"], list) or not all(isinstance(a, str) for a in c["aliases"]):
                problems.append("candidate_aliases_type")
                break
            if (c["object_id"], c["revision"]) in seen:
                problems.append("candidate_pair_duplicate")
                break
            seen.add((c["object_id"], c["revision"]))
    elif "candidates" in context:
        problems.append("candidates_not_list")
    tc = context.get("trusted_context")
    tc_value = None
    tc_present = False
    if isinstance(tc, dict):
        for ref, entry in tc.items():
            if ref != CAPTURED_AT_REF:
                problems.append("trusted_context_ref_not_permitted")  # V1 surface: capture metadata only
                break
            if not (isinstance(entry, dict) and set(entry) == {"type", "value"}
                    and entry["type"] == "instant" and isinstance(entry["value"], str)):
                problems.append("trusted_context_entry_shape")
                break
        entry = tc.get(CAPTURED_AT_REF)
        if isinstance(entry, dict):
            tc_present, tc_value = True, entry.get("value")
    elif "trusted_context" in context:
        problems.append("trusted_context_not_object")
    if isinstance(src, dict):
        if "captured_at" in src:
            if not tc_present or tc_value != captured:
                problems.append("captured_at_without_matching_trusted_context")
            if instant_problem(captured) is not None:
                problems.append("captured_at_not_a_usable_instant")
        elif tc_present:
            problems.append("trusted_captured_at_without_source_field")
    return problems


_HEX = frozenset("0123456789abcdef")


def digest_representation_ok(value: Any) -> bool:
    """The DS-10 digest representation: ``sha256:`` followed by exactly 64 lowercase hex characters."""
    return (isinstance(value, str) and len(value) == 71 and value.startswith("sha256:")
            and all(c in _HEX for c in value[7:]))


def check_context_binding(
    context: Mapping[str, Any], digest: DigestPort | None, expected_context_digest: str | None = None
) -> list[str]:
    """Re-verify the context's digest bindings with the shared digest port (DG-I01..DG-I03).

    Verification is *requested* by passing a ``digest`` port or an ``expected_context_digest``; with
    neither, nothing is requested and nothing is checked (historical behavior). Once requested it can
    only succeed, never be silently skipped: a missing, unusable, raising or malformed-result port,
    or a malformed supplied/expected/recomputed digest, is a finite problem token. The recomputed
    ``catalog_digest`` is compared with the disclosed one; when ``expected_context_digest`` is given
    the whole context is recomputed against it. Digest values must have the DS-10 representation
    *before* they are compared, so equal malformed strings never verify. No second canonicalization
    is implemented here and nothing a port raises or returns is forwarded. Total: never raises.
    These checks do not replace the dispatch authority recomputation.
    """
    problems: list[str] = []
    if digest is None and expected_context_digest is None:
        return problems
    try:
        supplied_catalog = context["catalog_digest"]
        catalog = context["catalog"]
    except Exception:  # noqa: BLE001 - shape is the caller's duty; stay total
        return ["context_not_canonicalizable"]
    if expected_context_digest is not None and not digest_representation_ok(expected_context_digest):
        problems.append("expected_context_digest_malformed")
    if not digest_representation_ok(supplied_catalog):
        problems.append("catalog_digest_malformed")
    try:
        compute = getattr(digest, "digest", None)
    except Exception:  # noqa: BLE001 - a raising accessor is an unusable port
        compute = None
    if digest is None or not callable(compute):
        problems.append("digest_port_unavailable")
        return problems

    def recompute(domain: str, value: Any, supplied: Any, mismatch: str) -> None:
        token = None
        try:
            got = compute(domain, value)
        except Exception:  # noqa: BLE001 - a port fault is a finite diagnostic
            token = "context_not_canonicalizable"
        else:
            if not digest_representation_ok(got):
                token = "recomputed_digest_malformed"
            elif digest_representation_ok(supplied) and got != supplied:
                token = mismatch
        if token is not None and token not in problems:
            problems.append(token)

    recompute(CATALOG_DOMAIN, catalog, supplied_catalog, "catalog_digest_mismatch")
    if expected_context_digest is not None:
        recompute(CONTEXT_DOMAIN, context, expected_context_digest, "context_digest_mismatch")
    return problems


def text_sha256_or_none(text: Any) -> str | None:
    try:
        return text_sha256(text)
    except (AttributeError, UnicodeEncodeError):
        return None


def _build_candidates(inputs: ContextInputs, limits: Limits) -> list[dict]:
    if len(inputs.candidates) > limits.candidate_snapshot:
        raise ContextBuildError("candidate_snapshot_too_large")
    types = inputs.catalog.get("object_types")
    if not isinstance(types, Mapping):
        raise ContextBuildError("catalog_object_types_missing")
    seen: set[tuple[str, int]] = set()
    out: list[dict] = []
    for c in inputs.candidates:
        if not isinstance(c, Mapping) or set(c) != CANDIDATE_FIELDS:
            raise ContextBuildError("candidate_shape")
        oid, rev = c["object_id"], c["revision"]
        if not (isinstance(oid, str) and oid) or not _is_int(rev) or rev < 1:
            raise ContextBuildError("candidate_identity")
        if (oid, rev) in seen:
            raise ContextBuildError("candidate_pair_duplicate")
        seen.add((oid, rev))
        if c["type"] not in types:
            raise ContextBuildError("candidate_type_not_in_catalog")
        if not isinstance(c["label"], str) or not isinstance(c["aliases"], list) or not all(
            isinstance(a, str) for a in c["aliases"]
        ):
            raise ContextBuildError("candidate_text_fields")
        out.append({
            "object_id": oid, "revision": rev, "type": c["type"],
            "label": c["label"], "aliases": list(c["aliases"]),
        })
    return out


def build_context(inputs: ContextInputs, digest: DigestPort, limits: Limits = V1_LIMITS) -> ContextSnapshot:
    """Assemble the exact disclosed context object and its digests.

    ``digest`` is the shared canonical digest port (WP01). Nothing local-only
    (route, recipient, policy, prompt template, store instance, lineage, grants) is an
    input here, so none can leak into the model-facing object.
    """
    if digest is None:
        raise ContextBuildError("digest_port_required")
    for name in ("request_id", "domain_id", "source_id"):
        if not isinstance(getattr(inputs, name), str) or not getattr(inputs, name):
            raise ContextBuildError(f"{name}_invalid")
    if not _is_int(inputs.source_revision) or inputs.source_revision < 1:
        raise ContextBuildError("source_revision_invalid")
    text = inputs.source_text
    if not isinstance(text, str):
        raise ContextBuildError("source_text_invalid")
    if len(text) > limits.capture_text_scalars:
        raise ContextBuildError("source_text_too_long")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ContextBuildError("source_text_unencodable") from None
    catalog = copy.deepcopy(dict(inputs.catalog))
    version = catalog.get("version")
    if not isinstance(version, str) or not version:
        raise ContextBuildError("catalog_version_missing")

    clock = decide_clock(inputs.capture_clock)
    source: dict[str, Any] = {"source_id": inputs.source_id, "revision": inputs.source_revision}
    trusted_context: dict[str, Any] = {}
    if clock.trusted:
        source["captured_at"] = inputs.capture_clock.value
        trusted_context[CAPTURED_AT_REF] = {"type": "instant", "value": inputs.capture_clock.value}
    source["text"] = text
    source["text_sha256"] = text_sha256(text)

    catalog_digest = digest.digest(CATALOG_DOMAIN, catalog)
    context = {
        "request_id": inputs.request_id,
        "domain_id": inputs.domain_id,
        "catalog_version": version,
        "catalog_digest": catalog_digest,
        "catalog": catalog,
        "source": source,
        "candidates": _build_candidates(inputs, limits),
        "trusted_context": trusted_context,
    }
    return ContextSnapshot(
        context=context,
        disclosure_scope=derive_disclosure_scope(context),
        catalog_digest=catalog_digest,
        context_digest=digest.digest(CONTEXT_DOMAIN, context),
        clock_decision=clock,
    )


@dataclass(frozen=True)
class LocalAuthority:
    """Local-only authority metadata (DS-10 §3.2 ``AuthorityPreimage``). Never disclosed."""

    request_id: str
    store_instance_id: str
    lineage_id: str
    domain_id: str
    route_id: str
    recipient: str | None
    policy_revision: str
    prompt_template_version: str


def authority_preimage(local: LocalAuthority, disclosure_scope: Sequence[str]) -> dict:
    """Exact §3.2 preimage; excludes its own digest and ``disclosure_context_digest``."""
    return {
        "request_id": local.request_id,
        "store_instance_id": local.store_instance_id,
        "lineage_id": local.lineage_id,
        "domain_id": local.domain_id,
        "route_id": local.route_id,
        "recipient": local.recipient,
        "policy_revision": local.policy_revision,
        "prompt_template_version": local.prompt_template_version,
        "disclosure_scope": list(disclosure_scope),
    }


def authority_binding_digest(local: LocalAuthority, snapshot: ContextSnapshot, digest: DigestPort) -> str:
    """Digest of the local authority preimage. Computing it is *not* an authority decision."""
    return digest.digest(AUTHORITY_DOMAIN, authority_preimage(local, snapshot.disclosure_scope))
