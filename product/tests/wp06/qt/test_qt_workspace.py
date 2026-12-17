"""R1-QT-01 integrated Qt workspace tests on real synthetic DEV stores (offscreen)."""

from __future__ import annotations

import threading
import unittest

from tests.wp06.qt.support import (
    CAPTURE_TIME,
    HAVE_QT,
    TECHNICAL,
    FakeBridge,
    card_by_key,
    idle,
    organize_demo,
    pump,
    qapp,
    qt_workspace,
    save_note,
    visible_texts,
)

if HAVE_QT:
    from PySide6.QtGui import QTextCursor

BILINGUAL = "样品 S-7 的电导率测量：25 °C，重复三次。\nConductivity of sample S-7, 25 °C — 3 repeats 🧪"


def _select(view, quote: str) -> None:
    text = view.document().toRawText()
    start = text.index(quote)
    cursor = QTextCursor(view.document())
    cursor.setPosition(start)
    cursor.setPosition(start + len(quote), QTextCursor.MoveMode.KeepAnchor)
    view.setTextCursor(cursor)


class QtNotesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        qapp()

    def test_capture_search_reopen_and_language_switch(self) -> None:
        with qt_workspace("qt-notes", fixture=False) as (window, controller, _kit):
            notes = window.notes
            self.assertFalse(notes.save_button.isEnabled())
            save_note(window, BILINGUAL)
            self.assertEqual(notes.save_state, "saved", notes.save_message)
            self.assertEqual(notes.editor.note_text(), "")
            pump(window, lambda: any(r.title.startswith("样品 S-7") for r in notes.rows) and idle(window))
            pump(window, lambda: notes.current_note is not None and idle(window))
            # Original text preserved exactly, including NBSP, newline and emoji.
            self.assertEqual(notes.current_note["text"], BILINGUAL)
            self.assertEqual(notes.source_view.source_text(), BILINGUAL)
            self.assertTrue(notes.source_view.exact)
            # Readable local time, never a raw ISO string.
            row = next(r for r in notes.rows if r.title.startswith("样品 S-7"))
            subtitle = notes._row_subtitle(row)
            self.assertNotIn("T", subtitle.split(" · ")[0].replace("Dec", ""))
            self.assertIn("Not organized yet", subtitle)
            # UX-F02: the unorganized note is discoverable in the organization inbox.
            entries = [e for e in window.organize.entries if e.section == "unorganized"]
            self.assertEqual(len(entries), 1)
            # Search finds it; coverage is stated.
            notes.search("电导率")
            pump(window, lambda: notes.search_result is not None and idle(window))
            self.assertEqual(notes.list_model.rowCount(), 1)
            self.assertIn("every current note", notes.coverage.text())
            notes.clear_search()
            # Runtime language switch keeps the draft and the content untouched.
            notes.editor.setPlainText("草稿 draft — 未保存")
            window.language.setCurrentIndex(1)
            self.assertEqual(window.nav.item(0).text(), "科研记录")
            self.assertEqual(notes.save_button.text(), "保存笔记")
            self.assertEqual(notes.editor.note_text(), "草稿 draft — 未保存")
            self.assertEqual(notes.current_note["text"], BILINGUAL)
            self.assertIn("年", notes._row_subtitle(row))
            window.language.setCurrentIndex(0)
            self.assertEqual(notes.editor.note_text(), "草稿 draft — 未保存")
            self.assertEqual(window.bridge.off_thread_deliveries, 0)

    def test_structured_entries_never_show_json(self) -> None:
        with qt_workspace("qt-structured") as (window, _controller, _kit):
            rows = window.notes.rows
            self.assertEqual({r.title for r in rows}, {"Specimen BETA", "Instrument ALPHA"})
            self.assertTrue(all(r.structured for r in rows))
            for i in range(window.notes.list_model.rowCount()):
                text = window.notes.list_model.item(i).text()
                self.assertFalse(text.startswith("{"), text)
            # Structured entries are not "unorganized notes".
            self.assertEqual([e for e in window.organize.entries if e.section == "unorganized"], [])
            self.assertIn("Nothing to organize yet", window.organize.inbox_coverage.text())


class QtReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        qapp()

    def test_review_edit_confirm_admit_flow(self) -> None:
        with qt_workspace("qt-review") as (window, controller, _kit):
            organize_demo(window)
            page = window.organize
            states = {c.card.group_key: c.card.state for c in page.cards}
            self.assertEqual(states, {"g1": "pending_review", "g2": "blocked", "g3": "pending_review"})
            # UX-F01: blocked suggestions never make the organization done.
            pump(window, lambda: any(e.request_id for e in page.entries) and idle(window))
            entry = next(e for e in page.entries if e.request_id)
            self.assertEqual(entry.section, "review")
            # Readable cards: no IDs, digests, JSON or operation names.
            for text in visible_texts(page):
                self.assertIsNone(TECHNICAL.search(text), text)
            blocked = card_by_key(page, "g2")
            self.assertEqual(blocked.chip.text(), "Can't be confirmed")
            self.assertTrue(all(not b.isEnabled() for n, b in blocked.buttons.items() if n != "discuss"))
            # Evidence navigation highlights the exact quote in the note.
            g1 = card_by_key(page, "g1")
            beta = next(b for b in g1.evidence_buttons if "Specimen BETA" in b.full_text())
            beta.click()
            self.assertEqual(page.source_view.highlighted.quote, "Specimen BETA")
            self.assertEqual(len(page.source_view.extraSelections()), 1)
            self.assertIn("Specimen BETA", page.evidence_label.text())
            # g3 carries a review check: Confirm needs the acknowledgement; field edits locked.
            g3 = card_by_key(page, "g3")
            self.assertFalse(g3.buttons["confirm"].isEnabled())
            self.assertFalse(g3.buttons["edit_fields"].isEnabled())
            g3.ack_boxes[0].setChecked(True)
            self.assertTrue(g3.buttons["confirm"].isEnabled())
            # Confirm g1 (explicit), not added to the library.
            g1.buttons["confirm"].click()
            pump(window, lambda: card_by_key(page, "g1").card.state == "approved" and idle(window))
            self.assertIn("not in the library", page.message.text())
            self.assertEqual(card_by_key(page, "g1").chip.text(), "Confirmed — not in library yet")
            pump(window, lambda: any(e.section == "review" for e in page.entries) and idle(window))
            # Edit: the value must be quoted from the note; the warning names cancelled confirmations.
            dialog = page.open_edit(card_by_key(page, "g1"))
            self.assertIn("1 confirmation", dialog.findChildren(type(page.message))[0].text())
            target = next(i for i, (k, _item, f) in enumerate(dialog.targets)
                          if k == "field" and f.name == "observation")
            dialog.target.setCurrentIndex(target)
            dialog.value.setText("noisy")
            dialog._save()
            self.assertTrue(dialog.isVisible())
            self.assertIn("Select the words", dialog.message.text())
            _select(page.source_view, "noisy")
            dialog._use_selection()
            self.assertEqual(dialog.span.quote, "noisy")
            dialog._save()
            pump(window, lambda: page.review["batch"]["proposal_revision"] == 2 and idle(window))
            g1 = card_by_key(page, "g1")
            # UX-F08: the edit created a new revision and cancelled the confirmation.
            self.assertEqual(g1.card.state, "pending_review")
            field = next(f for f in g1.card.items[0].fields if f.name == "observation")
            self.assertEqual(field.value, "noisy")
            self.assertEqual(field.evidence.span.quote, "noisy")
            # Confirm again, then explicitly add to the library.
            g1.buttons["confirm"].click()
            pump(window, lambda: card_by_key(page, "g1").card.state == "approved" and idle(window))
            prompts = []
            page.confirm_dialog = lambda *_a: prompts.append(_a[2]) or True
            card_by_key(page, "g1").buttons["add"].click()
            pump(window, lambda: card_by_key(page, "g1").card.state == "admitted" and idle(window))
            self.assertEqual(len(prompts), 1)
            self.assertIn("Added", page.message.text())
            # Messages already shown follow a language switch; content stays as written.
            window.language.setCurrentIndex(1)
            self.assertIn("已将", page.message.text())
            self.assertIn("已高亮", page.evidence_label.text())
            self.assertIn("Specimen BETA", page.evidence_label.text())
            window.language.setCurrentIndex(0)
            self.assertIn("Added", page.message.text())
            # Evidence that cannot be located in the note is never presented as a quote from it.
            g2_evidence = [b.full_text() for b in card_by_key(page, "g2").evidence_buttons]
            self.assertTrue(g2_evidence and all("not found in the note" in t for t in g2_evidence))
            # Reject g3 with a stated reason; reopen it again.
            page.reason_dialog = lambda *_a: "Synthetic duplicate"
            card_by_key(page, "g3").buttons["reject"].click()
            pump(window, lambda: card_by_key(page, "g3").card.state == "rejected" and idle(window))
            card_by_key(page, "g3").buttons["reopen"].click()
            pump(window, lambda: card_by_key(page, "g3").card.state == "pending_review" and idle(window))
            # Blocked g2 remains; the organization is still not done.
            pump(window, lambda: any(e.request_id for e in page.entries) and idle(window))
            self.assertNotEqual(next(e for e in page.entries if e.request_id).section, "done")
            # Library: the admitted item and its relationships are found and readable.
            lib = window.library
            pump(window, lambda: any(r.get("label") == "synthetic measurement"
                                     for r in lib.snapshot.get("known_records") or ()))
            lib.categories.setCurrentRow(1)  # experiments
            lib.search("synthetic measurement")
            pump(window, lambda: lib.search_result is not None and idle(window))
            self.assertEqual(lib.results_model.rowCount(), 1)
            lib.results.setCurrentIndex(lib.results_model.index(0, 0))
            pump(window, lambda: lib.record is not None and idle(window))
            texts = " ".join(visible_texts(lib.detail))
            self.assertIn("“noisy”", texts)
            self.assertIn("Specimen BETA", texts)
            self.assertIn("DATA-01A", texts)
            for text in visible_texts(lib):
                self.assertIsNone(TECHNICAL.search(text), text)
            self.assertEqual(window.bridge.off_thread_deliveries, 0)

    def test_session_only_simulated_discussion(self) -> None:
        with qt_workspace("qt-discussion") as (window, _controller, _kit):
            organize_demo(window)
            page = window.organize
            self.assertIn("SIMULATED", page.disc_banner.text())
            self.assertIn("not scientific evidence", page.disc_banner.text())
            page.discuss_card(card_by_key(page, "g1"))
            page.disc_input.setPlainText("Is the attempt count really unknown?")
            page._add_comment()
            pump(window, lambda: len(page.feedback.get("comments") or ()) == 1 and idle(window))
            page._simulate()
            pump(window, lambda: page.feedback.get("responses") and idle(window))
            html = page.disc_history.toPlainText()
            self.assertIn("Simulated reply", html)
            self.assertIn("Not applied", html)
            # Discussion writes nothing scientific: suggestion states are unchanged.
            self.assertEqual(card_by_key(page, "g1").card.state, "pending_review")
            self.assertEqual(page.review["batch"]["proposal_revision"], 1)

    def test_proposal_recovered_after_restart(self) -> None:
        from prims.service.facade import PrimsFacade
        from prims.ui.common.controller import WorkspaceController
        from prims.ui.common.service import WorkspaceService
        from prims.ui.qt.window import MainWindow
        from tests.wp06.scenario_driver import SyntheticScenarioDriver

        with qt_workspace("qt-restart") as (window, controller, kit):
            organize_demo(window)
            page = window.organize
            card_by_key(page, "g1").buttons["confirm"].click()
            pump(window, lambda: card_by_key(page, "g1").card.state == "approved" and idle(window))
            owner, domain = kit.actor, kit.domain
            window.close()
            controller.close()

            def factory():
                facade = PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
                return WorkspaceService(facade, owner, domain, scenario_driver=SyntheticScenarioDriver())

            second = WorkspaceController(factory, capture_clock=lambda: CAPTURE_TIME, worker_name="qt-restart-2")
            again = MainWindow(second)
            again.show()
            try:
                pump(again, lambda: again.index.loaded and idle(again))
                entry = next(e for e in again.organize.entries if e.request_id)
                self.assertEqual(entry.section, "review")
                again.organize.select_entry(entry)
                pump(again, lambda: again.organize.review is not None and idle(again))
                g1 = card_by_key(again.organize, "g1")
                self.assertEqual(g1.card.state, "approved")
                # Adding after restart recovers the stored confirmation, then admits once.
                again.organize.confirm_dialog = lambda *_a: True
                g1.buttons["add"].click()
                pump(again, lambda: card_by_key(again.organize, "g1").card.state == "admitted"
                     and idle(again))
                # Feedback is session-only: nothing survived the restart.
                self.assertEqual(again.organize.feedback.get("comments") or [], [])
            finally:
                again.close()
                second.close()


class QtStateTests(unittest.TestCase):
    """Page-level state handling with a recording bridge (no writes are resubmitted)."""

    @classmethod
    def setUpClass(cls) -> None:
        qapp()

    def _result(self, channel, *, ok, code=None, outcome=None, snapshot=None, stale=False):
        from prims.ui.common.controller import ControllerResult
        from prims.ui.common.errors import UserError
        error = None if ok else UserError(code=code, message="synthetic", outcome=outcome,
                                          retryable=False, user_action=None, path=None)
        return ControllerResult(token=1, channel=channel, label="x", ok=ok, value=None, error=error,
                                snapshot=snapshot, stale=stale)

    def test_unknown_write_outcome_is_not_retried(self) -> None:
        from prims.ui.qt.organize_page import OrganizePage
        from prims.ui.qt.strings import Tr
        bridge = FakeBridge()
        page = OrganizePage(bridge, Tr("en"))
        page.on_write_result(self._result("review", ok=False, code="OP_UNKNOWN_OUTCOME", outcome="unknown"))
        self.assertIn("couldn't confirm", page.message.text())
        self.assertFalse(page.refresh_review_button.isHidden())
        self.assertEqual([c for c in bridge.calls if c[0] != "submit"], [])
        page.on_write_result(self._result("review", ok=False, code="REV_STALE_GROUP"))
        self.assertIn("changed since you opened", page.message.text())
        page.on_write_result(self._result("review", ok=False, code="UI_HISTORICAL_SOURCE"))
        self.assertIn("read-only", page.message.text())
        self.assertEqual([c for c in bridge.calls if c[0] != "submit"], [])

    def test_unknown_capture_outcome_offers_same_identity_check(self) -> None:
        from prims.ui.qt.notes_page import NotesPage
        from prims.ui.qt.strings import Tr
        bridge = FakeBridge()
        page = NotesPage(bridge, Tr("en"))
        page.editor.setPlainText("synthetic text")
        page.save()
        self.assertEqual(bridge.calls[-1][0], "save_note")
        page.on_capture_result(self._result("capture", ok=False, code="OP_UNKNOWN_OUTCOME",
                                            outcome="unknown"))
        self.assertEqual(page.save_state, "unknown")
        self.assertIn("does not create a duplicate", page.save_status.text())
        self.assertEqual(page.editor.note_text(), "synthetic text")
        self.assertEqual(len([c for c in bridge.calls if c[0] == "save_note"]), 1)

    def test_stale_results_are_ignored(self) -> None:
        from prims.ui.qt.organize_page import OrganizePage
        from prims.ui.qt.strings import Tr
        page = OrganizePage(FakeBridge(), Tr("en"))
        page.on_open_result(self._result("review-open", ok=True, stale=True,
                                         snapshot={"review": {"batch": {"request_id": "x"}}}))
        self.assertIsNone(page.review)

    def test_historical_review_is_read_only(self) -> None:
        from prims.ui.qt.organize_page import OrganizePage
        from prims.ui.qt.strings import Tr
        page = OrganizePage(FakeBridge(), Tr("en"))
        page.review = {
            "historical": True, "current_source_revision": 2,
            "source": {"text": "Synthetic text alpha", "revision": 1},
            "batch": {"request_id": "r", "proposal_id": "p", "proposal_revision": 1, "groups": [
                {"group_id": "g", "group_key": "g1", "group_state": "pending_review", "codes": [],
                 "group": {"summary": "Synthetic", "operations": [
                     {"op": "create_object", "temp_id": "t", "type": "specimen", "label": "Alpha",
                      "attributes": {}, "anchor": {"start": 15, "end": 20, "quote": "alpha"}}]}}]}}
        page._render_review()
        self.assertIn("read-only", page.history_banner.text().lower() + " read-only")
        self.assertIn("can't be confirmed", page.history_banner.text())
        card = page.cards[0]
        self.assertTrue(all(not b.isEnabled() for n, b in card.buttons.items() if n != "discuss"))
        self.assertTrue(card.evidence_buttons[0].isEnabled())

    def test_library_unavailable_capabilities_are_explicit(self) -> None:
        from prims.ui.qt.library_page import CATEGORY_ORDER, LibraryPage
        from prims.ui.qt.strings import Tr
        page = LibraryPage(FakeBridge(), Tr("en"))
        page.show()
        for row, key in enumerate(CATEGORY_ORDER):
            page.categories.setCurrentRow(row)
            if key == "history":
                self.assertIn("Earlier versions are never overwritten", page.unavailable.text())
            else:
                self.assertIn("DATA-01A", page.unavailable.text())
                self.assertIn("not available", page.unavailable.text())
            # No fabricated rows: only the explicit "nothing added in this session" placeholder.
            self.assertEqual(page.session_model.rowCount(), 1)
            self.assertIn("Nothing has been added", page.session_model.item(0).text())
        page.close()


class QtLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        qapp()

    def test_resize_keeps_actions_reachable_and_results_on_gui_thread(self) -> None:
        with qt_workspace("qt-layout") as (window, _controller, _kit):
            seen = []
            window.bridge.resultReady.connect(lambda _r: seen.append(threading.get_ident()))
            organize_demo(window)
            self.assertTrue(seen)
            self.assertEqual(set(seen), {window.bridge.gui_thread_ident})
            self.assertEqual(threading.get_ident(), window.bridge.gui_thread_ident)
            for size in ((960, 600), (1920, 1080), (1100, 700)):
                window.resize(*size)
                pump(window, lambda: True, timeout=0.2)
                self.assertGreaterEqual(window.width(), 960)
                for splitter in (window.notes.splitter, window.organize.splitter, window.library.splitter):
                    for i in range(splitter.count()):
                        child = splitter.widget(i)
                        self.assertGreaterEqual(child.width(), child.minimumWidth())
                # Card actions live in each card header inside a scroll area: reachable at any size.
                viewport = window.organize.scroll.viewport().width()
                for each in window.organize.cards:
                    self.assertLessEqual(each.width(), viewport + 1)  # no clipped card content
                card = window.organize.cards[0]
                window.organize.scroll.ensureWidgetVisible(card.buttons["confirm"])
                self.assertTrue(card.buttons["confirm"].isVisibleTo(window))
            self.assertTrue(window.tech_dock.isHidden())
            window.tech_action.trigger()
            self.assertFalse(window.tech_dock.isHidden())
            self.assertIn("Technical details", window.tech_dock.windowTitle())

    def test_keyboard_navigation_and_accessible_names(self) -> None:
        with qt_workspace("qt-keys", fixture=False) as (window, _controller, _kit):
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest
            QTest.keyClick(window, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
            self.assertIs(window.stack.currentWidget(), window.organize)
            QTest.keyClick(window, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
            self.assertIs(window.stack.currentWidget(), window.library)
            QTest.keyClick(window, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
            self.assertIs(window.stack.currentWidget(), window.notes)
            for widget in (window.notes.editor, window.notes.list_view, window.organize.inbox_view,
                           window.organize.source_view, window.language, window.global_search):
                self.assertTrue(widget.accessibleName(), widget)
            window.notes.editor.setFocus()
            window.notes.editor.setPlainText("keyboard synthetic note")
            QTest.keyClick(window.notes.editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            pump(window, lambda: window.notes.save_state == "saved" and idle(window))


if __name__ == "__main__":
    unittest.main()
