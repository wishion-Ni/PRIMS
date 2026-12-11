"""Main window of the synthetic spike. Talks only to a ``ReviewService`` through ``ServiceBridge``."""

from __future__ import annotations

import tempfile
import time

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QTableView, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .io_worker import IoPool
from .metrics import StallMonitor
from .models import PagedRowsModel, ServiceBridge
from .service import ReviewService, StoredNote

# Widest expected cell text per column; widths are derived from font metrics so they follow DPI/font.
COLUMN_WIDTH_SAMPLES = ("SYN-000000", "蛋白 β-lactamase · 温度 T=277.3 K, ΔT=1.35 K", "Measurement", "approved ",
                        "100.000", "2026-12-28", "合成数据-C.txt")

MIXED_SAMPLE = ("中文输入测试：衍射峰 2θ=26.6°，波长 λ=1.5406 Å，厚度 5.0 µm ± 0.1；"
                "Fe₃O₄ 的磁化率 χ ≈ 1.2×10⁻³ emu → ΔT=0.5 K。English, 日本語もOK。")


class NoteEdit(QPlainTextEdit):
    """Multiline note editor. ``note_text`` is the exact-text accessor used for storage.

    ``toPlainText()`` rewrites NBSP to space, so the raw document text is used instead, with the
    paragraph separator U+2029 (Qt's newline) mapped to ``\\n``. Contract: newlines are normalized
    to ``\\n`` (CR and CRLF are not preserved); all other code points are stored as typed.
    """

    def note_text(self) -> str:
        return self.document().toRawText().replace("\u2029", "\n")


class MainWindow(QMainWindow):
    def __init__(self, service: ReviewService, io_mb: int = 64, io_tmp: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("PRIMS DS-12-UI01 — PySide6 feasibility spike (synthetic data only)")
        self._svc = service
        self.bridge = ServiceBridge(self)
        self.model = PagedRowsModel(service, self.bridge, self)
        self.io = IoPool(self, workers=2, tmp_dir=io_tmp or tempfile.gettempdir())
        self.io_mb = io_mb
        self.stall = StallMonitor(5, self)
        self.last_note: StoredNote | None = None
        self._detail_gen = 0

        # --- list pane
        self.filter_edit = QLineEdit(placeholderText="Filter (substring, e.g. 衍射 / XRD / µm) …")
        self.filter_edit.setObjectName("filter_edit")
        self.count_label = QLabel("0 rows")
        self.table = QTableView()
        self.table.setObjectName("main_table")
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 8)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        fm = self.fontMetrics()
        for col, sample in enumerate(COLUMN_WIDTH_SAMPLES):
            self.table.setColumnWidth(col, fm.horizontalAdvance(sample) + 28)
        left = QWidget()
        lv = QVBoxLayout(left)
        top = QHBoxLayout()
        top.addWidget(self.filter_edit, 1)
        top.addWidget(self.count_label)
        lv.addLayout(top)
        lv.addWidget(self.table, 1)

        # --- detail / evidence pane
        self.detail_view = QPlainTextEdit(readOnly=True)
        self.detail_view.setObjectName("detail_view")
        self.evidence_table = QTableWidget(0, 4)
        self.evidence_table.setObjectName("evidence_table")
        self.evidence_table.setHorizontalHeaderLabels(["Ref", "Source", "Locator / quote", "SHA-256"])
        self.evidence_table.horizontalHeader().setStretchLastSection(True)
        self.evidence_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.evidence_table.verticalHeader().setVisible(False)
        right = QSplitter(Qt.Vertical)
        right.addWidget(self._group("Detail", self.detail_view))
        right.addWidget(self._group("Evidence", self.evidence_table))

        top_split = QSplitter(Qt.Horizontal)
        top_split.addWidget(left)
        top_split.addWidget(right)
        top_split.setStretchFactor(0, 3)
        top_split.setStretchFactor(1, 2)

        # --- note editor + IO worker
        self.note_edit = NoteEdit()
        self.note_edit.setObjectName("note_edit")
        self.note_edit.setPlaceholderText("Note: type or paste Chinese / Latin / µ λ Å … here")
        self.save_btn = QPushButton("Save note (mock service)")
        self.sample_btn = QPushButton("Insert mixed sample")
        self.note_status = QLabel("No note saved.")
        self.note_status.setWordWrap(True)
        nbox = QGroupBox("Note editor (S-UI1a)")
        nl = QVBoxLayout(nbox)
        nl.addWidget(self.note_edit, 1)
        row = QHBoxLayout()
        row.addWidget(self.save_btn)
        row.addWidget(self.sample_btn)
        row.addStretch(1)
        nl.addLayout(row)
        nl.addWidget(self.note_status)

        self.io_btn = QPushButton(f"Start background IO job ({io_mb} MiB)")
        self.io_cancel = QPushButton("Cancel")
        self.io_cancel.setEnabled(False)
        self.io_bar = QProgressBar()
        self.io_bar.setRange(0, 100)
        self.io_label = QLabel("IO idle.")
        ibox = QGroupBox("Simulated file/IO worker (S-UI1c)")
        il = QVBoxLayout(ibox)
        r2 = QHBoxLayout()
        r2.addWidget(self.io_btn)
        r2.addWidget(self.io_cancel)
        il.addLayout(r2)
        il.addWidget(self.io_bar)
        il.addWidget(self.io_label)
        il.addStretch(1)

        bottom = QSplitter(Qt.Horizontal)
        bottom.addWidget(nbox)
        bottom.addWidget(ibox)
        bottom.setStretchFactor(0, 3)
        bottom.setStretchFactor(1, 1)

        main = QSplitter(Qt.Vertical)
        main.addWidget(top_split)
        main.addWidget(bottom)
        main.setStretchFactor(0, 3)
        main.setStretchFactor(1, 1)
        self.setCentralWidget(main)
        self.stall_label = QLabel("UI stall: –")
        self.statusBar().addPermanentWidget(self.stall_label)
        self.statusBar().showMessage("Synthetic data only — no real records.")

        # --- wiring
        self._debounce = QTimer(self, singleShot=True, interval=150)
        self._debounce.timeout.connect(lambda: self.model.set_filter(self.filter_edit.text()))
        self.filter_edit.textChanged.connect(lambda _t: self._debounce.start())
        self.model.totalChanged.connect(lambda n: self.count_label.setText(f"{n:,} rows"))
        self.table.selectionModel().currentRowChanged.connect(self._on_current)
        self.save_btn.clicked.connect(self.save_note)
        self.sample_btn.clicked.connect(lambda: self.note_edit.insertPlainText(MIXED_SAMPLE))
        self.io_btn.clicked.connect(self.start_io)
        self.io_cancel.clicked.connect(self.io.cancel)
        self.io.progress.connect(lambda d, t: self.io_bar.setValue(int(100 * d / t)))
        self.io.finished.connect(self._on_io_done)
        self.io.failed.connect(lambda e: self._io_end(f"IO failed: {e}"))
        self._hb = QTimer(self, interval=1000)
        self._hb.timeout.connect(self._show_stall)

        self.model.sort(0, Qt.AscendingOrder)  # also fetches the first page
        self.table.horizontalHeader().setSortIndicator(0, Qt.AscendingOrder)
        self.resize(1280, 800)

    @staticmethod
    def _group(title: str, w: QWidget) -> QGroupBox:
        g = QGroupBox(title)
        QVBoxLayout(g).addWidget(w)
        return g

    # --- lifecycle
    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        if not self.stall._t.isActive():
            self.stall.start()
            self._hb.start()

    def closeEvent(self, e) -> None:  # noqa: N802
        self._hb.stop()
        self.stall.stop()
        self.io.close()
        self.bridge.close()
        super().closeEvent(e)

    def _show_stall(self) -> None:
        s = self.stall.stats()
        if s.get("n"):
            self.stall_label.setText(f"UI stall (ms): median {s['median']:.1f} · p95 {s['p95']:.1f} · max {s['max']:.1f}")

    # --- detail / evidence
    def _on_current(self, cur: QModelIndex, _prev: QModelIndex) -> None:
        rid = self.model.row_id(cur.row()) if cur.isValid() else None
        if rid is None:
            return
        self._detail_gen += 1
        gen = self._detail_gen
        self.bridge.submit(lambda: (self._svc.detail(rid), self._svc.evidence(rid)),
                           lambda res: self._show_detail(gen, *res))

    def _show_detail(self, gen: int, detail, evidence) -> None:
        if gen != self._detail_gen:
            return
        self.detail_view.setPlainText(detail.body + "\n\n" + "\n".join(f"{k}: {v}" for k, v in detail.fields))
        t = self.evidence_table
        t.setRowCount(len(evidence))
        for i, ev in enumerate(evidence):
            for j, val in enumerate((ev.ref, ev.source, f"{ev.locator} — {ev.quote}", ev.sha256[:16] + "…")):
                t.setItem(i, j, QTableWidgetItem(val))
        t.resizeColumnsToContents()
        self.evidence_shown = detail.id

    # --- note
    def save_note(self) -> None:
        text = self.note_edit.note_text()
        self.bridge.submit(lambda: self._svc.save_note(text), self._on_saved,
                           lambda e: self.note_status.setText(f"Save failed ({e})."))

    def _on_saved(self, note: StoredNote) -> None:
        self.last_note = note
        same = note.text == self.note_edit.note_text()
        self.note_status.setText(f"Stored {note.code_points} code points / {note.utf8_len} UTF-8 bytes; "
                                 f"SHA-256 {note.sha256[:16]}…; equals editor text: {same}")

    # --- IO
    def start_io(self) -> None:
        if self.io.running:
            return
        self.io_btn.setEnabled(False)
        self.io_cancel.setEnabled(True)
        self.io_bar.setValue(0)
        self.io_label.setText("IO running…")
        self.io.start(self.io_mb)

    def _on_io_done(self, res) -> None:
        txt = ("cancelled" if res.cancelled else f"done {res.bytes_done >> 20} MiB, verified={res.verified}") \
            + f" in {res.seconds:.2f} s"
        self._io_end(f"IO {txt}")

    def _io_end(self, msg: str) -> None:
        self.io.mark_idle()
        self.io_label.setText(msg)
        self.io_btn.setEnabled(True)
        self.io_cancel.setEnabled(False)
