"""Stage A: strict parsing negatives, no coercion, no normalization, IDs, text."""

from __future__ import annotations

import unittest
import unicodedata

from prims.core import canonical as C
from prims.core import ids, text, timeutil
from prims.core.errors import CODES, NotImplementedYet, PrimsError


def code_of(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except PrimsError as exc:
        return exc.code
    return None


class StrictParseTests(unittest.TestCase):
    def test_ds10_negative_vectors(self):
        self.assertEqual(code_of(C.strict_loads, b'{"a":1,"a":2}'), "CANON_DUPLICATE_KEY")
        self.assertEqual(code_of(C.strict_loads, b'{"x":1.0}'), "CANON_FLOAT_FORBIDDEN")
        self.assertEqual(code_of(C.strict_loads, b'"\\ud800"'), "CANON_SURROGATE")
        self.assertEqual(code_of(C.strict_loads, b"9007199254740993"), "CANON_INT_RANGE")
        self.assertEqual(code_of(C.strict_loads, b'"\xff"'), "JSON_ENCODING")
        self.assertEqual(code_of(C.strict_loads, b"[" * 13 + b"]" * 13), "CANON_DEPTH")
        self.assertEqual(code_of(C.strict_loads, b'"' + b"a" * (64 * 1024) + b'"'), "CANON_SIZE")

    def test_more_negatives(self):
        for raw, code in [
            (b"1e3", "CANON_FLOAT_FORBIDDEN"), (b"NaN", "CANON_FLOAT_FORBIDDEN"),
            (b"Infinity", "CANON_FLOAT_FORBIDDEN"), (b"-Infinity", "CANON_FLOAT_FORBIDDEN"),
            (b"-0.0", "CANON_FLOAT_FORBIDDEN"), (b"12345678901234567", "CANON_INT_RANGE"),
            (b"\xef\xbb\xbf{}", "JSON_ENCODING"), (b"{", "JSON_MALFORMED"), (b"{}x", "JSON_MALFORMED"),
            (b'{"a":1,}', "JSON_MALFORMED"), (b"", "JSON_MALFORMED"), (b'"\\udc00x"', "CANON_SURROGATE"),
            (b'{"\\ud800":1}', "CANON_SURROGATE"), (b'{"a":"\\ud83d\\ude00\\ud800"}', "CANON_SURROGATE"),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(code_of(C.strict_loads, raw), code)
        self.assertEqual(code_of(C.strict_loads, "{}"), "JSON_ENCODING")  # str input refused
        keys = b"{" + b",".join(b'"k%d":1' % i for i in range(65)) + b"}"
        self.assertEqual(code_of(C.strict_loads, keys), "CANON_SIZE")
        items = b"[" + b",".join(b"1" for _ in range(201)) + b"]"
        self.assertEqual(code_of(C.strict_loads, items), "CANON_SIZE")

    def test_depth_prescan_ignores_brackets_in_strings(self):
        self.assertEqual(C.strict_loads(b'{"a":"[[[[[[[[[[[[[[[[[[[["}'), {"a": "[" * 20})
        self.assertEqual(C.strict_loads(b'{"a":"\\"[[[[[[[[[[[[[[[[[[[["}'), {"a": '"' + "[" * 20})

    def test_boundary_values_accepted(self):
        self.assertEqual(C.strict_loads(b"9007199254740992"), 2 ** 53)
        self.assertEqual(C.strict_loads(b"-9007199254740992"), -(2 ** 53))
        self.assertEqual(C.strict_loads(b"[" * 12 + b"]" * 12), [[[[[[[[[[[[]]]]]]]]]]]])
        self.assertEqual(C.strict_loads('"😀"'.encode()), "😀")
        self.assertEqual(C.strict_loads(b'"\\ud83d\\ude00"'), "😀")  # escaped valid pair

    def test_loads_canonical_requires_canonical_bytes(self):
        self.assertEqual(C.loads_canonical(b'{"a":1,"b":2}'), {"a": 1, "b": 2})
        self.assertEqual(code_of(C.loads_canonical, b'{"b":2,"a":1}'), "CANON_UNSUPPORTED_TYPE")
        self.assertEqual(code_of(C.loads_canonical, b'{"a": 1}'), "CANON_UNSUPPORTED_TYPE")

    def test_digest_canonical_text_rejects_noncanonical(self):
        self.assertEqual(C.digest_canonical_text("prims.catalog/1", '{"a":1}'), C.digest("prims.catalog/1", {"a": 1}))
        with self.assertRaises(PrimsError):
            C.digest_canonical_text("prims.catalog/1", '{ "a":1}')


class NoCoercionTests(unittest.TestCase):
    def test_bool_is_not_int(self):
        self.assertEqual(C.canonical_text([True, 1, False, 0]), "[true,1,false,0]")
        self.assertNotEqual(C.digest("prims.catalog/1", {"a": True}), C.digest("prims.catalog/1", {"a": 1}))
        with self.assertRaises(PrimsError):
            ids.require_revision(True, "r")
        with self.assertRaises(PrimsError):
            ids.require_revision(1.0, "r")

    def test_unsupported_python_types(self):
        for bad in [(1, 2), {1: "a"}, {"a": 1.5}, b"x", {1, 2}, object()]:
            with self.subTest(bad=type(bad).__name__):
                self.assertIsNotNone(code_of(C.canonical_bytes, bad))

    def test_no_unicode_normalization(self):
        nfc = "é"
        nfd = unicodedata.normalize("NFD", nfc)
        self.assertNotEqual(C.canonical_bytes(nfc), C.canonical_bytes(nfd))
        self.assertNotEqual(C.text_sha256(nfc), C.text_sha256(nfd))
        for s in [" ", "µ", "μ", "Å", "Å", "Å", "x́", " "]:
            self.assertEqual(C.strict_loads(C.canonical_bytes(s)), s)

    def test_control_characters_escaped(self):
        self.assertEqual(C.canonical_text("a\nb\x00\x1f"), '"a\\nb\\u0000\\u001f"')

    def test_raw_sha256_requires_bytes(self):
        self.assertEqual(code_of(C.raw_sha256, "text"), "CANON_UNSUPPORTED_TYPE")


class IdTests(unittest.TestCase):
    def test_generated_ids_are_opaque(self):
        a, b = ids.new_id("rec"), ids.new_id("rec")
        self.assertNotEqual(a, b)
        self.assertTrue(ids.is_id(a))
        with self.assertRaises(AssertionError):
            ids.new_id("bogus")

    def test_supplied_ids_not_normalized(self):
        for bad in ["", "Rec_x", "rec x", "rec_", "rec_ü", " rec_a", "rec_a ", 5, None, "rec_a\n"]:
            self.assertFalse(ids.is_id(bad), repr(bad))
        self.assertTrue(ids.is_id("actor_owner_synthetic"))
        self.assertTrue(ids.is_operation_id("capop_syn_001"))
        self.assertFalse(ids.is_operation_id("capop syn"))
        self.assertTrue(ids.is_catalog_version("prims.catalog/pin01-v1"))
        self.assertFalse(ids.is_catalog_version("prims.catalog"))

    def test_revision_ref_is_exact(self):
        self.assertLess(ids.RevisionRef("rec_a", 2), ids.RevisionRef("rec_a", 3))
        with self.assertRaises(PrimsError):
            ids.RevisionRef("rec_a", 0)
        with self.assertRaises(PrimsError):
            ids.RevisionRef("rec_a", True)


class TextTests(unittest.TestCase):
    def test_decode_utf8_exact(self):
        self.assertEqual(text.decode_utf8_exact("µ x".encode()), "µ x")
        self.assertEqual(text.decode_utf8_exact(b"\xef\xbb\xbfa"), "﻿a")  # BOM kept as a character
        for bad in [b"\xff", b"\xc0\x80", b"\xed\xa0\x80", b"\xe2\x82"]:
            self.assertEqual(code_of(text.decode_utf8_exact, bad), "CAP_UNSUPPORTED_ENCODING")

    def test_anchors_are_code_points(self):
        s = "昨天用光谱仪A测量了氧化镓薄膜3次"
        a = text.find_anchor(s, "氧化镓薄膜")
        self.assertEqual((a.start, a.end), (10, 15))
        text.check_anchor(s, a)
        with self.assertRaises(PrimsError):
            text.check_anchor(s, text.Anchor(10, 15, "氧化镓薄"))
        with self.assertRaises(PrimsError):
            text.parse_anchor({"start": True, "end": 2, "quote": "x"})
        with self.assertRaises(PrimsError):
            text.parse_anchor({"start": 0, "end": 2, "quote": "xy", "extra": 1})
        with self.assertRaises(PrimsError):
            text.parse_anchor({"start": 2, "end": 2, "quote": "x"})
        # astral characters count as one scalar each
        s2 = "a😀b"
        self.assertEqual(text.find_anchor(s2, "b").start, 2)

    def test_require_text(self):
        self.assertEqual(code_of(text.require_text, "", "f"), "VAL_INVALID")
        self.assertEqual(code_of(text.require_text, "\ud800", "f"), "VAL_INVALID")


class TimeTests(unittest.TestCase):
    def test_rfc3339_explicit_offset_only(self):
        timeutil.parse_rfc3339("2026-12-11T09:30:00+09:00", "t")
        timeutil.parse_rfc3339("2026-12-11T00:30:00Z", "t")
        timeutil.parse_rfc3339("2026-12-11T09:30:00.120+09:00", "t")
        for bad in ["2026-12-11T09:30:00", "2026-12-11 09:30:00+09:00", "2026-12-11", "2026-02-30T00:00:00Z",
                    "2026-12-11T09:30:00+0900", "2026-12-11T24:00:00Z", 5]:
            with self.subTest(bad=bad):
                self.assertIsNotNone(code_of(timeutil.parse_rfc3339, bad, "t"))
        self.assertTrue(timeutil.is_offset("-00:00"))
        self.assertFalse(timeutil.is_offset("+9:00"))


class ErrorRegistryTests(unittest.TestCase):
    def test_codes_and_detail_allowlist(self):
        # DS-10 §4.3 namespaces (REQ_/RESP_/REC_/DIAG_ registered at wp01-i1/3), DS-09 §6.5 REV_STALE_GROUP and
        # the DS-10 §4.2 proposal-level NO_REVIEWABLE_GROUP; the WP01 local families are unchanged.
        for code, spec in CODES.items():
            self.assertTrue(code == "NO_REVIEWABLE_GROUP" or code.split("_")[0] in {
                "CANON", "JSON", "CAP", "AUTH", "ADM", "APPR", "GROUP", "EFF", "REQ", "RESP", "REC", "DIAG", "REV",
                "STORE", "MAN", "VAL", "CAT", "QRY", "OP", "INT", "WP"}, code)
        with self.assertRaises(AssertionError):
            PrimsError("NOT_A_CODE")
        with self.assertRaises(AssertionError):
            PrimsError("VAL_INVALID", "x", secret="y")
        err = PrimsError("VAL_INVALID", "x", path="a" * 500)
        self.assertLessEqual(len(err.as_dict()["detail"]["path"]), 120)

    def test_not_implemented_is_typed_failure(self):
        err = NotImplementedYet("admit_group", "WP03")
        self.assertEqual(err.code, "WP_NOT_IMPLEMENTED")
        self.assertEqual(err.outcome, "not_implemented")
        self.assertEqual(err.as_dict()["detail"], {"checkpoint": "I-1", "owner_package": "WP03"})


if __name__ == "__main__":
    unittest.main()
