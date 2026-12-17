"""Entry point for the bounded synthetic Qt research workspace."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .window import MainWindow


def ensure_application() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
        # Status colours are designed and contrast-checked for a light theme.
        try:
            app.styleHints().setColorScheme(Qt.ColorScheme.Light)
        except AttributeError:  # Qt < 6.8
            pass
        app.setStyle("Fusion")
        font = QFont()
        font.setFamilies(["Segoe UI", "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC"])
        font.setPointSize(10)
        app.setFont(font)
    return app


def run(controller: Any, *, locale: str = "en", auto_close_ms: int | None = None,
        screenshot_path: str | Path | None = None, size: tuple[int, int] = (1440, 900)) -> int:
    app = ensure_application()
    window = MainWindow(controller, locale=locale)
    window.resize(*size)
    window.show()
    if auto_close_ms:
        def finish() -> None:
            if screenshot_path:
                window.grab().save(str(screenshot_path))
            window.close()
        QTimer.singleShot(int(auto_close_ms), finish)
    code = app.exec()
    window.bridge.close(timeout=10.0)
    return int(code)
