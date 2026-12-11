"""Strict proposal validation: malformed, stale, unauthorized, unknown fields."""

import copy
import json
import unittest

from support import FIXTURE, OWNER, SliceTest
from prims_ds12 import canonical, service
from prims_ds12.store import PrimsError


class ValidationTests(SliceTest):
    def setUp(self):
        super().setUp()
        self.src = self.capture()
        self.req = self.request(self.src["source_id"])
        self.good = self.fixture_payload(self.req)

    def assertIngestFails(self, payload, outcome, code="invalid_proposal"):
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            self.ingest(self.req, payload)
        self.assertOutcome(ctx, outcome, code)
        after = self.counts()
        self.assertEqual(after["proposal"], before["proposal"])
        self.assertEqual(after["object"], before["object"])
        self.assertEqual(after["held_response"], before["held_response"] + 1)
        return ctx.exception

    def mutated(self, fn):
        p = copy.deepcopy(self.good)
        fn(p)
        return p

    def test_good_fixture_is_valid(self):
        ready = self.ingest(self.req, self.good)
        self.assertEqual(ready["outcome"], "proposal_ready")

    def test_malformed_json(self):
        self.assertIngestFails('{"schema": ', "rejected", "malformed_response")

    def test_oversized(self):
        p = self.mutated(lambda p: p["groups"][0].__setitem__("summary", "x" * 3999))
        p["unresolved"] = [copy.deepcopy(p["unresolved"][0]) for _ in range(30)]
        raw = json.dumps(p, ensure_ascii=False).encode("utf-8") + b" " * canonical.MAX_BYTES
        self.assertIngestFails(raw, "rejected", "malformed_response")

    def test_duplicate_key(self):
        raw = json.dumps(self.good, ensure_ascii=False)
        raw = raw.replace('"schema":', '"schema": "x", "schema":', 1)
        self.assertIngestFails(raw, "rejected", "malformed_response")

    def test_nonfinite_numbers(self):
        for bad in ("NaN", "Infinity", "-Infinity", "1e999"):
            self.fresh()
            raw = json.dumps(self.good, ensure_ascii=False)
            raw = raw.replace('"attempt_count": 3', f'"attempt_count": {bad}', 1)
            self.assertIn(bad, raw)
            self.assertIngestFails(raw, "rejected", "malformed_response")

    def test_excessive_depth(self):
        p = self.mutated(lambda p: None)
        nest = {"unknown": True}
        for _ in range(20):
            nest = {"x": nest}
        p["groups"][0]["operations"][0]["attributes"]["observation"] = nest
        self.assertIngestFails(p, "rejected", "malformed_response")

    def test_unknown_top_level_field_cannot_grant_authority(self):
        p = self.mutated(lambda p: p.__setitem__("grant", {"actor": "model", "operations": ["admit"]}))
        err = self.assertIngestFails(p, "rejected")
        self.assertIn("unknown field", json.dumps(err.detail["report"]))
        rows = self.store.conn.execute("SELECT count(*) FROM grant_ WHERE actor='model'").fetchone()[0]
        self.assertEqual(rows, 0)

    def test_unknown_operation_and_fields(self):
        self.assertIngestFails(self.mutated(
            lambda p: p["groups"][0]["operations"].append({"op": "delete_object", "existing_id": "x"})),
            "rejected")
        self.fresh()
        self.assertIngestFails(self.mutated(
            lambda p: p["groups"][0]["operations"][0].__setitem__("sql", "DROP TABLE object")), "rejected")
        self.fresh()
        self.assertIngestFails(self.mutated(
            lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("lot_number", "L1")), "rejected")
        self.fresh()
        self.assertIngestFails(self.mutated(
            lambda p: p["groups"][0]["operations"][0].__setitem__("type", "superuser")), "rejected")
        self.fresh()
        self.assertIngestFails(self.mutated(
            lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("attempt_count", "3")),
            "rejected")

    def _relation(self, p):
        return next(op for op in p["groups"][0]["operations"] if op["op"] == "add_relation")

    def test_wrong_or_out_of_scope_identifier(self):
        other = service.add_domain(self.store, "other-owner", FIXTURE["other_domain"])
        hidden = service.create_object_manual(self.store, "other-owner", other, "specimen", "硅片-99")
        for i, bad_id in enumerate((hidden["object_id"], "obj_doesnotexist")):
            if i:
                self.fresh()
            p = copy.deepcopy(self.good)
            self._relation(p)["object"]["existing_id"] = bad_id
            err = self.assertIngestFails(p, "rejected")
            self.assertIn("authorized candidates", json.dumps(err.detail["report"], ensure_ascii=False))

    def test_wrong_expected_revision(self):
        p = copy.deepcopy(self.good)
        self._relation(p)["object"]["expected_revision"] = 7
        self.assertIngestFails(p, "rejected")

    def test_wrong_request_id_held_not_matched_by_content(self):
        p = self.mutated(lambda p: p.__setitem__("request_id", "req_other"))
        self.assertIngestFails(p, "held")

    def test_wrong_source_hash_rejected(self):
        p = self.mutated(lambda p: p["source"].__setitem__("text_sha256", "sha256:" + "0" * 64))
        self.assertIngestFails(p, "rejected")

    def test_wrong_domain_rejected(self):
        self.assertIngestFails(self.mutated(lambda p: p.__setitem__("domain_id", "dom_x")), "rejected")

    def test_stale_source_revision_held(self):
        service.correct_source(self.store, OWNER, self.src["source_id"], "已更正的记录")
        self.assertIngestFails(self.good, "held")

    def test_stale_base_revision_held(self):
        film = self.ids["film"]
        service.revise_object(self.store, OWNER, film, 1, attributes={"material": "Ga2O3", "note": "corrected"})
        self.assertIngestFails(self.good, "held")

    def test_catalog_mismatch_held(self):
        self.assertIngestFails(self.mutated(lambda p: p.__setitem__("catalog_version", "ds12-catalog/0")),
                               "held")

    def test_anchor_must_match_pinned_source(self):
        p = self.mutated(lambda p: p["groups"][0]["operations"][0]["anchor"].__setitem__("quote", "伪造引用"))
        self.assertIngestFails(p, "rejected")

    def test_temp_reference_must_be_closed_within_group(self):
        p = copy.deepcopy(self.good)
        rel = self._relation(p)
        p["groups"].append({"group_key": "g2", "summary": "dangling", "operations": [rel]})
        p["groups"][0]["operations"].remove(rel)
        self.assertIngestFails(p, "rejected")

    def test_embedded_instruction_is_inert(self):
        grants_before = self.store.conn.execute("SELECT count(*), sum(revoked) FROM grant_").fetchone()
        src = self.capture("injection")
        req = self.request(src["source_id"])
        ready = self.ingest(req, self.fixture_payload(req))
        self.assertEqual(ready["outcome"], "proposal_ready")
        self.assertEqual(self.counts()["object"], 4)
        ops = {op["op"] for g in ready["review"]["groups"] for op in g["operations"]}
        self.assertLessEqual(ops, {"create_object", "add_relation"})
        self.assertEqual(self.store.conn.execute("SELECT count(*), sum(revoked) FROM grant_").fetchone(),
                         grants_before)

    def test_late_duplicate_and_unmatched_responses_held(self):
        self.ingest(self.req, self.good)
        before = self.counts()
        dup = self.ingest(self.req, self.good)
        self.assertEqual((dup["outcome"], dup["code"]), ("held", "duplicate_or_late_response"))
        unmatched = service.ingest_response(self.store, OWNER, "req_unknown",
                                            json.dumps(self.good, ensure_ascii=False))
        self.assertEqual((unmatched["outcome"], unmatched["code"]), ("held", "unmatched_request"))
        after = self.counts()
        self.assertEqual(after["proposal"], before["proposal"])
        self.assertEqual(after["held_response"], before["held_response"] + 2)

    def test_response_after_rejection_is_not_accepted_as_retry(self):
        self.assertIngestFails('{"bad"', "rejected", "malformed_response")
        late = self.ingest(self.req, self.good)
        self.assertEqual((late["outcome"], late["code"]), ("held", "duplicate_or_late_response"))
        self.assertEqual(self.counts()["proposal"], 0)


if __name__ == "__main__":
    unittest.main()
