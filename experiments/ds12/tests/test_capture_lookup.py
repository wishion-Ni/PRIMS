"""Capture-first, identity, bounded CJK lookup and scope."""

import socket
import unittest
from unittest import mock

from support import FIXTURE, OWNER, SliceTest
from prims_ds12 import service
from prims_ds12.store import PrimsError


class CaptureTests(SliceTest):
    def test_identical_text_captures_are_distinct_sources(self):
        a = self.capture()
        b = self.capture()
        self.assertNotEqual(a["source_id"], b["source_id"])
        va = service.source_view(self.store, OWNER, a["source_id"])
        vb = service.source_view(self.store, OWNER, b["source_id"])
        self.assertEqual(va["revisions"][0]["text"], vb["revisions"][0]["text"])
        self.assertEqual(self.counts()["source_capture"], 2)

    def test_capture_persists_before_any_enrichment_and_without_network(self):
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network used")):
            src = self.capture()
            self.reopen()
            view = service.source_view(self.store, OWNER, src["source_id"])
        self.assertEqual(view["revisions"][0]["text"], FIXTURE["notes"]["main"])
        self.assertEqual(self.counts()["proposal_request"], 0)

    def test_time_offset_kept_and_never_guessed(self):
        with_offset = self.capture()
        self.assertEqual(with_offset["captured_offset"], "+09:00")
        self.assertEqual(with_offset["captured_utc"], "2026-12-11T00:30:00+00:00")
        naive = service.capture_source(self.store, OWNER, self.dom, "note", "2026-12-11T09:30:00")
        self.assertEqual(naive["captured_offset"], "unknown")
        self.assertIsNone(naive["captured_utc"])
        none = service.capture_source(self.store, OWNER, self.dom, "note")
        self.assertEqual(none["captured_offset"], "unknown")

    def test_source_correction_creates_revision_and_keeps_original(self):
        src = self.capture()
        service.correct_source(self.store, OWNER, src["source_id"], "corrected text")
        view = service.source_view(self.store, OWNER, src["source_id"])
        self.assertEqual([r["revision"] for r in view["revisions"]], [1, 2])
        self.assertEqual(view["revisions"][0]["text"], FIXTURE["notes"]["main"])

    def test_raw_note_search_without_ai(self):
        a = self.capture()
        self.capture("plain")
        found = service.search_sources(self.store, OWNER, self.dom, "表面")
        self.assertEqual([i["source_id"] for i in found["items"]], [a["source_id"]])
        self.assertEqual(service.search_sources(self.store, OWNER, self.dom, "%")["items"], [])
        service.correct_source(self.store, OWNER, a["source_id"], "已更正：无关内容")
        self.assertEqual(service.search_sources(self.store, OWNER, self.dom, "表面")["items"], [])

    def test_empty_and_oversized_capture_rejected(self):
        with self.assertRaises(PrimsError) as ctx:
            service.capture_source(self.store, OWNER, self.dom, "   ")
        self.assertOutcome(ctx, "rejected", "empty_capture")
        with self.assertRaises(PrimsError) as ctx:
            service.capture_source(self.store, OWNER, self.dom, "x" * (service.MAX_CAPTURE_CHARS + 1))
        self.assertOutcome(ctx, "rejected", "capture_too_large")


class IdentityLookupTests(SliceTest):
    def test_same_specimen_name_distinct_identities(self):
        self.assertNotEqual(self.ids["spec1"], self.ids["spec2"])
        found = service.list_candidates(self.store, OWNER, self.dom, "硅片-01")
        self.assertEqual({i["object_id"] for i in found["items"]}, {self.ids["spec1"], self.ids["spec2"]})

    def test_same_name_mention_left_unresolved_not_linked(self):
        _, _, ready = self.ready_proposal()
        unresolved = ready["review"]["unresolved"]
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(set(unresolved[0]["candidate_ids"]), {self.ids["spec1"], self.ids["spec2"]})
        linked = {op["object"].get("existing_id") for op in ready["review"]["groups"][0]["operations"]
                  if op["op"] == "add_relation"}
        self.assertNotIn(self.ids["spec1"], linked)
        self.assertNotIn(self.ids["spec2"], linked)
        self.assertIn(self.ids["film"], linked)

    def test_two_character_cjk_substring(self):
        for term, key in (("硅片", "spec1"), ("薄膜", "film"), ("光谱", "inst"), ("Ga2O3", "film")):
            found = service.list_candidates(self.store, OWNER, self.dom, term)
            self.assertIn(self.ids[key], {i["object_id"] for i in found["items"]}, term)
            self.assertTrue(found["coverage"]["complete_within_scope"])

    def test_like_metacharacters_are_escaped(self):
        for term in ("%", "_", "\\", "硅%"):
            found = service.list_candidates(self.store, OWNER, self.dom, term)
            self.assertEqual(found["items"], [], term)

    def test_candidate_lookup_is_bounded_with_explicit_coverage(self):
        for n in range(5):
            service.create_object_manual(self.store, OWNER, self.dom, "specimen", f"批次样品{n}")
        found = service.list_candidates(self.store, OWNER, self.dom, "样品", limit=3)
        self.assertEqual(len(found["items"]), 3)
        self.assertTrue(found["coverage"]["truncated"])
        self.assertFalse(found["coverage"]["complete_within_scope"])

    def test_scope_filter_and_denied_other_domain(self):
        other = service.add_domain(self.store, "other-owner", FIXTURE["other_domain"])
        service.create_object_manual(self.store, "other-owner", other, "specimen", "硅片-99")
        mine = service.list_candidates(self.store, OWNER, self.dom, "硅片")
        self.assertNotIn("硅片-99", {i["label"] for i in mine["items"]})
        with self.assertRaises(PrimsError) as ctx:
            service.list_candidates(self.store, OWNER, other, "硅片")
        self.assertOutcome(ctx, "denied")

    def test_unknown_values_not_fabricated(self):
        src = self.capture(text="测量了氧化镓薄膜，没有记录时间。")
        req = self.request(src["source_id"])
        payload = self.fixture_payload(req)
        attrs = payload["groups"][0]["operations"][0]["attributes"]
        self.assertEqual(attrs["occurred_literal"], {"unknown": True})
        self.assertEqual(attrs["attempt_count"], {"unknown": True})

    def test_fixture_declines_without_event_and_capture_stays_raw(self):
        src = self.capture("no_event")
        req = self.request(src["source_id"])
        from prims_ds12 import fixture_model
        self.assertIsNone(fixture_model.propose(req["context"]))
        self.assertEqual(self.counts()["proposal"], 0)
        self.assertEqual(self.counts()["source_capture"], 1)


if __name__ == "__main__":
    unittest.main()
