"""Child for S-UI1b: build the window, check clipping, record scale conditions, save a widget grab."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time  # noqa: E402

from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QWidget  # noqa: E402

from ds12_ui01.service import MockReviewService  # noqa: E402
from ds12_ui01.ui import MIXED_SAMPLE, MainWindow  # noqa: E402

app = QApplication(sys.argv)
win = MainWindow(MockReviewService())
win.note_edit.setPlainText(MIXED_SAMPLE)
win.show()
t = time.perf_counter()
while win.model.row_id(0) is None and time.perf_counter() - t < 10:
    app.processEvents()
win.table.selectRow(2)
t = time.perf_counter()
while getattr(win, "evidence_shown", None) != "SYN-000002" and time.perf_counter() - t < 10:
    app.processEvents()
win.save_note()
for _ in range(60):
    app.processEvents(); time.sleep(0.005)

screen = win.screen()
clipped = []
for w in win.findChildren(QWidget):
    if not w.isVisible():
        continue
    if isinstance(w, (QPushButton, QLabel, QLineEdit)):
        sh = w.sizeHint()
        if isinstance(w, QLabel) and w.wordWrap():
            continue
        if sh.width() > w.width() + 1 or sh.height() > w.height() + 1:
            clipped.append((type(w).__name__, w.objectName() or w.text()[:30] if hasattr(w, "text") else "", sh.width(), w.width(), sh.height(), w.height()))
hdr = win.table.horizontalHeader()
fm = win.table.fontMetrics()
header_clipped = [win.model.headerData(i, 1) for i in range(hdr.count())
                  if fm.horizontalAdvance(str(win.model.headerData(i, 1))) + 12 > hdr.sectionSize(i)]
from ds12_ui01.ui import COLUMN_WIDTH_SAMPLES  # noqa: E402
clipped_columns = [win.model.headerData(i, 1) for i, smp in enumerate(COLUMN_WIDTH_SAMPLES)
                   if i != 1 and fm.horizontalAdvance(smp) + 8 > hdr.sectionSize(i)]
elided_visible_cells = []
vp = win.table.viewport()
for r in range(win.table.rowAt(0), win.table.rowAt(vp.height() - 1) + 1):
    for c in range(7):
        txt = win.model.index(r, c).data()
        if c != 1 and txt and fm.horizontalAdvance(txt) + 8 > hdr.sectionSize(c):
            elided_visible_cells.append((r, c, txt))
scale_tag = os.environ.get("QT_SCALE_FACTOR", "1")
shot = os.path.join(sys.argv[1], f"window_scale_{scale_tag}.png") if len(sys.argv) > 1 else None
if shot:
    win.grab().save(shot)
font = win.font()
print(json.dumps({
    "qt_platform": app.platformName(), "screens": len(app.screens()),
    "screen_logical_size": [screen.size().width(), screen.size().height()],
    "device_pixel_ratio": screen.devicePixelRatio(), "effective_ratio_for_window": win.devicePixelRatio(),
    "logical_dpi": screen.logicalDotsPerInch(), "font_point_size": font.pointSizeF(), "font_family": font.family(),
    "window_size_logical": [win.width(), win.height()],
    "clipped_controls": clipped, "clipped_headers": header_clipped, "clipped_columns": clipped_columns, "elided_visible_cells_excl_title": len(elided_visible_cells), "title_column_elided_cells": sum(1 for r in range(win.table.rowAt(0), win.table.rowAt(vp.height()-1)+1) if fm.horizontalAdvance(win.model.index(r,1).data() or "")+8 > hdr.sectionSize(1)),
    "note_text_roundtrip_ok": (win.last_note is not None and win.last_note.text == MIXED_SAMPLE),
    "screenshot": os.path.basename(shot) if shot else None}, ensure_ascii=False))
win.close()
