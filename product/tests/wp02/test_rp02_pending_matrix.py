"""R1-I02-A02-RP02: finite semantic combination matrix for a pending participant (I-11).

DS-10 section 2.3.1: ``pending`` is used only for a declared unresolved/pending participant, never as
a silent substitute for a stated or inferred association. I-11 (Owner-approved): pending requires
catalog permission for the specific endpoint, a valid participant reference, an explicit unresolved
declaration about the participant itself, and contract-conforming evidence. A temp ID, an unrelated
unknown attribute or relation-level unknown evidence alone is insufficient.

The expected result of every cell is computed by ``expected_blocking_reasons`` below from the
five dimension values alone, as a hand-written truth table over the accepted rule. It does not call
or mirror the implementation, and each cell is also run through the public pure pipeline
(``pipeline.validate_parsed``) with an independent valid sibling group.

Dimensions (labeled test profile; the shared validator is the labeled test double, not WP01):

* DECL    participant declaration: declared | declared_no_evidence | none | no_attributes |
          unrelated_unknown | contradictory
* MODE    reference validity and mode: temp_local | existing_pin | dangling_temp | cross_group_temp |
          malformed
* PERM    endpoint-specific catalog permission: permitted | other_endpoint_only | absent
* EVID    relation assertion evidence: unknown_ok | stated_basis | missing
* STATUS  pending | stated

The declaration is the accepted typed Unknown value of a catalog-declared identity attribute plus
its own evidence entry (port ``participant_identity_attributes``); no wire field is added.
"""

from __future__ import annotations

import copy
import itertools
import unittest

from prims.ai import codes
from wp02_support import builders as B
from wp02_support.doubles import DoubleCatalogValidator

from test_rp01_p1_reproduction import second_group

UNKNOWN_EV = {"basis": "unknown", "reason": "participant not identified", "certainty": "unknown",
              "epistemic_status": "unknown"}
UNKNOWN_VALUE = {"unknown": True, "reason": "participant not identified in the source"}

DECLS = ("declared", "declared_no_evidence", "none", "no_attributes", "unrelated_unknown", "contradictory")
MODES = ("temp_local", "existing_pin", "dangling_temp", "cross_group_temp", "malformed")
PERMS = ("permitted", "other_endpoint_only", "absent")
EVIDS = ("unknown_ok", "stated_basis", "missing")
STATUSES = ("pending", "stated")


# ---------------------------------------------------------------------------------------------
def expected_blocking_reasons(decl: str, mode: str, perm: str, evid: str, status: str) -> set[str]:
    """Independent oracle: the finite reasons that must block the group; empty means valid."""
    out: set[str] = set()
    unresolved = decl in ("declared", "declared_no_evidence")          # the participant declares itself so
    if decl == "declared_no_evidence":
        out.add("evidence_missing")                                    # every attribute value needs evidence
    if decl == "contradictory":
        out.add("participant_known_and_unknown")                       # an identity attribute both known and unknown
    if mode == "dangling_temp":
        out.add("temp_reference_unresolved")
    if mode == "malformed":
        out.add("ref_malformed")
    if mode == "cross_group_temp":
        out.add("cross_group_temp_reference")
    local = mode == "temp_local"                                       # the only mode naming a pending-capable participant
    if status == "pending":
        if not (local and unresolved):
            out.add("pending_without_declared_unresolved_participant")
        else:
            if perm != "permitted":
                out.add("pending_endpoint_not_permitted")
            if decl == "declared_no_evidence":
                out.add("pending_declaration_evidence_missing")
            if evid == "stated_basis":
                out.add("pending_requires_unknown_assertion_evidence")
        if evid == "missing":
            out.add("evidence_missing")                                # pending requires assertion evidence
    else:  # an established (stated) association
        if local and unresolved:
            out.add("unresolved_participant_requires_pending")         # would assert known and unknown at once
    return out


# ---------------------------------------------------------------------------------------------
def build(decl: str, mode: str, perm: str, evid: str, status: str):
    """One cell as (proposal, shared double). Group 0 is under test; group 1 is a valid sibling."""
    proposal = B.g1_only()
    sibling_src = copy.deepcopy(proposal)
    second_group(sibling_src)
    sibling = sibling_src["groups"][1]

    ops = proposal["groups"][0]["operations"]
    anchor = copy.deepcopy(ops[0]["anchor"])
    attrs: dict = {}
    ev: dict = {}
    identity = ["material"]
    if decl in ("declared", "declared_no_evidence"):
        attrs["material"] = copy.deepcopy(UNKNOWN_VALUE)
        if decl == "declared":
            ev["attributes.material"] = copy.deepcopy(UNKNOWN_EV)
    elif decl == "none":
        attrs["material"] = "gallium oxide film"
        ev["attributes.material"] = copy.deepcopy(ops[0]["field_evidence"]["attributes.observation"])
    elif decl == "unrelated_unknown":
        attrs["note"] = copy.deepcopy(UNKNOWN_VALUE)
        ev["attributes.note"] = copy.deepcopy(UNKNOWN_EV)
    elif decl == "contradictory":
        identity = ["material", "note"]
        attrs["material"] = copy.deepcopy(UNKNOWN_VALUE)
        ev["attributes.material"] = copy.deepcopy(UNKNOWN_EV)
        attrs["note"] = "recorded as batch 7"
        ev["attributes.note"] = copy.deepcopy(ops[0]["field_evidence"]["attributes.observation"])
    # decl == "no_attributes": the placeholder carries no attribute at all
    ops.insert(1, {"op": "create_object", "temp_id": "tmp_specimen", "type": "specimen", "label": "specimen placeholder",
                   "attributes": attrs, "field_evidence": ev, "anchor": copy.deepcopy(anchor)})

    rel = ops[2]                                                       # measured_specimen: event -> specimen
    if mode == "temp_local":
        rel["object"] = {"temp_id": "tmp_specimen"}
    elif mode == "dangling_temp":
        rel["object"] = {"temp_id": "tmp_nowhere"}
    elif mode == "cross_group_temp":
        rel["object"] = {"temp_id": "tmp_measure_b"}                    # created in the sibling group
    elif mode == "malformed":
        rel["object"] = {"temp_id": 5}
    # existing_pin keeps the disclosed exact pin of the original fixture

    rel["qualifiers"]["evidence_status"] = status
    if status == "pending":
        if evid == "unknown_ok":
            rel["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
        elif evid == "stated_basis":
            rel["field_evidence"]["$assertion"] = {"basis": "source_anchor", "certainty": "explicit_statement",
                                                   "epistemic_status": "reported", "anchor": copy.deepcopy(anchor)}
        else:
            rel["field_evidence"].pop("$assertion", None)
    # status "stated" keeps the original, valid stated assertion evidence of the fixture

    proposal["groups"].append(sibling)
    pending = {"measured_specimen.object"} if perm == "permitted" else \
        {"measured_specimen.subject"} if perm == "other_endpoint_only" else set()
    return proposal, DoubleCatalogValidator(pending=pending, identity_attributes={"specimen": identity})


# ---------------------------------------------------------------------------------------------
class PendingParticipantMatrix(unittest.TestCase):
    def _check(self, cell):
        decl, mode, perm, evid, status = cell
        proposal, shared = build(*cell)
        out = B.run(proposal, sh=shared)
        want = expected_blocking_reasons(*cell)
        got = {f.detail for f in out.groups[0].findings}
        label = f"{cell}"
        if want:
            self.assertEqual(out.groups[0].status, "blocked", label)
            self.assertLessEqual(want, got, label)                     # every applicable cause is reported
        else:
            self.assertEqual((out.groups[0].status, got), ("valid", set()), label)
        # the valid sibling group is never suppressed by a defect in group 0, and the outcome follows it
        self.assertEqual(out.groups[1].status, "valid", label)
        self.assertEqual(out.kind, "reviewable", label)
        self.assertNotIn(codes.NO_REVIEWABLE_GROUP, [f.code for g in out.groups for f in g.findings], label)

    def test_pending_cells(self):
        for decl, mode, perm, evid in itertools.product(DECLS, MODES, PERMS, EVIDS):
            with self.subTest(decl=decl, mode=mode, perm=perm, evid=evid, status="pending"):
                self._check((decl, mode, perm, evid, "pending"))

    def test_established_association_cells(self):
        # permission and assertion-evidence dimensions are irrelevant to a stated relation: fix them
        for decl, mode in itertools.product(DECLS, MODES):
            with self.subTest(decl=decl, mode=mode, status="stated"):
                self._check((decl, mode, "absent", "unknown_ok", "stated"))

    def test_the_oracle_marks_exactly_one_pending_cell_family_valid(self):
        valid = [c for c in itertools.product(DECLS, MODES, PERMS, EVIDS, ("pending",))
                 if not expected_blocking_reasons(*c)]
        self.assertEqual(valid, [("declared", "temp_local", "permitted", "unknown_ok", "pending")])

    def test_the_stated_cells_that_are_valid_are_exactly_the_non_contradicted_resolvable_ones(self):
        valid = {(d, m) for d, m in itertools.product(DECLS, MODES)
                 if not expected_blocking_reasons(d, m, "absent", "unknown_ok", "stated")}
        self.assertEqual(valid, {(d, m) for d in ("declared", "none", "no_attributes", "unrelated_unknown")
                                 for m in ("existing_pin",)} | {(d, "temp_local") for d in ("none", "no_attributes", "unrelated_unknown")})

    # ---- named, paired legal / illegal controls -------------------------------------------
    def test_paired_identified_versus_unresolved_participant(self):
        # identified participant: established association is legal, pending is not
        self.assertEqual(B.run(*build("none", "temp_local", "permitted", "unknown_ok", "stated")[:1],
                               sh=build("none", "temp_local", "permitted", "unknown_ok", "stated")[1]).groups[0].status, "valid")
        proposal, sh = build("none", "temp_local", "permitted", "unknown_ok", "pending")
        self.assertEqual(B.run(proposal, sh=sh).groups[0].status, "blocked")
        # unresolved participant: pending is legal, an established association is not
        proposal, sh = build("declared", "temp_local", "permitted", "unknown_ok", "pending")
        self.assertEqual(B.run(proposal, sh=sh).groups[0].status, "valid")
        proposal, sh = build("declared", "temp_local", "permitted", "unknown_ok", "stated")
        self.assertEqual(B.run(proposal, sh=sh).groups[0].status, "blocked")

    def test_a_reference_with_extra_keys_is_not_a_valid_participant_reference(self):
        proposal, sh = build("declared", "temp_local", "permitted", "unknown_ok", "pending")
        proposal["groups"][0]["operations"][2]["object"] = {"temp_id": "tmp_specimen", "existing_id": "x"}
        out = B.run(proposal, sh=sh)
        got = {f.detail for f in out.groups[0].findings}
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertLessEqual({"ref_malformed", "pending_without_declared_unresolved_participant"}, got)

    def test_declaration_requires_valid_unknown_value_shape(self):
        for bad in ({"unknown": True}, {"unknown": 1, "reason": "x"}, {"unknown": True, "reason": " "},
                    {"unknown": True, "reason": "x", "extra": 1}, "unknown", None):
            with self.subTest(value=bad):
                proposal, sh = build("declared", "temp_local", "permitted", "unknown_ok", "pending")
                proposal["groups"][0]["operations"][1]["attributes"]["material"] = bad
                out = B.run(proposal, sh=sh)
                self.assertEqual(out.groups[0].status, "blocked")
                self.assertIn("pending_without_declared_unresolved_participant", [f.detail for f in out.groups[0].findings])

    def test_two_identity_attributes_both_unknown_is_a_single_consistent_declaration(self):
        proposal, sh = build("contradictory", "temp_local", "permitted", "unknown_ok", "pending")
        proposal["groups"][0]["operations"][1]["attributes"]["note"] = copy.deepcopy(UNKNOWN_VALUE)
        proposal["groups"][0]["operations"][1]["field_evidence"]["attributes.note"] = copy.deepcopy(UNKNOWN_EV)
        self.assertEqual(B.run(proposal, sh=sh).groups[0].status, "valid")

    def test_a_type_without_identity_attributes_cannot_be_declared_unresolved(self):
        proposal, _ = build("declared", "temp_local", "permitted", "unknown_ok", "pending")
        sh = DoubleCatalogValidator(pending={"measured_specimen.object"})        # no identity attributes at all
        out = B.run(proposal, sh=sh)
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_without_declared_unresolved_participant", [f.detail for f in out.groups[0].findings])

    def test_pending_edge_does_not_resolve_a_mandatory_edge_even_with_a_declared_participant(self):
        # preserved I-11 / DS-10 2.3.1: a pending edge is not an established edge for an edge-only slot
        from wp02_support.doubles import CF02_SLOT_RULES
        snap = B.cf01_context()
        p = B.cf01_proposal(snap)
        sh = B.cf01_shared()
        edge = next(o for o in p["groups"][0]["operations"] if o["op"] == "add_relation"
                    and o["rel_type"] == "binding_of_attempt" and o["subject"] == {"temp_id": "tmp_b1"})
        edge["qualifiers"]["evidence_status"] = "pending"
        edge["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
        sh = DoubleCatalogValidator(CF02_SLOT_RULES, pending={"binding_of_attempt.object"})
        out = B.run(p, snap.context, sh=sh)
        self.assertIn("mandatory_edge_missing", [f.detail for f in out.groups[0].findings])
        self.assertIn("pending_without_declared_unresolved_participant", [f.detail for f in out.groups[0].findings])

    def test_optional_calibration_omission_and_explicit_unknown_remain_valid(self):
        snap = B.cf01_context()
        p = B.cf01_proposal(snap)
        sh = B.cf01_shared()
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")     # omission
        b1 = next(o for o in p["groups"][0]["operations"] if o.get("temp_id") == "tmp_b1")
        b1["unknowns"] = [{"slot": "calibration_refs", "reason": "calibration stated as unresolved"}]
        b1["field_evidence"]["unknowns.calibration_refs"] = copy.deepcopy(UNKNOWN_EV)
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")     # explicit unknown


if __name__ == "__main__":
    unittest.main()
