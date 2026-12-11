"""S-UI1c / S-UI1b measurement driver (real ``windows`` Qt platform, synthetic data).

  python -X utf8 tools/measure.py launch      --runs 8  --out launch.json
  python -X utf8 tools/measure.py interactive --io-mb 256 --tmp <dir> --out interactive.json
  python -X utf8 tools/measure.py dpi         --shots <dir> --out dpi.json

Interaction is scripted with synthetic Qt events and scrollbar moves inside the process. It is NOT
a human-input measurement. No fixed pass threshold is applied.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


def cmd_launch(a) -> dict:
    runs = []
    for i in range(a.runs):
        t = time.perf_counter()
        p = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(HERE, "launch_child.py")],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        line = p.stdout.readline()
        wall = (time.perf_counter() - t) * 1e3
        p.wait(timeout=60)
        d = json.loads(line)
        d["spawn_to_ready_ms"] = wall
        runs.append(d)
        time.sleep(0.3)
    walls = [r["spawn_to_ready_ms"] for r in runs]
    warm = walls[1:]
    return {"runs": a.runs, "first_run_ms": walls[0], "all_ms": [round(w, 1) for w in walls],
            "median_ms": round(statistics.median(walls), 1), "median_excluding_first_ms": round(statistics.median(warm), 1),
            "worst_ms": round(max(walls), 1), "best_ms": round(min(walls), 1),
            "child_breakdown_median_ms": {k: round(statistics.median(r[k] for r in runs), 1)
                                          for k in ("import_ms", "qapp_ms", "service_gen_ms", "window_build_ms",
                                                    "show_to_first_page_ms", "in_process_total_ms")},
            "working_set_mb_median": round(statistics.median(r["rss"]["working_set"] for r in runs), 1),
            "method": "parent perf_counter: spawn -> child prints READY after first page applied + 20 event pumps; "
                      "interpreter start included; same machine, files likely in OS cache after run 1"}


def cmd_interactive(a) -> dict:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    from ds12_ui01.metrics import cpu_seconds, process_memory_mb, summarize
    from ds12_ui01.service import MockReviewService
    from ds12_ui01.ui import MainWindow

    app = QApplication(sys.argv)
    svc = MockReviewService(latency_ms=a.svc_latency_ms)
    win = MainWindow(svc, io_mb=a.io_mb, io_tmp=a.tmp)
    win.show()
    rng = random.Random(7)

    def pump_until(cond, timeout=20.0):
        t = time.perf_counter()
        while time.perf_counter() - t < timeout:
            app.processEvents()
            if cond():
                return (time.perf_counter() - t) * 1e3
            time.sleep(0.0005)
        raise TimeoutError

    pump_until(lambda: win.model.row_id(0) is not None)
    for _ in range(40):
        app.processEvents(); time.sleep(0.005)
    mem = {"after_launch": process_memory_mb()}
    mod, tbl, hdr, vsb = win.model, win.table, win.table.horizontalHeader(), win.table.verticalScrollBar()
    res: dict[str, list[float]] = {}

    def rec(name, v):
        res.setdefault(name + ("@io" if win.io.running else "@idle"), []).append(v)

    def reset_wait(action):
        n, g = len(mod.reset_latencies_ms), mod._gen
        t = time.perf_counter()
        action()
        if mod._gen == g:       # action did not change the query (already in that state): nothing to measure
            return None
        pump_until(lambda: len(mod.reset_latencies_ms) > n)
        return (time.perf_counter() - t) * 1e3, mod.reset_latencies_ms[-1]

    def round_of_ops():
        # page retrieval (random distant pages, bounded cache => mostly uncached)
        for _ in range(40):
            p = rng.choice([q for q in range(50) if q not in mod._pages])  # uncached page only
            n = len(mod.latencies_ms)
            t = time.perf_counter()
            mod.data(mod.index(p * mod.PAGE_SIZE + 1, 1))
            pump_until(lambda: len(mod.latencies_ms) > n)
            rec("page_fetch_submit_to_applied_ms", mod.latencies_ms[-1])
            rec("page_fetch_wall_ms", (time.perf_counter() - t) * 1e3)
            rec("page_service_side_ms", mod.service_ms[-1])
        # sort every column both directions (query change -> first page applied)
        for col in range(7):
            for order in (Qt.AscendingOrder, Qt.DescendingOrder):
                r = reset_wait(lambda: hdr.setSortIndicator(col, order))
                if r:
                    rec("sort_wall_ms", r[0]); rec("sort_to_first_page_ms", r[1])
        # filters
        for needle in ("衍射", "XRD", "µm", "拉曼", "λmax", "Fe₃O₄", "合金", "SYN-0012", "approved", "zzz-none", ""):
            r = reset_wait(lambda: mod.set_filter(needle))
            if r:
                rec("filter_wall_ms", r[0]); rec("filter_to_first_page_ms", r[1])
        # selection (select -> detail+evidence displayed)
        reset_wait(lambda: hdr.setSortIndicator(0, Qt.AscendingOrder))
        for _ in range(60):
            r = rng.randrange(0, 150)
            expect = f"SYN-{r:06d}"
            t = time.perf_counter()
            tbl.selectRow(r)
            pump_until(lambda: getattr(win, "evidence_shown", None) == expect)
            rec("select_to_detail_ms", (time.perf_counter() - t) * 1e3)
        # keyboard navigation (synthetic key events)
        tbl.setFocus(); tbl.selectRow(0)
        for _ in range(80):
            t = time.perf_counter()
            for ty in (QEvent.KeyPress, QEvent.KeyRelease):
                QApplication.sendEvent(tbl, QKeyEvent(ty, Qt.Key_Down, Qt.NoModifier))
            app.processEvents()
            rec("key_down_step_ms", (time.perf_counter() - t) * 1e3)
        # scrolling through the whole list incl. paint of the visible rows
        top = vsb.maximum()
        for s in range(300):
            t = time.perf_counter()
            vsb.setValue(int(top * s / 299))
            app.processEvents()
            rec("scroll_step_ms", (time.perf_counter() - t) * 1e3)
        for s in range(300):
            t = time.perf_counter()
            vsb.setValue(top - int(top * s / 299))
            app.processEvents()
            rec("scroll_step_ms", (time.perf_counter() - t) * 1e3)

    out: dict = {"platform": app.platformName(), "svc_latency_ms": a.svc_latency_ms}
    # --- phase 1: idle baseline (real event loop pumping, no work)
    win.stall.reset(); c0 = cpu_seconds(); t0 = time.perf_counter()
    while time.perf_counter() - t0 < 3.0:
        app.processEvents(); time.sleep(0.001)
    out["idle_baseline"] = {"stall_ms": win.stall.stats(), "cpu_fraction": round((cpu_seconds() - c0) / (time.perf_counter() - t0), 3)}
    # --- phase 2: scripted ops, no background IO
    win.stall.reset(); c0 = cpu_seconds(); t0 = time.perf_counter()
    round_of_ops()
    out["ops_no_io"] = {"stall_ms": win.stall.stats(), "wall_s": round(time.perf_counter() - t0, 2),
                        "cpu_fraction": round((cpu_seconds() - c0) / (time.perf_counter() - t0), 3)}
    mem["after_ops_no_io"] = process_memory_mb()
    # --- phase 3: background IO alone, UI otherwise idle
    win.stall.reset(); c0 = cpu_seconds(); t0 = time.perf_counter()
    win.start_io()
    while win.io.running:
        app.processEvents(); time.sleep(0.001)
    wall = time.perf_counter() - t0
    out["io_only"] = {"stall_ms": win.stall.stats(), "io_wall_s": round(wall, 2), "io_mb": a.io_mb,
                      "io_label": win.io_label.text().split(" in ")[0],
                      "cpu_fraction": round((cpu_seconds() - c0) / wall, 3), "ui_progress_pumps": True}
    mem["after_io_only"] = process_memory_mb()
    # --- phase 4: scripted ops while background IO runs continuously (jobs restarted back-to-back)
    from PySide6.QtCore import QTimer
    ios = {"started": 0}

    def keep_io():
        if not win.io.running:
            win.start_io(); ios["started"] += 1

    keeper = QTimer(win, interval=50); keeper.timeout.connect(keep_io); keeper.start()
    keep_io()
    win.stall.reset(); c0 = cpu_seconds(); t0 = time.perf_counter()
    round_of_ops()
    ops_wall = time.perf_counter() - t0
    out["ops_with_io"] = {"stall_ms": win.stall.stats(), "wall_s": round(ops_wall, 2), "io_jobs_started": ios["started"],
                          "io_mb_each": a.io_mb, "cpu_fraction": round((cpu_seconds() - c0) / ops_wall, 3),
                          "samples_during_io": {k: len(v) for k, v in res.items() if k.endswith("@io")}}
    keeper.stop()
    while win.io.running:
        app.processEvents(); time.sleep(0.001)
    # --- phase 5: slow service (200 ms per page) must not block the UI thread
    svc.latency_ms = 200.0
    slow = []
    win.stall.reset()
    for col in (1, 2, 3, 4, 5):
        n = len(mod.reset_latencies_ms); t = time.perf_counter()
        hdr.setSortIndicator(col, Qt.DescendingOrder)
        while len(mod.reset_latencies_ms) == n:
            app.processEvents(); time.sleep(0.001)
        slow.append((time.perf_counter() - t) * 1e3)
    out["slow_service_200ms"] = {"time_to_first_page_ms": summarize(slow), "ui_stall_ms_while_waiting": win.stall.stats()}
    svc.latency_ms = 0.0
    mem["end"] = process_memory_mb()
    out["memory_mb"] = mem
    out["latency_ms"] = {k: summarize(v) for k, v in sorted(res.items())}
    out["errors"] = win.bridge.errors
    win.close()
    return out


def cmd_dpi(a) -> dict:
    """Run one child per scale emulation; the unscaled run reflects the actual OS condition."""
    results = []
    for f in (None, "0.5", "0.75"):
        env = dict(os.environ)
        env.pop("QT_SCALE_FACTOR", None)
        if f:
            env["QT_SCALE_FACTOR"] = f
        p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(HERE, "dpi_child.py"), a.shots],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
        if p.returncode:
            raise RuntimeError(p.stderr[-500:])
        d = json.loads(p.stdout.strip().splitlines()[-1])
        d["emulation"] = "none (actual OS condition)" if f is None else f"QT_SCALE_FACTOR={f} (process-level emulation, not OS display scaling)"
        results.append(d)
    return {"runs": results}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("launch", "interactive", "dpi"))
    ap.add_argument("--runs", type=int, default=8)
    ap.add_argument("--io-mb", type=int, default=256)
    ap.add_argument("--svc-latency-ms", type=float, default=0.0)
    ap.add_argument("--tmp", default=None)
    ap.add_argument("--shots", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    body = {"launch": cmd_launch, "interactive": cmd_interactive, "dpi": cmd_dpi}[a.what](a)
    body["host"] = {"python": platform.python_version(), "os": platform.platform(terse=True), "machine": platform.machine()}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=2)
    print(json.dumps(body, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
