"""Strict response parsing boundary (DS-10 §3.1, §3.3, §4.2 ``RESP_STRUCTURE``; V1-N10)."""

from __future__ import annotations

import hashlib
import json
import unittest

from prims.ai import codes, wire
from prims.ai.limits import V1_LIMITS
from wp02_support import builders, loader

CANARY = "CANARY_SECRET_a9f3"


def parse(data: bytes):
    return wire.parse_response(wire.RawResponse.of(data))


def rejected(test, data: bytes, detail: str):
    r = parse(data)
    test.assertIsInstance(r, wire.ParseFailure)
    test.assertEqual(r.finding.code, codes.RESP_STRUCTURE)
    test.assertEqual(r.finding.scope, "envelope")
    test.assertEqual(r.finding.outcome, "rejected")
    test.assertEqual(r.finding.detail, detail)
    return r


class StageTypesTest(unittest.TestCase):
    def test_raw_parsed_validated_are_distinct_types(self):
        data = loader.raw(builders.s25_proposal())
        raw = wire.RawResponse.of(data)
        self.assertEqual(raw.raw_sha256, "sha256:" + hashlib.sha256(data).hexdigest())
        parsed = wire.parse_response(raw)
        self.assertIsInstance(parsed, wire.ParsedResponse)
        self.assertEqual(parsed.raw_sha256, raw.raw_sha256)
        self.assertNotIsInstance(parsed, wire.RawResponse)
        out = builders.run_bytes(data)
        self.assertEqual(out.raw_sha256, raw.raw_sha256)  # carried as byte identity only
        self.assertIsNotNone(out.validated)

    def test_raw_response_requires_bytes(self):
        with self.assertRaises(TypeError):
            wire.RawResponse.of("text")  # type: ignore[arg-type]

    def test_valid_fixture_payload_parses(self):
        r = parse(loader.raw(builders.s25_proposal()))
        self.assertEqual(r.value, builders.s25_proposal())


class NegativeVectorN10Test(unittest.TestCase):
    """V1-N10 float / duplicate key / lone surrogate / oversize / 2^53+1."""

    def test_float(self):
        rejected(self, b'{"x": 1.0}', codes.CANON_FLOAT_FORBIDDEN)
        rejected(self, b'{"x": 1e2}', codes.CANON_FLOAT_FORBIDDEN)
        rejected(self, b'{"x": -0.0}', codes.CANON_FLOAT_FORBIDDEN)

    def test_non_finite_constants(self):
        for c in (b"NaN", b"Infinity", b"-Infinity"):
            rejected(self, b'{"x": ' + c + b"}", codes.CANON_FLOAT_FORBIDDEN)

    def test_duplicate_key(self):
        rejected(self, b'{"a": 1, "a": 2}', codes.CANON_DUPLICATE_KEY)
        rejected(self, b'{"a": 1, "\\u0061": 2}', codes.CANON_DUPLICATE_KEY)     # same key after unescape
        rejected(self, b'{"o": {"k": 1, "k": 1}}', codes.CANON_DUPLICATE_KEY)    # nested, equal values

    def test_lone_surrogate(self):
        rejected(self, b'{"x": "\\ud800"}', codes.CANON_SURROGATE)
        rejected(self, b'{"x": "\\udfff"}', codes.CANON_SURROGATE)
        rejected(self, b'{"\\ud800": 1}', codes.CANON_SURROGATE)                  # in a key
        rejected(self, b'{"x": "\\ude00\\ud83d"}', codes.CANON_SURROGATE)         # reversed pair

    def test_valid_surrogate_pair_is_accepted_and_preserved(self):
        r = parse(b'{"x": "\\ud83d\\ude00"}')
        self.assertEqual(r.value, {"x": "\U0001F600"})

    def test_integer_range(self):
        self.assertEqual(parse(b'{"x": 9007199254740992}').value, {"x": 2**53})
        self.assertEqual(parse(b'{"x": -9007199254740992}').value, {"x": -(2**53)})
        rejected(self, b'{"x": 9007199254740993}', codes.CANON_INT_RANGE)
        rejected(self, b'{"x": -9007199254740993}', codes.CANON_INT_RANGE)

    def test_huge_integer_is_rejected_without_conversion(self):
        rejected(self, b'{"x": ' + b"9" * 5000 + b"}", codes.CANON_INT_RANGE)

    def test_oversize(self):
        pad = "a" * (V1_LIMITS.proposal_payload_bytes)  # payload larger than 64 KiB once wrapped
        rejected(self, json.dumps({"x": pad}).encode(), codes.CANON_SIZE)

    def test_byte_limit_boundary_is_exactly_64_kib(self):
        body = b'{"x": "' + b"a" * (V1_LIMITS.proposal_payload_bytes - 12) + b'"}'
        self.assertLessEqual(len(body), V1_LIMITS.proposal_payload_bytes)
        # inside the byte limit; rejected here only by the 4,000 code point string limit
        rejected(self, body, codes.CANON_SIZE)
        edge = b" " * (V1_LIMITS.proposal_payload_bytes - 2) + b"{}"
        self.assertEqual(len(edge), V1_LIMITS.proposal_payload_bytes)
        self.assertEqual(parse(edge).value, {})
        rejected(self, b" " + edge, codes.CANON_SIZE)

    def test_invalid_utf8(self):
        rejected(self, b'{"x": "\xff\xfe"}', codes.CANON_UNSUPPORTED_TYPE)
        rejected(self, b'{"x": "\xc3("}', codes.CANON_UNSUPPORTED_TYPE)

    def test_bom_is_refused_not_stripped(self):
        rejected(self, b"\xef\xbb\xbf{}", codes.CANON_UNSUPPORTED_TYPE)


class StructuralLimitsTest(unittest.TestCase):
    def _nest(self, depth: int) -> bytes:
        return b'{"k":' * (depth - 1) + b"{}" + b"}" * (depth - 1)

    def test_depth_12_accepted_13_rejected(self):
        self.assertIsInstance(parse(self._nest(12)), wire.ParsedResponse)
        rejected(self, self._nest(13), codes.CANON_DEPTH)

    def test_list_depth_counts_too(self):
        ok = b'{"a":' + b"[" * 11 + b"]" * 11 + b"}"
        bad = b'{"a":' + b"[" * 12 + b"]" * 12 + b"}"
        self.assertIsInstance(parse(ok), wire.ParsedResponse)
        rejected(self, bad, codes.CANON_DEPTH)

    def test_scalar_inside_a_depth_12_container_is_accepted(self):
        data = b'{"k":' * 11 + b'{"leaf": 1}' + b"}" * 11
        self.assertEqual(data.count(b"{"), 12)
        self.assertIsInstance(parse(data), wire.ParsedResponse)

    def test_hostile_nesting_never_reaches_the_recursion_limit(self):
        for data in (b"[" * 200_000, b'{"a":' * 50_000):
            r = parse(data)
            self.assertIsInstance(r, wire.ParseFailure)

    def test_brackets_inside_strings_do_not_count(self):
        self.assertIsInstance(parse(json.dumps({"x": "[" * 500 + "{" * 500}).encode()), wire.ParsedResponse)
        self.assertIsInstance(parse(b'{"x": "\\"[[[[[[[[[[[[[[[[[["}'), wire.ParsedResponse)

    def test_key_count(self):
        ok = {f"k{i}": i for i in range(64)}
        self.assertIsInstance(parse(json.dumps(ok).encode()), wire.ParsedResponse)
        rejected(self, json.dumps({**ok, "extra": 1}).encode(), codes.CANON_SIZE)

    def test_list_item_count(self):
        self.assertIsInstance(parse(json.dumps({"a": list(range(200))}).encode()), wire.ParsedResponse)
        rejected(self, json.dumps({"a": list(range(201))}).encode(), codes.CANON_SIZE)

    def test_string_length_in_code_points(self):
        self.assertIsInstance(parse(json.dumps({"a": "硅" * 4000}, ensure_ascii=False).encode()), wire.ParsedResponse)
        rejected(self, json.dumps({"a": "硅" * 4001}, ensure_ascii=False).encode(), codes.CANON_SIZE)
        rejected(self, json.dumps({"硅" * 4001: 1}, ensure_ascii=False).encode(), codes.CANON_SIZE)

    def test_string_limit_counts_code_points_not_utf16_or_bytes(self):
        astral = "\U0001F600" * 4000  # 4000 code points, 16000 UTF-8 bytes
        self.assertIsInstance(parse(json.dumps({"a": astral}, ensure_ascii=False).encode()), wire.ParsedResponse)


class MalformedJsonTest(unittest.TestCase):
    def test_not_json_and_non_object_documents(self):
        for data in (b"", b"   ", b"not json", b"{", b'{"a":}', b"[]", b'"s"', b"1", b"null", b"true",
                     b'{"a": 1} trailing', b'{"a": 1}{"b": 2}', b"{'a': 1}", b'{"a": 01}', b'{"a": +1}'):
            with self.subTest(data=data[:20]):
                r = parse(data)
                self.assertIsInstance(r, wire.ParseFailure)
                self.assertEqual(r.finding.code, codes.RESP_STRUCTURE)

    def test_failures_never_contain_input_fragments(self):
        for data in (b'{"' + CANARY.encode() + b'": 1.5}', ('{"k": "%s", "k": 1}' % CANARY).encode(),
                     ('{"k": %s}' % CANARY).encode(), ('{"%s": "\\ud800"}' % CANARY).encode()):
            r = parse(data)
            self.assertIsInstance(r, wire.ParseFailure)
            self.assertNotIn(CANARY, repr(r))
            self.assertNotIn(CANARY, json.dumps(r.finding.outward()))

    def test_accepts_exactly_what_is_allowed(self):
        r = parse(b'{"a": null, "b": true, "c": [1, -1, 0, "x"], "d": {"e": ""}}')
        self.assertEqual(r.value, {"a": None, "b": True, "c": [1, -1, 0, "x"], "d": {"e": ""}})

    def test_whitespace_and_unicode_are_preserved_without_normalization(self):
        text = "é     \r\n"  # combining mark, NBSP, paragraph separator, CRLF
        r = parse(json.dumps({"t": text}, ensure_ascii=False).encode())
        self.assertEqual(r.value["t"], text)


class OutcomeMappingTest(unittest.TestCase):
    def test_all_structure_faults_are_rejected_resp_structure_with_no_proposal(self):
        for data in (b'{"x": 1.0}', b'{"a":1,"a":2}', b'{"x":"\\ud800"}', b'{"x":9007199254740993}', b"\xff"):
            out = builders.run_bytes(data)
            self.assertEqual((out.kind, out.envelope_finding.code), ("rejected", codes.RESP_STRUCTURE))
            self.assertFalse(out.proposal_may_be_stored)
            self.assertIsNone(out.validated)


if __name__ == "__main__":
    unittest.main()
