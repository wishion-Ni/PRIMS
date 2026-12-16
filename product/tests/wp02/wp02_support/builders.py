"""Builders over the extracted DS-10 fixtures for the WP02 tests (test-support only)."""

from __future__ import annotations

import copy
from typing import Any, Callable

from prims.ai import context as ctxmod
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from prims.ai.wire import RawResponse

from . import loader
from .doubles import CF02_SLOT_RULES, DoubleCatalogValidator, DoubleDigest

DIGEST = DoubleDigest()


def s25_context() -> dict:
    return loader.ds10("s62_context")


def s25_proposal() -> dict:
    return loader.ds10("s25_proposal")


def g1_only() -> dict:
    """The section 2.5 proposal reduced to its valid group ``g1`` (a single-group proposal)."""
    p = s25_proposal()
    p["groups"] = [p["groups"][0]]
    return p


def shared() -> DoubleCatalogValidator:
    return DoubleCatalogValidator()


def run(proposal: dict, context: dict | None = None, local: LocalState | None = None,
        sh: Any = None) -> pipeline.ValidationOutcome:
    return pipeline.validate_parsed(
        proposal, context if context is not None else s25_context(),
        local or LocalState(), sh if sh is not None else shared(),
    )


def run_bytes(data: bytes, context: dict | None = None, local: LocalState | None = None,
              sh: Any = None) -> pipeline.ValidationOutcome:
    return pipeline.validate_response(
        RawResponse.of(data), context if context is not None else s25_context(),
        local or LocalState(), sh if sh is not None else shared(),
    )


def mutate(proposal: dict, fn: Callable[[dict], None]) -> dict:
    p = copy.deepcopy(proposal)
    fn(p)
    return p


def g1_op(proposal: dict, i: int) -> dict:
    return proposal["groups"][0]["operations"][i]


def primary_codes(out: pipeline.ValidationOutcome) -> list[tuple[str, str | None]]:
    return [(g.status, g.primary.code if g.primary else None) for g in out.groups]


def details(out: pipeline.ValidationOutcome, gi: int = 0) -> list[str]:
    return [f.detail for f in out.groups[gi].findings]


# --- section 2.8 (cf01) -----------------------------------------------------------------

CF01_CANDIDATES = [
    {"object_id": "ins_syn_spectrometer_a", "revision": 1, "type": "instrument", "label": "光谱仪A", "aliases": []},
    {"object_id": "sm_syn_ga2o3_film", "revision": 1, "type": "specimen", "label": "氧化镓薄膜", "aliases": []},
    {"object_id": "cfg_syn_pump_c2", "revision": 1, "type": "configuration_revision", "label": "C2", "aliases": []},
    {"object_id": "cfg_syn_pump_c3", "revision": 1, "type": "configuration_revision", "label": "C3", "aliases": []},
]


def cf01_context(clock: ctxmod.CaptureClockProfile | None = None):
    prof = loader.profile("cf02_reconstructed_catalog")
    clock = clock or ctxmod.CaptureClockProfile("2026-01-05T13:00:00+09:00", ctxmod.CLOCK_TRUSTED)
    return ctxmod.build_context(
        ctxmod.ContextInputs("req_cf01", "dom_synthetic_personal", prof, "src_cf01", 1,
                             loader.CF01_SOURCE_TEXT, clock, copy.deepcopy(CF01_CANDIDATES)),
        DIGEST,
    )


def cf01_proposal(snapshot: ctxmod.ContextSnapshot | None = None) -> dict:
    snapshot = snapshot or cf01_context()
    return {
        "schema": "prims.proposal/1", "request_id": "req_cf01",
        "source": {"source_id": "src_cf01", "revision": 1, "text_sha256": loader.CF01_SOURCE_SHA256},
        "domain_id": "dom_synthetic_personal", "catalog_version": snapshot.context["catalog_version"],
        "groups": [_l1_aligned_assertion_anchors(loader.ds10("s28_cf01_group"))], "unresolved": [],
    }


def _l1_aligned_assertion_anchors(group: dict) -> dict:
    """Test-support copy of a fixture under the L1 VA-02 assertion-anchor equality rule.

    The canonical DS-10 fixture bytes are unchanged.  Tests of unrelated CF01
    semantics use this in-memory aligned copy; focused VA-02 tests start from
    the raw fixture or restore a distinct anchor explicitly.
    """
    out = copy.deepcopy(group)
    for op in out.get("operations", []):
        if not isinstance(op, dict) or op.get("op") != "add_relation":
            continue
        ev = op.get("field_evidence")
        assertion = ev.get("$assertion") if isinstance(ev, dict) else None
        if isinstance(assertion, dict) and "anchor" in assertion and "anchor" in op:
            assertion["anchor"] = copy.deepcopy(op["anchor"])
    return out


def cf01_shared() -> DoubleCatalogValidator:
    return DoubleCatalogValidator(CF02_SLOT_RULES)
