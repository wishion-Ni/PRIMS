"""Fixture integrity and digest-vector consumers (V1-P03 pure portion, V1-P13 digests).

Digest recomputation uses ``DoubleDigest`` (a labeled test double). Matching the accepted
DS-10 values shows the double and WP02's preimage assembly agree with the specification;
it does NOT show that the WP01 canonicalization engine is correct.
"""

from __future__ import annotations

import hashlib
import json
import unittest

from prims.ai import context as cm
from prims.ai import revision_set as rs
from wp02_support import builders, loader, spec_extract
from wp02_support.doubles import DOUBLE_LABEL, DoubleDigest

D = DoubleDigest()

S25_SOURCE = "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。"


def _spec_available() -> bool:
    try:
        spec_extract.repo_root()
        return True
    except FileNotFoundError:
        return False


@unittest.skipUnless(_spec_available(), "DS-10 specification not present in this checkout")
class SpecSyncTest(unittest.TestCase):
    def test_spec_is_the_registration_baseline_text(self):
        _, digest = spec_extract.spec_lines()
        self.assertEqual(digest, spec_extract.SPEC_LF_SHA256)

    def test_every_stored_fixture_equals_its_spec_block(self):
        lines, _ = spec_extract.spec_lines()
        manifest = json.loads((loader.FIXTURES / "ds10" / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(set(manifest["blocks"]), set(spec_extract.BLOCKS))
        for name, (a, b, _label) in spec_extract.BLOCKS.items():
            with self.subTest(fixture=name):
                self.assertEqual(manifest["blocks"][name]["spec_fence_lines"], [a, b])
                self.assertEqual(loader.ds10(name), spec_extract.extract_block(lines, a, b))

    def test_every_code_used_exists_in_the_accepted_spec(self):
        from prims.ai import codes
        text = (spec_extract.repo_root() / spec_extract.SPEC_RELATIVE).read_text(encoding="utf-8")
        for code in codes.ALL_CODES:
            with self.subTest(code=code):
                self.assertIn(code, text)


class SourceTextTest(unittest.TestCase):
    def test_section35_source_text_and_anchors(self):
        ctx = loader.ds10("s62_context")
        text = ctx["source"]["text"]
        self.assertEqual(text, S25_SOURCE)
        self.assertEqual(len(text), 34)
        self.assertEqual(cm.text_sha256(text), ctx["source"]["text_sha256"])
        anchors = [(0, 2, "昨天"), (7, 15, "测量了氧化镓薄膜"), (3, 7, "光谱仪A"),
                   (10, 15, "氧化镓薄膜"), (15, 17, "3次"), (29, 33, "表面污染")]
        for s, e, q in anchors:
            self.assertEqual(text[s:e], q)

    def test_p13_source_text_anchors_and_micro_sign(self):
        ctx = loader.ds10("p13_context")
        text = ctx["source"]["text"]
        self.assertEqual(len(text), 41)
        self.assertIn("µ", text)            # MICRO SIGN, not GREEK SMALL LETTER MU
        self.assertNotIn("μ", text)
        self.assertEqual(cm.text_sha256(text), ctx["source"]["text_sha256"])
        for s, e, q in [(0, 9, "复核泵浦配置700"), (10, 22, "第2版记录狭缝20 µm"),
                        (23, 34, "第3版更正为50 µm"), (10, 34, "第2版记录狭缝20 µm，第3版更正为50 µm")]:
            self.assertEqual(text[s:e], q)

    def test_cf01_source_text_digest_and_anchors(self):
        t = loader.CF01_SOURCE_TEXT
        self.assertEqual(len(t), 100)
        self.assertEqual(cm.text_sha256(t), loader.CF01_SOURCE_SHA256)
        for s, e, q in [(0, 22, "2026-01-05 11:00-12:00"), (24, 28, "光谱仪A"), (30, 35, "氧化镓薄膜"),
                        (36, 41, "11:20"), (45, 54, "1240 ± 60"), (55, 59, "泵浦路径"),
                        (60, 71, "11:00-11:30"), (66, 71, "11:30"), (80, 91, "11:30-12:00"),
                        (77, 79, "C2"), (97, 99, "C3")]:
            self.assertEqual(t[s:e], q)


class DoubleSelfCheckTest(unittest.TestCase):
    """Fixed vectors of DS-10 section 3.4, run against the *double* only."""

    def test_double_is_labeled(self):
        self.assertIn("NOT THE WP01 ENGINE", DOUBLE_LABEL)

    def test_section34_canonical_vectors(self):
        cases = [
            ({"b": 2, "a": 1}, b'{"a":1,"b":2}', "43258cff783fe7036d8a43033f830adfc60ec037382473548ac742b888292777"),
            ({"z": "é", "a": "硅片"}, '{"a":"硅片","z":"é"}'.encode(), "ee0da484ebc431702ee6193dbbc0b5c1bc269c2a874c4d69df1abdac9814683c"),
            ({"q": {"definition": "volume", "value": "2.5", "unit": "uL"}},
             b'{"q":{"definition":"volume","unit":"uL","value":"2.5"}}',
             "1725349e2961bffdd54fe049d2e5378d9f084664f32527a470634ac31208e9f6"),
        ]
        for value, canon, sha in cases:
            self.assertEqual(D.canonical_bytes(value), canon)
            self.assertEqual(hashlib.sha256(canon).hexdigest(), sha)
        self.assertEqual(D.digest("prims.request.context/1", {"b": 2, "a": 1})[7:],
                         "7be1313185e02e4619e0ba2e0fc34d0b38bb8e8cb6c2db5bd0c91fda45efaa6f")

    def test_double_refuses_what_the_profile_refuses(self):
        for bad in ({"x": 1.0}, {"x": 2**53 + 1}, {"x": (1, 2)}, {1: "k"}):
            with self.assertRaises(ValueError):
                D.canonical_bytes(bad)


class Section35DigestTest(unittest.TestCase):
    """V1-P03 (recompute section 3.5) - the digests that depend on WP02-owned assembly."""

    CAT = "6d520851a93fad8389fe1b895752e51ff6d7d264cc89938383db14b6ba146983"
    CTX = "c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8"
    AUTH = "3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd"
    PROP = "0df721d07caebac42aa9b2eb4ad2b04fc9480ee2d147912313828fe465774a51"
    G1 = "5504dac190510b60153b1d678b693c02c00a26d307f9ea99403b5e4afbd1bec3"
    G2 = "877dc4c276665ab490873645ca8036d098a8668bfd99c25e1d7ecdb4347ceb0a"

    def test_catalog_context_authority_and_payload_digests(self):
        c = loader.ds10("s62_context")
        am = loader.ds10("s62_authority_metadata")
        self.assertEqual(D.digest(cm.CATALOG_DOMAIN, c["catalog"])[7:], self.CAT)
        self.assertEqual(D.digest(cm.CONTEXT_DOMAIN, c)[7:], self.CTX)
        pre = {k: v for k, v in am.items() if k not in ("disclosure_context_digest", "authority_binding_digest")}
        self.assertEqual(D.digest(cm.AUTHORITY_DOMAIN, pre)[7:], self.AUTH)
        self.assertEqual(D.digest("prims.proposal.payload/1", loader.ds10("s25_proposal"))[7:], self.PROP)

    def test_group_digests_use_locally_derived_base(self):
        p = loader.ds10("s25_proposal")
        for i, (gid, key, want) in enumerate([("grp_syn_measure", "g1", self.G1), ("grp_syn_config", "g2", self.G2)]):
            g = p["groups"][i]
            pre = rs.group_binding_preimage(
                group_id=gid, group_key=key, proposal_id="prop_syn_001", proposal_revision=1,
                context_digest="sha256:" + self.CTX, source=p["source"],
                catalog_version=p["catalog_version"], domain_id=p["domain_id"],
                base=rs.derive_base(rs.pins_of_group(g)), group=g)
            self.assertEqual(D.digest("prims.review.group/1", pre)[7:], want)

    def test_g1_base_is_integer_form_and_g2_is_empty(self):
        p = loader.ds10("s25_proposal")
        self.assertEqual(rs.derive_base(rs.pins_of_group(p["groups"][0])),
                         {"ins_syn_spectrometer_a": 7, "sm_syn_ga2o3_film": 4})
        self.assertEqual(rs.derive_base(rs.pins_of_group(p["groups"][1])), {})


class P13DigestTest(unittest.TestCase):
    CAT = "23f9888afcd642a0cf410d6fab031769a9988188df7a33f887440d447e523492"
    CTX = "15df411d738705a8caa911eb0c7aa638488f1e4d25ca88bb734b0a77cc7bd3b3"
    AUTH = "1596205d6cd3db46aafa5d3b1ee2f3f0e63e56395118c7e53f7bb78b32caae2b"
    PROP = "375077e446acfc12e014dbb10d300b92cd9384068c03dd0959282236874f8fcf"
    GRP = "7985aed1d6bf5a36dc93b9e255ff0859889fd5037d24a2ff9a46d12b98c40d0d"
    APPR = "86b7901e92581b3ff8443ba9954fd8e0744e3c9dbd33b94c00b59120dafce748"
    ADM = "fb31445560a25ebf0a1acb1b01efbb0f4690ad77c075a66fc5509f1c28f234b9"

    def _group_digest(self, base):
        p = loader.ds10("p13_proposal")
        pre = rs.group_binding_preimage(
            group_id="grp_syn_pin01", group_key="p1", proposal_id="prop_syn_pin01", proposal_revision=1,
            context_digest="sha256:" + self.CTX, source=p["source"], catalog_version=p["catalog_version"],
            domain_id=p["domain_id"], base=base, group=p["groups"][0])
        return D.digest("prims.review.group/1", pre)[7:]

    def test_p13_digests(self):
        c = loader.ds10("p13_context")
        self.assertEqual(D.digest(cm.CATALOG_DOMAIN, c["catalog"])[7:], self.CAT)
        self.assertEqual(D.digest(cm.CONTEXT_DOMAIN, c)[7:], self.CTX)
        self.assertEqual(D.digest(cm.AUTHORITY_DOMAIN, loader.ds10("p13_authority_preimage"))[7:], self.AUTH)
        self.assertEqual(D.digest("prims.proposal.payload/1", loader.ds10("p13_proposal"))[7:], self.PROP)
        self.assertEqual(D.digest("prims.approval/1", loader.ds10("p13_approval_binding"))[7:], self.APPR)
        self.assertEqual(D.digest("prims.admission.operation/1", loader.ds10("p13_admission_operation"))[7:], self.ADM)

    def test_p13_group_digest_over_canonical_base(self):
        g = loader.ds10("p13_proposal")["groups"][0]
        base = rs.derive_base(rs.pins_of_group(g))
        self.assertEqual(base, {"cfg_syn_pump_700": [2, 3]})
        self.assertEqual(self._group_digest(base), self.GRP)
        self.assertEqual(loader.ds10("p13_approval_binding")["base"], base)

    def test_n29_reference_digests_differ_from_the_derived_binding(self):
        """The two reference digests printed in V1-N29 cannot satisfy an approval over the canonical value."""
        self.assertEqual(self._group_digest({"cfg_syn_pump_700": [3, 2]}),
                         "20cf1f850d205f6654b9025d7f616b24dd4e9d9b62760332856cce43506a83e8")
        self.assertEqual(self._group_digest({"cfg_syn_pump_700": 3}),
                         "c6059b26338c5d199fc61dcc7413b01aa26cbc05925e4e6c62fa9f87e309a05c")
        self.assertNotEqual(self._group_digest({"cfg_syn_pump_700": [3, 2]}), self.GRP)
        self.assertNotEqual(self._group_digest({"cfg_syn_pump_700": 3}), self.GRP)


if __name__ == "__main__":
    unittest.main()
