"""Stage A: canonical vectors, DS-10 fixture digests, V1-P13, embedded links,
V1-N29, wrong domains and altered preimages. Every value is recomputed."""

from __future__ import annotations

import copy
import hashlib
import unittest

from prims.core import bindings as B
from prims.core import canonical as C
from prims.core import pins
from prims.core.errors import PrimsError
from prims.core.ids import RevisionRef
from prims.core.text import anchor_digest, check_anchor, parse_anchor
from tests.support import design_doc, fenced_json_blocks, load_fixture, manifest


def _group_binding(entry: dict, base=None) -> dict:
    proposal = load_fixture(entry["proposal"])
    context = load_fixture(entry["context"])
    group = proposal["groups"][entry["group_index"]]
    return B.group_binding(
        group_id=entry["group_id"], group_key=group["group_key"], proposal_id=entry["proposal_id"],
        proposal_revision=entry["proposal_revision"],
        context_digest=C.digest("prims.request.context/1", context), source=proposal["source"],
        catalog_version=proposal["catalog_version"], domain_id=proposal["domain_id"],
        base=entry["base"] if base is None else base, group=group)


def _compute(entry: dict, texts: dict) -> str:
    kind = entry["kind"]
    if kind == "raw_text":
        return C.text_sha256(texts[entry["text"]]["text"])
    if kind == "object":
        return C.digest(entry["domain"], load_fixture(entry["file"]))
    if kind == "embedded_catalog":
        return C.digest(entry["domain"], load_fixture(entry["file"])["catalog"])
    if kind == "authority":
        return B.authority_digest(load_fixture(entry["file"]))
    if kind == "group":
        return C.digest(entry["domain"], _group_binding(entry))
    if kind == "approval":
        return B.approval_digest(load_fixture(entry["file"]))
    if kind == "admission_operation":
        return B.admission_operation_digest(load_fixture(entry["file"]))
    raise AssertionError(kind)


class CanonicalVectorTests(unittest.TestCase):
    def test_four_canonical_vectors(self):
        vectors = manifest()["canonical_vectors"]
        self.assertEqual(len(vectors), 4)
        for v in vectors:
            value = C.strict_loads(v["input"].encode("utf-8"))
            self.assertEqual(C.canonical_text(value), v["canonical"])
            if "domain" in v:
                self.assertEqual(C.digest(v["domain"], value), v["digest"])
                # the domain-separated digest differs from the bare hash
                self.assertNotEqual(v["digest"][7:], hashlib.sha256(C.canonical_bytes(value)).hexdigest())
            else:
                self.assertEqual(hashlib.sha256(C.canonical_bytes(value)).hexdigest(), v["sha256"])

    def test_profile_identity(self):
        self.assertEqual(C.CANONICAL_PROFILE, "prims.canonical/python-sorted-json/1")
        self.assertEqual(len(C.WIRE_DIGEST_DOMAINS), 10)
        self.assertTrue(all(d.startswith("prims.store.") for d in C.STORE_DIGEST_DOMAINS))
        self.assertFalse(C.WIRE_DIGEST_DOMAINS & C.STORE_DIGEST_DOMAINS)


class FixtureDigestTests(unittest.TestCase):
    def test_eleven_ds10_digests(self):
        m = manifest()
        entries = m["ds10_digests"]
        self.assertEqual(len(entries), 11)
        for entry in entries:
            with self.subTest(entry=entry["id"]):
                self.assertEqual(_compute(entry, m["texts"]), entry["expected"])

    def test_eight_v1_p13_digests(self):
        m = manifest()
        entries = m["pin01_digests"]
        self.assertEqual(len(entries), 8)
        for entry in entries:
            with self.subTest(entry=entry["id"]):
                self.assertEqual(_compute(entry, m["texts"]), entry["expected"])

    def test_source_texts_scalar_counts_and_hashes(self):
        for name, t in manifest()["texts"].items():
            with self.subTest(text=name):
                self.assertEqual(len(t["text"]), t["scalars"])
                self.assertEqual(C.text_sha256(t["text"]), t["text_sha256"])
        self.assertIn("µ", manifest()["texts"]["pin01_source"]["text"])  # MICRO SIGN, not U+03BC

    def test_capture_request_text_is_the_ds10_source(self):
        req = load_fixture("ds10/capture_request.json")
        self.assertEqual(req["original"]["text"], manifest()["texts"]["ds10_source"]["text"])

    def test_v1_p13_base_derivation_and_expansion(self):
        derived = pins.derive_base([("cfg_syn_pump_700", 3), ("cfg_syn_pump_700", 2)])
        self.assertEqual(derived, {"cfg_syn_pump_700": [2, 3]})
        self.assertEqual(pins.expand_base(derived),
                         frozenset({RevisionRef("cfg_syn_pump_700", 2), RevisionRef("cfg_syn_pump_700", 3)}))
        self.assertEqual(pins.derive_base([("cfg_syn_pump_700", 2)]), {"cfg_syn_pump_700": 2})
        approval = load_fixture("pin01/approval.json")
        self.assertEqual(approval["base"], derived)
        pins.require_base_matches(approval["base"], [("cfg_syn_pump_700", 2), ("cfg_syn_pump_700", 3)])


class EmbeddedLinkTests(unittest.TestCase):
    def _targets(self) -> dict:
        m = manifest()
        return {e["id"]: _compute(e, m["texts"]) for e in m["ds10_digests"]}

    @staticmethod
    def _field(obj, dotted):
        for part in dotted.split("."):
            obj = obj[part]
        return obj

    def test_all_ten_embedded_links(self):
        targets = self._targets()
        links = manifest()["embedded_links"]["links"]
        self.assertEqual(len(links), 10)
        for link in links:
            with self.subTest(link=f'{link["holder"]}:{link["field"]}'):
                self.assertEqual(self._field(load_fixture(link["holder"]), link["field"]), targets[link["target"]])

    def test_additional_links(self):
        targets = self._targets()
        for link in manifest()["embedded_links"]["additional_links"]:
            with self.subTest(link=f'{link["holder"]}:{link["field"]}'):
                self.assertEqual(self._field(load_fixture(link["holder"]), link["field"]), targets[link["target"]])

    def test_v1_p13_links(self):
        m = manifest()
        t = {e["id"]: _compute(e, m["texts"]) for e in m["pin01_digests"]}
        approval = load_fixture("pin01/approval.json")
        self.assertEqual(approval["group_digest"], t["group_p1"])
        self.assertEqual(approval["context_digest"], t["context"])
        self.assertEqual(approval["authority_binding_digest"], t["authority"])
        self.assertEqual(approval["text_sha256"], t["source_text"])
        self.assertEqual(approval["catalog_digest"], t["catalog"])
        self.assertEqual(load_fixture("pin01/admission_operation.json")["group_digest"], t["group_p1"])
        self.assertEqual(load_fixture("pin01/context.json")["catalog_digest"], t["catalog"])

    def test_receipt_anchor_digests_recompute_from_proposal(self):
        proposal = load_fixture("ds10/proposal.json")
        text = manifest()["texts"]["ds10_source"]["text"]
        g1 = proposal["groups"][0]
        ops = g1["operations"]
        create = next(o for o in ops if o["op"] == "create_object")
        rels = {o["rel_type"]: o for o in ops if o["op"] == "add_relation"}
        expected = {
            ("obj_syn_001", "$operation"): create["anchor"],
            ("obj_syn_001", "attributes.occurred"): create["field_evidence"]["attributes.occurred"]["anchor"],
            ("obj_syn_001", "attributes.attempt_count"): create["field_evidence"]["attributes.attempt_count"]["anchor"],
            ("rel_syn_001", "$assertion"): rels["measured_specimen"]["field_evidence"]["$assertion"]["anchor"],
            ("rel_syn_002", "$assertion"): rels["used_instrument"]["field_evidence"]["$assertion"]["anchor"],
        }
        links = load_fixture("ds10/receipt.json")["source_links"]
        self.assertEqual(len(links), 5)
        for link in links:
            anchor = expected[(link["target_id"], link["path"])]
            check_anchor(text, parse_anchor(anchor))
            self.assertEqual(link["anchor_digest"], anchor_digest(anchor["start"], anchor["end"], anchor["quote"]))


class NegativeVectorTests(unittest.TestCase):
    def _p13_entry(self):
        return next(e for e in manifest()["pin01_digests"] if e["id"] == "group_p1")

    def test_v1_n29_all_seven_forms_refused_in_group_binding(self):
        n29 = manifest()["n29"]
        self.assertEqual(len(n29["forms"]), 7)
        for form in n29["forms"]:
            with self.subTest(form=form):
                with self.assertRaises(PrimsError) as cm:
                    _group_binding(self._p13_entry(), base={n29["object_id"]: form})
                self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")

    def test_v1_n29_all_seven_forms_refused_in_approval_binding(self):
        n29 = manifest()["n29"]
        approval = load_fixture("pin01/approval.json")
        for form in n29["forms"]:
            with self.subTest(form=form):
                bad = copy.deepcopy(approval)
                bad["base"] = {n29["object_id"]: form}
                with self.assertRaises(PrimsError) as cm:
                    B.approval_digest(bad)
                self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
                self.assertFalse(pins.base_matches_pins(bad["base"], [("cfg_syn_pump_700", 2),
                                                                       ("cfg_syn_pump_700", 3)]))

    def test_v1_n29_reference_digests_differ_from_canonical(self):
        """Hashing the noncanonical forms directly (bypassing validation) gives
        the documented reference values, neither equal to the derived binding."""
        n29 = manifest()["n29"]
        entry = self._p13_entry()
        canonical = _group_binding(entry)
        descending = dict(canonical, base={"cfg_syn_pump_700": [3, 2]})
        reduced = dict(canonical, base={"cfg_syn_pump_700": 3})
        d_desc = C.digest("prims.review.group/1", descending)
        d_red = C.digest("prims.review.group/1", reduced)
        self.assertEqual(d_desc, n29["reference_group_digests"]["descending"])
        self.assertEqual(d_red, n29["reference_group_digests"]["reduced_to_current"])
        self.assertNotEqual(d_desc, entry["expected"])
        self.assertNotEqual(d_red, entry["expected"])

    def test_no_singleton_list_no_repair(self):
        with self.assertRaises(PrimsError):
            pins.validate_base({"cfg_syn_pump_700": [3]})
        with self.assertRaises(PrimsError):
            pins.derive_base([("cfg_syn_pump_700", 2), ("cfg_syn_pump_700", 2)])
        with self.assertRaises(PrimsError):
            pins.derive_base([("cfg_syn_pump_700", True)])

    def test_wrong_digest_domains(self):
        m = manifest()
        for entry in m["ds10_digests"] + m["pin01_digests"]:
            if entry["kind"] == "raw_text":
                continue
            correct = _compute(entry, m["texts"])
            for other in sorted(C.WIRE_DIGEST_DOMAINS - {entry["domain"]}):
                wrong = dict(entry, domain=other)
                if entry["kind"] in ("authority", "approval", "admission_operation"):
                    # recompute the same preimage under another domain
                    if entry["kind"] == "authority":
                        pre = B.authority_preimage(load_fixture(entry["file"]))
                    elif entry["kind"] == "approval":
                        pre = B.approval_binding(load_fixture(entry["file"]))
                    else:
                        pre = B.admission_operation(load_fixture(entry["file"]))
                    value = C.digest(other, pre)
                else:
                    value = _compute(wrong, m["texts"])
                self.assertNotEqual(value, correct, f'{entry["id"]} under {other}')
        with self.assertRaises(PrimsError):
            C.digest("prims.unregistered/1", {})

    def test_altered_preimages(self):
        m = manifest()
        texts = m["texts"]
        approval = load_fixture("ds10/approval.json")
        expected = next(e["expected"] for e in m["ds10_digests"] if e["id"] == "approval")
        # mutable fields are excluded: changing them keeps the binding digest
        changed = dict(approval, status="consumed", approved_at="2026-12-11T03:18:00+09:00")
        self.assertEqual(B.approval_digest(changed), expected)
        # every bound field changes the digest
        for key in B.APPROVAL_BINDING_KEYS:
            with self.subTest(field=key):
                alt = copy.deepcopy(approval)
                value = alt[key]
                if key == "base":
                    alt[key] = {"ins_syn_spectrometer_a": 8, "sm_syn_ga2o3_film": 4}
                elif key == "digest_profile":
                    alt[key] = "prims.canonical/other/1"
                    with self.assertRaises(PrimsError):
                        B.approval_digest(alt)
                    continue
                elif isinstance(value, int):
                    alt[key] = value + 1
                elif value.startswith("sha256:"):
                    alt[key] = "sha256:" + "0" * 64
                elif key == "catalog_version":
                    alt[key] = "prims.catalog/2"
                elif key == "group_key":
                    alt[key] = "g9"
                else:
                    alt[key] = value + "x"
                self.assertNotEqual(B.approval_digest(alt), expected)
        # an extra or missing field is refused, never silently hashed
        with self.assertRaises(PrimsError):
            B.approval_digest(dict(approval, extra="x"))
        with self.assertRaises(PrimsError):
            B.approval_digest({k: v for k, v in approval.items() if k != "catalog_digest"})
        # authority preimage: extra field refused; scope order matters
        meta = load_fixture("ds10/authority_metadata.json")
        with self.assertRaises(PrimsError):
            B.authority_digest(dict(meta, grant="x"))
        reordered = dict(meta, disclosure_scope=list(reversed(meta["disclosure_scope"])))
        self.assertNotEqual(B.authority_digest(reordered), meta["authority_binding_digest"])
        # one changed code point in the source text changes text_sha256
        text = texts["ds10_source"]["text"]
        self.assertNotEqual(C.text_sha256(text.replace("3次", "4次")), texts["ds10_source"]["text_sha256"])
        # receipt preimage: changing commit_seq changes the receipt digest
        receipt = load_fixture("ds10/receipt.json")
        self.assertNotEqual(C.digest("prims.admission.receipt/1", dict(receipt, commit_seq=43)),
                            next(e["expected"] for e in m["ds10_digests"] if e["id"] == "receipt"))

    def test_admission_operation_shape(self):
        op = load_fixture("ds10/admission_operation.json")
        self.assertEqual(op["scope"]["operation_kind"], "admission")  # DS-10 wire value preserved
        bad = copy.deepcopy(op)
        bad["scope"]["operation_kind"] = "admit"
        with self.assertRaises(PrimsError):
            B.admission_operation_digest(bad)
        bad = copy.deepcopy(op)
        bad["scope"]["issuer"] = None
        with self.assertRaises(PrimsError):
            B.admission_operation_digest(bad)


class FixtureFidelityTests(unittest.TestCase):
    """Each committed fixture equals a fenced JSON block in the design docs."""

    def test_fixture_files_match_design_documents(self):
        ds10, ds09 = design_doc("DS10_R1_MINIMUM_CONTRACT.md"), design_doc("DS09_R1_MINIMUM_CONTRACT.md")
        if ds10 is None or ds09 is None:
            self.skipTest("NOT_RUN: design documents not present beside product/")
        blocks = fenced_json_blocks(ds10) + fenced_json_blocks(ds09)
        files = ["ds10/catalog.json", "ds10/proposal.json", "ds10/cf01_group.json", "ds10/historical_pin.json",
                 "ds10/approval.json", "ds10/admission_operation.json", "ds10/receipt.json", "ds10/context.json",
                 "ds10/authority_metadata.json", "ds10/capture_request.json", "ds10/capture_ack.json",
                 "pin01/context.json", "pin01/authority_preimage.json", "pin01/proposal.json",
                 "pin01/approval.json", "pin01/admission_operation.json"]
        for rel in files:
            with self.subTest(fixture=rel):
                value = load_fixture(rel)
                matches = [b for b in blocks if C.canonical_text(b) == C.canonical_text(value)]
                self.assertTrue(matches, rel)

    def test_source_texts_appear_verbatim_in_documents(self):
        ds10 = design_doc("DS10_R1_MINIMUM_CONTRACT.md")
        if ds10 is None:
            self.skipTest("NOT_RUN: design documents not present beside product/")
        doc = ds10.read_text(encoding="utf-8")
        for name, t in manifest()["texts"].items():
            with self.subTest(text=name):
                self.assertIn(t["text"], doc)
                self.assertIn(t["text_sha256"], doc)


if __name__ == "__main__":
    unittest.main()
