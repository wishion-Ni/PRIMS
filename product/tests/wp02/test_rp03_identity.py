"""R1-I02-A02-RP03: participant identity (RD-01) - Owner-approved semantic classes, not an implementation oracle.

The expected result of each row is the Owner-approved class from the RP03 task / claim
(RD01-I01..I08), written down literally; nothing is derived from the implementation. A small,
scientifically meaningful set replaces the earlier combinatorial matrix.

Rows (participant identity | attributes | endpoint declaration | relation status -> expected):

  identified | known   | none | stated   -> PASS          (R1, plus the pinned s25 group)
  identified | unknown | none | stated   -> PASS          (R2, the exact R03 source)
  identified | unknown | none | inferred -> PASS          (R3)
  identified | unknown | none | pending  -> BLOCK         (R4)
  unresolved | either  | missing | pending               -> BLOCK (R6a)
  unresolved | either  | wrong endpoint | pending        -> BLOCK (R6b)
  unresolved | either  | correct, permission absent     -> BLOCK (R6c)
  unresolved | either  | correct, evidence absent       -> BLOCK (R6d)
  contradictory established/unresolved identity          -> BLOCK (R6e)
  genuinely unresolved and legally representable -> PASS if all else holds  (R5: NOT EXPRESSIBLE, see below)
  no legal endpoint representation               -> no edge; keep the unresolved mention (R7)

R5 is not executed as a PASS: ``RepresentabilityGap`` shows, with every other condition satisfied,
that each legal endpoint form names a concrete record, so a genuinely unresolved participant cannot
be carried by an edge. The shared validator is the labeled test double (not the WP01 engine).
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import context as cm
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from wp02_support import builders as B
from wp02_support.doubles import CF02_SLOT_RULES, DoubleCatalogValidator

from test_rp03_reproduction import KNOWN_TEXT, R03_TEXT, r03_context, r03_proposal, span

PERMIT_OBJECT = {"measured_specimen.object"}
UNKNOWN_EV = {"basis": "unknown", "reason": "association not established", "certainty": "unknown",
              "epistemic_status": "unknown"}


def run(p, ctx, **kw):
    return pipeline.validate_parsed(p, ctx, LocalState(), DoubleCatalogValidator(**kw))


def details(out, gi=0):
    return [f.detail for f in out.groups[gi].findings]


def declare(p: dict, endpoint: str = "object", with_evidence: bool = True) -> dict:
    """Make the relation of ``r03_proposal`` a pending one that declares ``endpoint`` unresolved."""
    rel = p["groups"][0]["operations"][2]
    rel["qualifiers"].update(evidence_status="pending", unresolved_participant=endpoint)
    rel["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
    if with_evidence:
        rel["field_evidence"]["qualifiers.unresolved_participant"] = {
            "basis": "source_anchor", "anchor": copy.deepcopy(rel["anchor"]), "certainty": "explicit_statement",
            "epistemic_status": "reported"}
    return p


# ---------------------------------------------------------------------------------------------
class IdentifiedParticipant(unittest.TestCase):
    def test_r1_known_attributes_stated(self):
        out = run(r03_proposal(KNOWN_TEXT, material="silicon"), r03_context(KNOWN_TEXT, True), pending=PERMIT_OBJECT)
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_r1_pinned_existing_specimen_stated(self):
        ctx = B.s25_context()
        ctx["catalog"]["relation_types"]["measured_specimen"]["qualifiers"]["unresolved_participant"] = ["subject", "object"]
        out = B.run(B.g1_only(), ctx, sh=DoubleCatalogValidator())
        self.assertEqual(out.groups[0].status, "valid")

    def test_r2_the_exact_r03_source_unknown_material_stated(self):
        self.assertEqual(R03_TEXT, "Specimen S1 was measured. Material was not determined.")
        p = r03_proposal()
        self.assertEqual(p["groups"][0]["operations"][1]["attributes"]["material"]["unknown"], True)
        out = run(p, r03_context(catalog_extra=True), pending=PERMIT_OBJECT)
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_r3_unknown_attributes_inferred(self):
        out = run(r03_proposal(inferred=True, status="inferred"), r03_context(catalog_extra=True), pending=PERMIT_OBJECT)
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_r4_unknown_attributes_do_not_make_pending_legal(self):
        out = run(r03_proposal(status="pending"), r03_context(catalog_extra=True), pending=PERMIT_OBJECT)
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_without_declared_unresolved_participant", details(out))

    def test_false_pending_is_rejected_while_the_unrelated_association_stays_valid(self):
        p = r03_proposal(status="pending")
        ops = p["groups"][0]["operations"]
        # an independent, properly evidenced used_instrument relation in the same group is untouched
        self.assertEqual(ops[2]["rel_type"], "measured_specimen")
        out = run(p, r03_context(catalog_extra=True), pending=PERMIT_OBJECT)
        self.assertNotIn("pending_participant_not_representable", details(out))
        self.assertEqual({f.path for f in out.groups[0].findings if f.detail.startswith("pending")},
                         {"operations[2].qualifiers"})

    def test_attributes_never_decide_participant_identity(self):
        # the same identified specimen, once with known and once with unknown material, behaves identically
        for text, mat in ((KNOWN_TEXT, "silicon"), (R03_TEXT, None)):
            with self.subTest(material=mat):
                p = r03_proposal(text, material=mat) if mat else r03_proposal(text)
                out = run(p, r03_context(text, True), pending=PERMIT_OBJECT)
                self.assertEqual(out.groups[0].status, "valid")


# ---------------------------------------------------------------------------------------------
class DeclarationConditions(unittest.TestCase):
    """RD01-I02..I05: endpoint, permission, evidence and contradictions, one failing condition at a time."""

    def _out(self, p, **kw):
        kw.setdefault("pending", PERMIT_OBJECT)
        return run(p, r03_context(catalog_extra=True), **kw)

    def test_r6a_missing_declaration(self):
        out = self._out(r03_proposal(status="pending"))
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_without_declared_unresolved_participant", details(out))

    def test_r6b_wrong_endpoint(self):
        out = self._out(declare(r03_proposal(), "subject"))     # catalog permits the object endpoint only
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_endpoint_not_permitted", details(out))
        self.assertEqual([f.path for f in out.groups[0].findings if f.detail == "pending_endpoint_not_permitted"],
                         ["operations[2].subject"])

    def test_r6c_permission_absent(self):
        out = self._out(declare(r03_proposal()), pending=set())
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_endpoint_not_permitted", details(out))

    def test_r6d_declaration_evidence_absent(self):
        out = self._out(declare(r03_proposal(), with_evidence=False))
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertLessEqual({"evidence_missing", "pending_declaration_evidence_missing"}, set(details(out)))

    def test_the_declaration_needs_its_own_evidence_whatever_the_catalog_says_is_scientific(self):
        class NothingScientific(DoubleCatalogValidator):
            def qualifier_evidence_required(self, catalog, rel_type):
                return []
        for status in ("pending", "stated"):
            with self.subTest(status=status):
                p = declare(r03_proposal(), with_evidence=False)
                p["groups"][0]["operations"][2]["qualifiers"]["evidence_status"] = status
                out = pipeline.validate_parsed(p, r03_context(catalog_extra=True), LocalState(),
                                               NothingScientific(pending=PERMIT_OBJECT))
                self.assertIn("evidence_missing", details(out))

    def test_r6d_assertion_evidence_absent_or_not_unknown(self):
        p = declare(r03_proposal())
        p["groups"][0]["operations"][2]["field_evidence"].pop("$assertion")
        self.assertIn("evidence_missing", details(self._out(p)))
        p = declare(r03_proposal())
        a = p["groups"][0]["operations"][2]["field_evidence"]["$assertion"]
        a.update(basis="source_anchor", certainty="explicit_statement", anchor=span(R03_TEXT, "Specimen S1 was measured."))
        a.pop("reason")
        self.assertIn("pending_requires_unknown_assertion_evidence", details(self._out(p)))

    def test_r6e_declaration_on_an_established_association_is_contradictory(self):
        for status in ("stated", "inferred"):
            with self.subTest(status=status):
                p = declare(r03_proposal())
                rel = p["groups"][0]["operations"][2]
                rel["qualifiers"]["evidence_status"] = status
                rel["field_evidence"]["$assertion"] = r03_proposal(inferred=(status == "inferred"))["groups"][0]["operations"][2][
                    "field_evidence"]["$assertion"]
                out = self._out(p)
                self.assertEqual(out.groups[0].status, "blocked")
                self.assertIn("declaration_requires_pending", details(out))

    def test_declaration_value_must_name_an_endpoint(self):
        for bad in ("both", "", None, 1, ["object"]):
            with self.subTest(value=repr(bad)):
                p = declare(r03_proposal())
                p["groups"][0]["operations"][2]["qualifiers"]["unresolved_participant"] = bad
                out = self._out(p)
                self.assertEqual(out.groups[0].status, "blocked")

    def test_an_ordinary_unknown_value_or_unknowns_slot_is_not_a_declaration(self):
        p = r03_proposal(status="pending")
        ops = p["groups"][0]["operations"]
        ops[1]["attributes"]["note"] = {"unknown": True, "reason": "x"}
        ops[1]["field_evidence"]["attributes.note"] = copy.deepcopy(UNKNOWN_EV)
        ops[2]["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
        out = self._out(p)
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_without_declared_unresolved_participant", details(out))

    def test_a_blocked_pending_group_does_not_suppress_a_valid_sibling(self):
        p = r03_proposal(status="pending")
        ok = r03_proposal()["groups"][0]
        ok["group_key"] = "g2"
        ok["summary"] = "second group"
        for op in ok["operations"]:
            if op["op"] == "create_object":
                op["temp_id"] += "_b"
                op["label"] += " b"
        ok["operations"][2]["subject"] = {"temp_id": "tmp_measure_b"}
        ok["operations"][2]["object"] = {"temp_id": "tmp_s1_b"}
        p["groups"].append(ok)
        out = self._out(p)
        self.assertEqual([g.status for g in out.groups], ["blocked", "valid"])
        self.assertEqual(out.kind, "reviewable")

    def test_pending_cannot_satisfy_a_mandatory_actual_use_slot(self):
        snap = B.cf01_context()
        p = B.cf01_proposal(snap)
        ctx = snap.context
        ctx["catalog"]["relation_types"]["binding_of_attempt"]["qualifiers"]["unresolved_participant"] = ["subject", "object"]
        edge = next(o for o in p["groups"][0]["operations"] if o["op"] == "add_relation"
                    and o["rel_type"] == "binding_of_attempt" and o["subject"] == {"temp_id": "tmp_b1"})
        edge["qualifiers"].update(evidence_status="pending", unresolved_participant="object")
        edge["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
        edge["field_evidence"]["qualifiers.unresolved_participant"] = {
            "basis": "unknown", "reason": "attempt not stated", "certainty": "unknown", "epistemic_status": "unknown"}
        out = pipeline.validate_parsed(p, ctx, LocalState(),
                                       DoubleCatalogValidator(CF02_SLOT_RULES, pending={"binding_of_attempt.object"}))
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("mandatory_edge_missing", details(out))


# ---------------------------------------------------------------------------------------------
class RepresentabilityGap(unittest.TestCase):
    """RD01-I07/I08: a genuinely unresolved participant has no legal endpoint form (R5 / R7).

    Minimal counterexample source: "A specimen was measured. Which specimen is not stated." The
    edge ``measured_specimen(event -> ?)`` needs an endpoint reference. DS-10 allows exactly three
    forms; each is shown below with *every other* condition satisfied, so the single reason it is
    refused is the form itself. DS-04 3.4 models a participant as ``Ref | unresolved``; DS-10 has no
    wire form for the ``unresolved`` alternative of an edge endpoint.
    """

    def test_group_local_temp_id_names_a_new_record_and_cannot_be_distinguished_from_a_placeholder(self):
        out = run(declare(r03_proposal()), r03_context(catalog_extra=True), pending=PERMIT_OBJECT)
        self.assertEqual((out.groups[0].status, details(out)), ("blocked", ["pending_participant_not_representable"]))

    def _pinned(self, ref):
        ctx = B.s25_context()
        ctx["catalog"]["relation_types"]["measured_specimen"]["qualifiers"]["unresolved_participant"] = ["subject", "object"]
        p = B.g1_only()
        rel = p["groups"][0]["operations"][1]
        rel["object"] = ref
        rel["qualifiers"].update(evidence_status="pending", unresolved_participant="object")
        rel["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
        rel["field_evidence"]["qualifiers.unresolved_participant"] = {
            "basis": "source_anchor", "anchor": copy.deepcopy(rel["anchor"]), "certainty": "explicit_statement",
            "epistemic_status": "reported"}
        return p, ctx

    def test_exact_pin_names_an_established_identity(self):
        p, ctx = self._pinned({"existing_id": "sm_syn_ga2o3_film", "expected_revision": 4})
        out = B.run(p, ctx, sh=DoubleCatalogValidator(pending=PERMIT_OBJECT))
        self.assertEqual((out.groups[0].status, details(out)), ("blocked", ["declaration_contradicts_established_identity"]))

    def test_logical_reference_names_an_established_identity(self):
        p, ctx = self._pinned({"existing_id": "sm_syn_ga2o3_film"})
        out = B.run(p, ctx, sh=DoubleCatalogValidator(pending=PERMIT_OBJECT, navigation={"measured_specimen.object"}))
        self.assertEqual((out.groups[0].status, details(out)), ("blocked", ["declaration_contradicts_established_identity"]))

    def test_invalid_reference_forms_are_refused_for_reference_validity(self):
        for ref in ({"existing_id": "nope", "expected_revision": 1}, {"temp_id": "tmp_nowhere"}, {"temp_id": 5}, {}):
            with self.subTest(ref=ref):
                p, ctx = self._pinned(ref)
                out = B.run(p, ctx, sh=DoubleCatalogValidator(pending=PERMIT_OBJECT))
                self.assertEqual(out.groups[0].status, "blocked")
                self.assertNotIn("pending_participant_not_representable", details(out))

    def test_r7_the_unresolved_mention_preserves_the_information_without_an_edge(self):
        text = "A specimen was measured. Which specimen is not stated."
        ctx = B.s25_context()
        ctx["source"]["text"] = text
        ctx["source"]["text_sha256"] = cm.text_sha256(text)
        ctx["candidates"] = [
            {"object_id": "sm_syn_a", "revision": 1, "type": "specimen", "label": "S-A", "aliases": []},
            {"object_id": "sm_syn_b", "revision": 1, "type": "specimen", "label": "S-B", "aliases": []},
        ]
        measured = span(text, "A specimen was measured.")
        p = B.s25_proposal()
        p["source"]["text_sha256"] = cm.text_sha256(text)
        p["groups"] = [{"group_key": "g1", "summary": "a measurement", "operations": [
            {"op": "create_object", "temp_id": "tmp_measure", "type": "measurement_event", "label": "measurement",
             "attributes": {"observation": {"unknown": True, "reason": "no observation value stated"}},
             "field_evidence": {"attributes.observation": {"basis": "unknown", "reason": "no observation value stated",
                                                           "certainty": "unknown", "epistemic_status": "unknown"}},
             "anchor": measured}]}]
        p["unresolved"] = [{"mention": "A specimen", "anchor": span(text, "A specimen"),
                            "reason": "which specimen was measured is not stated", "candidate_ids": ["sm_syn_a", "sm_syn_b"]}]
        out = B.run(p, ctx)
        self.assertEqual((out.kind, out.groups[0].status), ("reviewable", "valid"))
        kept = out.validated.payload["unresolved"]
        self.assertEqual([k["mention"] for k in kept], ["A specimen"])
        self.assertEqual(kept[0]["candidate_ids"], ["sm_syn_a", "sm_syn_b"])             # no arbitrary selection
        self.assertFalse([o for o in out.validated.payload["groups"][0]["operations"] if o["op"] == "add_relation"])


if __name__ == "__main__":
    unittest.main()
