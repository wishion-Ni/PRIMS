"""Pure, deterministic assembly of the disclosed request context (DS-10 §6.2).

Input is a *locally supplied snapshot* (source revision, catalog, candidate pairs,
capture-clock profile). This module performs no Store discovery, candidate retrieval
or authority decision: where the snapshot came from, whether the candidates are
authorized, and whether the capture clock profile is genuine are WP01/WP02
integration dependencies. It only builds the exact allowed model-facing shape,
derives the audited ``disclosure_scope`` from the fields actually present, and keeps
every local-only authority value out of the model-facing object.

DC-01 / CK-2 clock rule (R1_ENGINEERING_ACCEPTANCE §4): only a locally established
*trusted capture-time profile* may populate ``ctx:source.captured_at``. A suspect,
unknown or merely user-stated time is never promoted; no offset is invented; no new
wire time kind is created. When the profile is not trusted the field and the
``trusted_context`` entry are *omitted* (not nulled), the derived ``disclosure_scope``
shrinks accordingly (visible in the authority digest), and relative times that need a
reference stay unresolved at validation (``pipeline``/``groups``).
"""

from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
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

# RFC 3339 instant with an *explicit* offset; the offset is never inferred or defaulted.
_INSTANT_WITH_OFFSET = re.compile(
    r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})\Z"
)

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
    trusted: bool
    reason: str  # finite local-diagnostic token; never disclosed to the model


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
    if profile.trust == CLOCK_SUSPECT:
        return ClockDecision(False, "suspect_clock")
    if profile.trust == CLOCK_UNKNOWN:
        return ClockDecision(False, "unknown_clock")
    if profile.trust == CLOCK_USER_STATED:
        return ClockDecision(False, "user_stated_time")
    if not isinstance(profile.value, str) or not profile.value:
        return ClockDecision(False, "missing_value")
    if not _INSTANT_WITH_OFFSET.match(profile.value):
        # includes naive local times and date-only values: an offset is never invented
        return ClockDecision(False, "no_explicit_offset" if re.match(
            r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?\Z", profile.value) else "unparseable")
    try:
        datetime.fromisoformat(profile.value)
    except ValueError:
        return ClockDecision(False, "unparseable")
    return ClockDecision(True, "trusted_device_profile")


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


def check_context_shape(context: Any) -> list[str]:
    """Return shape problems (finite tokens) of a disclosed context; empty means exact."""
    problems: list[str] = []
    if not isinstance(context, dict):
        return ["context_not_object"]
    extra = set(context) - set(CONTEXT_FIELDS)
    if extra:
        problems.append("context_unknown_field")
    for name in CONTEXT_FIELDS:
        if name not in context:
            problems.append(f"context_missing_{name}")
    src = context.get("source")
    if isinstance(src, dict):
        if set(src) - set(SOURCE_FIELDS):
            problems.append("source_unknown_field")
        if REQUIRED_SOURCE_FIELDS - set(src):
            problems.append("source_missing_field")
    else:
        problems.append("source_not_object")
    cands = context.get("candidates")
    if isinstance(cands, list):
        for c in cands:
            if not isinstance(c, dict) or set(c) != CANDIDATE_FIELDS:
                problems.append("candidate_shape")
                break
            if not (isinstance(c["object_id"], str) and c["object_id"] and _is_int(c["revision"])
                    and c["revision"] >= 1):
                problems.append("candidate_identity")
                break
    else:
        problems.append("candidates_not_list")
    tc = context.get("trusted_context")
    if isinstance(tc, dict):
        for ref, entry in tc.items():
            if not isinstance(entry, dict) or set(entry) != {"type", "value"}:
                problems.append("trusted_context_entry_shape")
                break
    else:
        problems.append("trusted_context_not_object")
    if isinstance(src, dict) and "captured_at" in src:
        if not (isinstance(tc, dict) and CAPTURED_AT_REF in tc
                and tc[CAPTURED_AT_REF].get("value") == src["captured_at"]):
            problems.append("captured_at_without_matching_trusted_context")
    if isinstance(tc, dict) and CAPTURED_AT_REF in tc:
        if not (isinstance(src, dict) and src.get("captured_at") == tc[CAPTURED_AT_REF].get("value")):
            problems.append("trusted_captured_at_without_source_field")
    return problems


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
