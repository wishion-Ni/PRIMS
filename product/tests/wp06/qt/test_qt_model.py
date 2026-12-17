"""Pure presentation-model tests for the Qt workspace (no Qt required)."""

from __future__ import annotations

import unittest
from datetime import timedelta, timezone

from prims.ui.qt import library_port, model, textspan
from prims.ui.qt.strings import EN, ZH, Tr

JST = timezone(timedelta(hours=9))


class TimeAndTitleTests(unittest.TestCase):
    def test_local_time_is_readable_in_both_languages(self) -> None:
        value = "2026-12-17T03:48:10.5Z"
        self.assertEqual(model.local_time(value, "en", tz=JST), "17 Dec 2026, 12:48")
        self.assertEqual(model.local_time(value, "zh-Hans", tz=JST), "2026年12月17日 12:48")
        self.assertEqual(model.local_time("not a time", "en"), "")
        self.assertEqual(model.local_time("2026-12-17T03:48:10", "en"), "")  # no zone: not guessed

    def test_titles_and_structured_previews(self) -> None:
        self.assertEqual(model.first_line_title("\n  first   line \nsecond"), "first line")
        self.assertTrue(model.first_line_title("x" * 200).endswith("…"))
        preview = '{"attributes":{},"label":"Specimen BETA","type":"specimen"}'
        self.assertEqual(model.structured_summary(preview), {"label": "Specimen BETA", "type": "specimen"})
        self.assertIsNone(model.structured_summary("{not json"))
        rows = model.note_rows(
            [{"source_id": "s1", "revision": 1, "submission_mode": "manual_structured",
              "channel": "manual_entry", "preview": None, "recorded_utc": "2026-12-11T00:00:00Z"}],
            [{"source_id": "s1", "preview": preview}])
        self.assertEqual(rows[0].title, "Specimen BETA")
        self.assertTrue(rows[0].structured)


class InboxTests(unittest.TestCase):
    def _req(self, **kw):
        base = {"request_id": "r", "source_id": "s", "source_revision": 1, "attempt_state": "response_received",
                "outcome": "committed", "proposal_id": "p", "groups": [], "source_changed": False}
        base.update(kw)
        return base

    def test_blocked_is_never_done(self) -> None:
        req = self._req(groups=[{"group_state": "blocked"}, {"group_state": "admitted"}])
        self.assertEqual(model.classify_request(req), ("attention", "inbox.status.blocked_only"))
        req = self._req(groups=[{"group_state": "admitted"}, {"group_state": "rejected"}])
        self.assertEqual(model.classify_request(req)[0], "done")
        req = self._req(groups=[{"group_state": "blocked"}, {"group_state": "pending_review"}])
        self.assertEqual(model.classify_request(req)[0], "review")
        req = self._req(groups=[{"group_state": "approved"}, {"group_state": "blocked"}])
        self.assertEqual(model.classify_request(req)[0], "ready")

    def test_dispatched_is_not_delivered_and_unknown_is_attention(self) -> None:
        dispatched = self._req(attempt_state="dispatched", outcome=None, proposal_id=None)
        self.assertEqual(model.classify_request(dispatched), ("waiting", "inbox.status.dispatched"))
        self.assertIn("not confirmed", EN["inbox.status.dispatched"])
        unknown = self._req(attempt_state="unknown", outcome=None, proposal_id=None)
        self.assertEqual(model.classify_request(unknown), ("attention", "inbox.status.unknown"))
        self.assertIn("not resent", EN["inbox.status.unknown"])
        held = self._req(outcome="held")
        self.assertEqual(model.classify_request(held)[0], "attention")
        earlier = self._req(source_changed=True, groups=[{"group_state": "pending_review"}])
        self.assertEqual(model.classify_request(earlier)[0], "earlier")

    def test_unorganized_notes_are_listed_and_structured_entries_are_not(self) -> None:
        sources = [
            {"source_id": "a", "revision": 1, "preview": "plain note", "recorded_utc": "2026-12-11T01:00:00Z"},
            {"source_id": "b", "revision": 1, "submission_mode": "manual_structured", "preview": None,
             "recorded_utc": "2026-12-11T02:00:00Z"},
            {"source_id": "c", "revision": 2, "preview": "corrected", "has_request": False,
             "latest_prior_source_revision_with_request": 1, "recorded_utc": "2026-12-11T03:00:00Z"},
        ]
        rows = model.note_rows(sources, [])
        requests = {("c", 1): [self._req(source_id="c", source_revision=1, source_changed=True,
                                         groups=[{"group_state": "pending_review"}])]}
        entries = model.build_inbox(rows, requests)
        self.assertEqual([(e.section, e.source_id) for e in entries],
                         [("unorganized", "a"), ("earlier", "c")])


class CardAndEditTests(unittest.TestCase):
    TEXT = "Synthetic note: Instrument ALPHA measured Specimen BETA once; the signal looked noisy."

    def _review(self, state="pending_review", codes=()):
        return {"source": {"text": self.TEXT}, "catalog": {"object_types": {"measurement_event": {
            "attributes": {"attempt_count": "integer", "observation": "text", "occurred": "time"}}}},
            "batch": {"proposal_id": "p", "groups": [{"group_id": "g", "group_key": "g1", "group_state": state,
                      "codes": [{"code": c, "path": "group"} for c in codes],
                      "group": {"summary": "", "operations": [
                          {"op": "create_object", "temp_id": "t", "type": "measurement_event",
                           "label": "synthetic measurement",
                           "attributes": {"attempt_count": {"unknown": True, "reason": "not stated in source"}},
                           "anchor": {"start": 33, "end": 41, "quote": "measured"}}]}}]}}

    def test_cards_and_actions(self) -> None:
        card = model.build_cards(self._review())[0]
        self.assertEqual([f.name for f in card.items[0].fields], ["attempt_count", "observation", "occurred"])
        self.assertTrue(card.items[0].fields[0].unknown)
        self.assertTrue(card.items[0].anchor.located)
        actions = model.available_actions(card, historical=False, busy=False)
        self.assertTrue(actions["confirm"] and actions["edit_fields"] and not actions["add"])
        coded = model.build_cards(self._review(codes=("GROUP_DUPLICATE_CANDIDATE",)))[0]
        self.assertFalse(model.available_actions(coded, historical=False, busy=False)["edit_fields"])
        for state in ("blocked", "admitted"):
            card = model.build_cards(self._review(state=state))[0]
            self.assertFalse(any(model.available_actions(card, historical=False, busy=False).values()))
        card = model.build_cards(self._review())[0]
        self.assertFalse(any(model.available_actions(card, historical=True, busy=False).values()))
        self.assertFalse(any(model.available_actions(card, historical=False, busy=True).values()))

    def test_field_edit_requires_quote_or_unknown_reason(self) -> None:
        group = self._review()["batch"]["groups"][0]["group"]
        with self.assertRaises(model.EditError) as ctx:
            model.build_field_edit(group, 0, "observation", "text", raw_value="noisy", source_text=self.TEXT)
        self.assertEqual(ctx.exception.key, "edit.err.quote_required")
        fake = textspan.Span(0, 5, "noisy")  # quote does not match the note at that span
        with self.assertRaises(model.EditError):
            model.build_field_edit(group, 0, "observation", "text", raw_value="noisy", span=fake,
                                   source_text=self.TEXT)
        start = self.TEXT.index("noisy")
        span = textspan.Span(start, start + 5, "noisy")
        new = model.build_field_edit(group, 0, "observation", "text", raw_value="noisy", span=span,
                                     source_text=self.TEXT)
        evidence = new["operations"][0]["field_evidence"]["attributes.observation"]
        self.assertEqual(evidence["anchor"], {"start": start, "end": start + 5, "quote": "noisy"})
        self.assertEqual(group["operations"][0].get("field_evidence"), None)  # original untouched
        with self.assertRaises(model.EditError):
            model.build_field_edit(group, 0, "attempt_count", "integer", unknown_reason="  ")
        unknown = model.build_field_edit(group, 0, "attempt_count", "integer", unknown_reason="not counted")
        self.assertEqual(unknown["operations"][0]["attributes"]["attempt_count"],
                         {"unknown": True, "reason": "not counted"})
        with self.assertRaises(model.EditError):
            model.build_field_edit(group, 0, "occurred", "time", raw_value="today", span=span,
                                   source_text=self.TEXT)
        self.assertEqual(model.parse_value("integer", " 3 "), 3)
        for bad in ("3.5", "1e3", "", str(2 ** 60)):
            with self.assertRaises(model.EditError):
                model.parse_value("integer", bad)

    def test_edit_cancels_every_confirmation(self) -> None:
        cards = [model.CardView("a", "g1", "", "approved", (), (), ()),
                 model.CardView("b", "g2", "", "approved", (), (), ()),
                 model.CardView("c", "g3", "", "admitted", (), (), ())]
        self.assertEqual(model.confirmations_cancelled_by_edit(cards), 2)


class TextSpanTests(unittest.TestCase):
    def test_code_points_vs_utf16(self) -> None:
        text = "样品🧪 noisy"
        start = text.index("noisy")
        span = textspan.Span(start, start + 5, "noisy")
        self.assertTrue(textspan.verify(text, span))
        self.assertEqual(textspan.qt_range(text, span), (start + 1, start + 6))  # emoji = 2 UTF-16 units
        self.assertEqual(textspan.span_from_selection(text, start + 1, start + 6), span)
        self.assertIsNone(textspan.qt_range(text, textspan.Span(0, 2, "xx")))


class StringsTests(unittest.TestCase):
    def test_tables_cover_the_same_keys(self) -> None:
        self.assertEqual(set(EN) - set(ZH), set())
        self.assertEqual(set(ZH) - set(EN), set())

    def test_vocabulary_matches_design_terms(self) -> None:
        zh = Tr("zh-Hans")
        self.assertEqual(zh("card.state.approved"), "已确认（尚未入库）")
        self.assertEqual(zh("card.state.admitted"), "已入库")
        self.assertEqual(zh("card.add"), "加入资料库")
        self.assertEqual(zh("tech.title"), "技术详情")
        self.assertEqual(zh.type_label("specimen"), Tr("zh-Hans").type_label("specimen"))
        self.assertNotEqual(Tr("en")("card.state.blocked"), Tr("en")("inbox.status.done"))

    def test_source_correction_is_disabled_pending_b01_sc_01(self) -> None:
        self.assertIn("B01-SC-01", EN["notes.history.correct.state"])
        self.assertIn("Not available", EN["notes.history.correct.state"])


class LibraryPortTests(unittest.TestCase):
    def test_default_reads_are_unavailable(self) -> None:
        reads = library_port.UnavailableLibraryReads()
        for category in library_port.CATEGORIES:
            self.assertFalse(reads.category_listing(category).available)
        self.assertFalse(reads.relationship_listing().available)
        self.assertFalse(reads.related_items().available)
        self.assertEqual(library_port.type_keys_for("samples"), ["specimen"])
        self.assertIsNone(library_port.type_keys_for("records"))
        self.assertEqual(library_port.type_keys_for("experiments", ("measurement_event", "specimen")),
                         ["measurement_event"])


if __name__ == "__main__":
    unittest.main()
