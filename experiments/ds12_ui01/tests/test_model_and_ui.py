import tempfile
import unittest

from tests.support import MIXED, app, pump, type_text, wait_until
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QInputMethodEvent, QTextCharFormat
from PySide6.QtWidgets import QApplication

from ds12_ui01.io_worker import run_io_job
from ds12_ui01.models import ID_ROLE, PagedRowsModel, ServiceBridge
from ds12_ui01.service import MockReviewService, Query
from ds12_ui01.ui import MainWindow
import threading


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def setUp(self):
        self.svc = MockReviewService()
        self.bridge = ServiceBridge()
        self.model = PagedRowsModel(self.svc, self.bridge)

    def tearDown(self):
        self.bridge.close()

    def test_first_page_total_and_lazy_pages(self):
        self.model.set_query(Query())
        self.assertTrue(wait_until(lambda: self.model.rowCount() == 10_000))
        self.assertTrue(wait_until(lambda: self.model.row_id(0) == "SYN-000000"))
        self.assertIsNone(self.model.row_id(5000))           # never fetched
        self.assertEqual(self.model.data(self.model.index(5000, 1)), "…")  # placeholder triggers a fetch
        self.assertTrue(wait_until(lambda: self.model.row_id(5000) == "SYN-005000"))
        self.assertEqual(self.model.data(self.model.index(5000, 0), ID_ROLE), "SYN-005000")

    def test_cache_is_bounded(self):
        self.model.set_query(Query())
        wait_until(lambda: self.model.rowCount() == 10_000)
        for p in range(0, 50):
            self.model.data(self.model.index(p * PagedRowsModel.PAGE_SIZE, 0))
            wait_until(lambda p=p: self.model.row_id(p * PagedRowsModel.PAGE_SIZE) is not None)
        self.assertLessEqual(len(self.model._pages), PagedRowsModel.MAX_CACHED_PAGES)

    def test_sort_and_filter(self):
        self.model.sort(4, Qt.DescendingOrder)
        wait_until(lambda: self.model.row_id(0) is not None)
        top = [self.model.index(i, 4).data() for i in range(5)]
        self.assertEqual(top, sorted(top, key=float, reverse=True))
        self.model.set_filter("衍射")
        wait_until(lambda: 0 < self.model.rowCount() < 10_000 and self.model.row_id(0) is not None)
        self.assertIn("衍射", self.model.index(0, 1).data())

    def test_stale_result_discarded(self):
        slow = MockReviewService(latency_ms=40)
        b = ServiceBridge()
        m = PagedRowsModel(slow, b)
        m.set_query(Query(text="衍射"))
        m.set_query(Query(text="拉曼"))       # supersedes the first before it returns
        wait_until(lambda: m.row_id(0) is not None)
        pump(0.15)
        self.assertIn("拉曼", m.index(0, 1).data())
        b.close()


class TextTests(unittest.TestCase):
    """S-UI1a automated part: Unicode, paste and *simulated* IME events. NOT a human IME test."""

    @classmethod
    def setUpClass(cls):
        app()

    def setUp(self):
        self.win = MainWindow(MockReviewService(), io_mb=4, io_tmp=tempfile.gettempdir())
        self.win.show()
        self.ed = self.win.note_edit

    def tearDown(self):
        self.win.close()

    def test_programmatic_and_paste_exact(self):
        cases = ["µ μ λ Å Å", "中文 日本語 한국어 ＡＢＣ，。", "x😀y 👨‍👩‍👧", "a\tb  c", "a b c", "é é", MIXED]
        for s in cases:
            self.ed.clear()
            self.ed.setPlainText(s)
            self.assertEqual(self.ed.note_text(), s, repr(s))
            self.ed.clear()
            m = QMimeData()
            m.setText(s)
            self.ed.insertFromMimeData(m)
            self.assertEqual(self.ed.note_text(), s, repr(s))

    def test_documented_newline_normalization(self):
        for src in ("a\r\nb", "a\rb", "a b", "a\nb"):
            self.ed.clear()
            m = QMimeData()
            m.setText(src)
            self.ed.insertFromMimeData(m)
            self.assertEqual(self.ed.note_text(), "a\nb", repr(src))
        self.ed.setPlainText("a\n\n")
        self.assertEqual(self.ed.note_text(), "a\n\n")

    def test_toplaintext_would_lose_nbsp(self):
        self.ed.setPlainText("a b")
        self.assertEqual(self.ed.toPlainText(), "a b")      # why note_text() is not toPlainText()
        self.assertEqual(self.ed.note_text(), "a b")

    def test_key_events_with_unicode_text(self):
        self.ed.clear()
        self.ed.setFocus()
        type_text(self.ed, "中文 µ λ Å abc")
        self.assertEqual(self.ed.note_text(), "中文 µ λ Å abc")

    def test_simulated_ime_composition_and_commit(self):
        """Synthetic QInputMethodEvent sequence (preedit -> commit). Not the Windows IME."""
        self.ed.clear()
        self.ed.setFocus()
        fmt = QTextCharFormat()
        fmt.setFontUnderline(True)
        pre = QInputMethodEvent("zhongwen", [QInputMethodEvent.Attribute(QInputMethodEvent.TextFormat, 0, 8, fmt)])
        QApplication.sendEvent(self.ed, pre)
        self.assertEqual(self.ed.note_text(), "")           # preedit is not stored text
        commit = QInputMethodEvent()
        commit.setCommitString("中文")
        QApplication.sendEvent(self.ed, commit)
        type_text(self.ed, " µm λ")
        pre2 = QInputMethodEvent("ni", [QInputMethodEvent.Attribute(QInputMethodEvent.TextFormat, 0, 2, fmt)])
        QApplication.sendEvent(self.ed, pre2)
        QApplication.sendEvent(self.ed, QInputMethodEvent("", []))  # composition cancelled
        c2 = QInputMethodEvent()
        c2.setCommitString("你好")
        QApplication.sendEvent(self.ed, c2)
        self.assertEqual(self.ed.note_text(), "中文 µm λ你好")

    def test_note_editor_enables_input_method(self):
        """Editing widgets advertise IME support to Qt (precondition for a real IME; not a composition test)."""
        self.ed.setFocus()
        self.assertTrue(self.ed.testAttribute(Qt.WA_InputMethodEnabled))
        self.assertTrue(self.ed.inputMethodQuery(Qt.ImEnabled))
        self.assertTrue(self.win.filter_edit.inputMethodQuery(Qt.ImEnabled))

    def test_save_roundtrip_exact_bytes(self):
        self.ed.setPlainText(MIXED)
        self.win.save_note()
        self.assertTrue(wait_until(lambda: self.win.last_note is not None))
        n = self.win.last_note
        self.assertEqual(n.text.encode("utf-8"), MIXED.encode("utf-8"))
        self.assertIn("equals editor text: True", self.win.note_status.text())

    def test_lone_surrogate_save_is_reported_not_replaced(self):
        self.ed.setPlainText("ok")
        self.win.bridge.submit(lambda: self.win._svc.save_note("bad\ud800"), lambda n: None)
        self.assertTrue(wait_until(lambda: self.win.bridge.errors))
        self.assertEqual(self.win.bridge.errors[-1], "UnicodeEncodeError")


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def setUp(self):
        self.win = MainWindow(MockReviewService(), io_mb=4, io_tmp=tempfile.gettempdir())
        self.win.show()
        wait_until(lambda: self.win.model.row_id(0) is not None)

    def tearDown(self):
        self.win.close()

    def test_selection_shows_detail_and_evidence(self):
        self.win.table.selectRow(3)
        self.assertTrue(wait_until(lambda: getattr(self.win, "evidence_shown", None) == "SYN-000003"))
        self.assertIn("SYN-000003", self.win.detail_view.toPlainText())
        self.assertGreaterEqual(self.win.evidence_table.rowCount(), 1)

    def test_filter_box_filters_after_debounce(self):
        self.win.filter_edit.setText("衍射")
        self.assertTrue(wait_until(lambda: 0 < self.win.model.rowCount() < 10_000))
        self.assertIn("rows", self.win.count_label.text())

    def test_header_click_sorts(self):
        self.win.table.horizontalHeader().setSortIndicator(4, Qt.DescendingOrder)
        self.assertTrue(wait_until(lambda: self.win.model.query.sort_col == 4 and self.win.model.row_id(0) is not None))
        v = [float(self.win.model.index(i, 4).data()) for i in range(10)]
        self.assertEqual(v, sorted(v, reverse=True))

    def test_background_io_job_runs_without_blocking_and_verifies(self):
        self.win.start_io()
        self.assertFalse(self.win.io_btn.isEnabled())
        self.assertTrue(wait_until(lambda: self.win.io_btn.isEnabled(), 30))
        self.assertIn("verified=True", self.win.io_label.text())


class IoTests(unittest.TestCase):
    def test_hash_and_verify(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            r = run_io_job(2, d, threading.Event())
            self.assertTrue(r.ok and r.verified and r.bytes_done == 2 << 20)
            h = hashlib.sha256()
            for n in range(2):
                h.update(hashlib.shake_128(b"ds12-ui01-synthetic" + n.to_bytes(8, "big")).digest(1 << 20))
            self.assertEqual(r.sha256, h.hexdigest())
            import os
            self.assertEqual(os.listdir(d), [])

    def test_cancel_cleans_up(self):
        import os
        ev = threading.Event()
        ev.set()
        with tempfile.TemporaryDirectory() as d:
            r = run_io_job(8, d, ev)
            self.assertTrue(r.cancelled and not r.ok)
            self.assertEqual(os.listdir(d), [])


if __name__ == "__main__":
    unittest.main()
