"""Shared test helpers. Tests run offscreen by default; set DS12_UI01_QPA=windows for a real window."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", os.environ.get("DS12_UI01_QPA", "offscreen"))

from PySide6.QtWidgets import QApplication  # noqa: E402


def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def wait_until(cond, timeout: float = 10.0) -> bool:
    a = app()
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        a.processEvents()
        if cond():
            return True
        time.sleep(0.001)
    a.processEvents()
    return bool(cond())


def pump(seconds: float) -> None:
    a = app()
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < seconds:
        a.processEvents()
        time.sleep(0.001)


# Mixed CJK / Latin / scientific-symbol text used across tests (synthetic).
MIXED = ("中文输入测试：衍射峰 2θ=26.6°，波长 λ=1.5406 Å，厚度 5.0 µm ± 0.1；"
         "Fe₃O₄ χ ≈ 1.2×10⁻³ emu → ΔT=0.5 K。English, 日本語もOK。")


def type_text(widget, text: str) -> None:
    """Deliver each character as a synthetic QKeyEvent carrying its text.

    QTest.keyClicks/keyClick are NOT used: with PySide6 6.12.1 on Windows, keyClicks() with a
    non-Latin-1 character terminates the interpreter and keyClick("\u00b5") delivers mojibake
    (see EVIDENCE.md). These are synthetic Qt events, not OS keyboard input.
    """
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    for ch in text:
        for t in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(widget, QKeyEvent(t, 0, Qt.NoModifier, ch))
