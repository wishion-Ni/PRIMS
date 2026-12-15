"""Pure orchestration: raw bytes -> parsed JSON -> envelope -> groups -> classified outcome.

Stages (and their distinct types):

0. (boundary) a malformed or inconsistent *trusted* context yields ``kind == "context_invalid"`` with
   finite tokens, never an exception; it is a local integration fault, not a model fault;
1. local pre-parse gate (``envelope.gate_before_parse``) - old lineage / authority / binding facts
   supplied by the caller; held or denied *before* any byte is interpreted;
2. ``wire.parse_response``   RawResponse -> ParsedResponse   (``rejected/RESP_STRUCTURE``)
3. ``envelope.check_envelope`` exact shape, echoes, limits   (``rejected|held``)
4. ``groups.validate_group`` per group, independently        (``blocked/GROUP_*``)
5. classification: reviewable (>= 1 valid group), or ``held/NO_REVIEWABLE_GROUP``.

The result *describes* what the integration layer must do (store a proposal, hold,
reject); this module stores nothing, authorizes nothing and consumes no attempt.
``ValidatedProposal`` means "passed the WP02 pure checks plus the injected shared
validator", not "admitted" and not "authorized".
"""

from __future__ import annotations

import copy
import dataclasses
from dataclasses import dataclass
from typing import Any, Mapping

from . import codes
from .context import check_context_binding, check_context_shape
from .envelope import LocalState, check_envelope, gate_before_parse
from .groups import GroupResult, intra_response_duplicate_warnings, validate_group
from .limits import V1_LIMITS, Limits
from .ports import DigestPort, MissingSharedPort, SharedCatalogValidator
from .wire import ParseFailure, ParsedResponse, RawResponse, parse_response


@dataclass(frozen=True)
class ValidatedProposal:
    """Semantic content that passed pure validation. Still untrusted model content."""

    payload: dict
    groups: tuple[GroupResult, ...]

    @property
    def reviewable_group_indexes(self) -> tuple[int, ...]:
        return tuple(g.index for g in self.groups if g.status == "valid")


@dataclass(frozen=True)
class ValidationOutcome:
    kind: str  # "reviewable" | "rejected" | "held" | "denied" | "context_invalid"
    envelope_finding: codes.Finding | None
    groups: tuple[GroupResult, ...] = ()
    validated: ValidatedProposal | None = None
    raw_sha256: str | None = None
    # ``context_invalid``: the *trusted* disclosed context handed to the validator is malformed or
    # internally inconsistent. This is a local integration fault, not a model fault: it has no
    # DS-10 response code, nothing is attributed to the response and no attempt consequence is
    # implied (open decision RD-05). Finite tokens only.
    context_problems: tuple[str, ...] = ()

    @property
    def proposal_may_be_stored(self) -> bool:
        """DS-10 §4.2 ``Proposal stored`` column: yes only if >= 1 group is valid."""
        return self.kind == "reviewable"

    def outward(self) -> dict[str, Any]:
        """Outward-safe summary: codes, scopes, structural paths; no payload value or ID."""
        return {
            "kind": self.kind,
            "envelope": self.envelope_finding.outward() if self.envelope_finding else None,
            "context_problems": list(self.context_problems),
            "groups": [
                {
                    "index": g.index,
                    "status": g.status,
                    "findings": [f.outward() for f in g.findings],
                    "warnings": [w.outward() for w in g.warnings],
                }
                for g in self.groups
            ],
        }


def _from_envelope_finding(f: codes.Finding, raw_sha256: str | None) -> ValidationOutcome:
    return ValidationOutcome({"rejected": "rejected", "held": "held", "denied": "denied"}[f.outcome], f, (), None, raw_sha256)


def validate_parsed(
    parsed: Mapping[str, Any],
    context: Mapping[str, Any],
    local: LocalState,
    shared: SharedCatalogValidator,
    limits: Limits = V1_LIMITS,
    raw_sha256: str | None = None,
    digest: DigestPort | None = None,
    expected_context_digest: str | None = None,
) -> ValidationOutcome:
    """Validate already-parsed JSON against the trusted disclosed ``context``.

    Never raises for a malformed ``context``: it returns ``kind == "context_invalid"`` with finite
    tokens. Passing the shared ``digest`` port (and optionally the locally stored
    ``expected_context_digest``) also re-verifies the context's digest bindings.
    """
    if shared is None:
        raise MissingSharedPort("SharedCatalogValidator is required for group validation")
    gate = gate_before_parse(local)
    if gate is not None:  # held/denied before any content-dependent step, incl. the context
        return _from_envelope_finding(gate, raw_sha256)
    problems = check_context_shape(context) or check_context_binding(context, digest, expected_context_digest)
    if problems:
        return ValidationOutcome("context_invalid", None, (), None, raw_sha256, tuple(problems))
    bad = check_envelope(parsed, context, local, limits)
    if bad is not None:
        return _from_envelope_finding(bad, raw_sha256)

    group_list = parsed["groups"]
    temp_by_group = [
        {op["temp_id"] for op in g["operations"] if op["op"] == "create_object" and isinstance(op["temp_id"], str)}
        for g in group_list
    ]
    results: list[GroupResult] = []
    for i, g in enumerate(group_list):
        others: set[str] = set().union(*(t for j, t in enumerate(temp_by_group) if j != i)) if len(group_list) > 1 else set()
        results.append(validate_group(i, g, context, shared, others))
    dupes = intra_response_duplicate_warnings(group_list)
    results = [dataclasses.replace(r, warnings=(dupes[r.index],)) if r.index in dupes else r for r in results]

    if not any(r.status == "valid" for r in results):
        none_f = codes.Finding(codes.NO_REVIEWABLE_GROUP, "envelope", "groups", "all_groups_blocked" if results else "no_groups")
        return ValidationOutcome("held", none_f, tuple(results), None, raw_sha256)
    validated = ValidatedProposal(copy.deepcopy(dict(parsed)), tuple(results))
    return ValidationOutcome("reviewable", None, tuple(results), validated, raw_sha256)


def validate_response(
    raw: RawResponse,
    context: Mapping[str, Any],
    local: LocalState,
    shared: SharedCatalogValidator,
    limits: Limits = V1_LIMITS,
    digest: DigestPort | None = None,
    expected_context_digest: str | None = None,
) -> ValidationOutcome:
    """Full pure path from raw bytes. The pre-parse gate runs before any byte is read."""
    gate = gate_before_parse(local)
    if gate is not None:
        return _from_envelope_finding(gate, raw.raw_sha256)
    parsed = parse_response(raw, limits)
    if isinstance(parsed, ParseFailure):
        return _from_envelope_finding(parsed.finding, raw.raw_sha256)
    assert isinstance(parsed, ParsedResponse)
    return validate_parsed(parsed.value, context, local, shared, limits, raw.raw_sha256, digest, expected_context_digest)
