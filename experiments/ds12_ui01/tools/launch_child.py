"""Child process for launch timing. Prints one JSON line when the first page is applied and painted."""

import json
import os
import sys
import time

t0 = time.perf_counter()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication  # noqa: E402

from ds12_ui01.metrics import process_memory_mb  # noqa: E402
from ds12_ui01.service import MockReviewService  # noqa: E402
from ds12_ui01.ui import MainWindow  # noqa: E402

t_imp = time.perf_counter()
app = QApplication(sys.argv)
t_app = time.perf_counter()
svc = MockReviewService()
t_svc = time.perf_counter()
win = MainWindow(svc)
t_win = time.perf_counter()
win.show()
while win.model.row_id(0) is None:
    app.processEvents()
t_page = time.perf_counter()
for _ in range(20):
    app.processEvents()
    time.sleep(0.005)
t_paint = time.perf_counter()
print(json.dumps({"import_ms": (t_imp - t0) * 1e3, "qapp_ms": (t_app - t_imp) * 1e3,
                  "service_gen_ms": (t_svc - t_app) * 1e3, "window_build_ms": (t_win - t_svc) * 1e3,
                  "show_to_first_page_ms": (t_page - t_win) * 1e3, "in_process_total_ms": (t_page - t0) * 1e3,
                  "rss": process_memory_mb(), "platform": app.platformName()}), flush=True)
win.close()
