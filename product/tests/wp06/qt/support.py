"""Shared helpers for the R1-QT-01 Qt workspace tests (synthetic stores only)."""

from __future__ import annotations

import os
import re
import time
import unittest
from contextlib import contextmanager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel
    HAVE_QT = True
except ImportError:  # pragma: no cover - other runtimes
    HAVE_QT = False


# Aligned with the synthetic store's fake clock (as in the WP06 Tk tests).
CAPTURE_TIME = "2026-12-11T09:30:00+09:00"


def require_qt() -> None:
    if not HAVE_QT:
        raise unittest.SkipTest("PySide6 is not available in this runtime")


def qapp():
    require_qt()
    from prims.ui.qt.app import ensure_application
    return ensure_application()


def pump(window, predicate, timeout: float = 15.0) -> None:
    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window.bridge.poll_now()
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("Qt workspace did not reach the expected state in time")


def idle(window) -> bool:
    return not window.bridge.busy()


@contextmanager
def qt_workspace(label: str, *, fixture: bool = True, locale: str = "en"):
    """A visible-in-offscreen main window over a fresh synthetic DEV store."""
    qapp()
    from prims.service.facade import PrimsFacade
    from prims.ui.common.controller import WorkspaceController
    from prims.ui.common.service import WorkspaceService
    from prims.ui.qt.window import MainWindow
    from tests.support.storekit import synthetic_store
    from tests.wp06.scenario_driver import SyntheticScenarioDriver

    with synthetic_store(label, catalog=True) as kit:
        owner, domain = kit.actor, kit.domain
        if fixture:
            for op, type_key, name in (("qt-specimen", "specimen", "Specimen BETA"),
                                       ("qt-instrument", "instrument", "Instrument ALPHA")):
                kit.facade.create_record({
                    "operation_id": op, "actor": owner, "domain_id": domain,
                    "catalog_version": "prims.catalog/1", "type": type_key,
                    "label": name, "attributes": {}})
        store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock
        kit.facade.close()
        kit.facade = None
        driver = SyntheticScenarioDriver() if fixture else None

        def factory():
            facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
            return WorkspaceService(facade, owner, domain, scenario_driver=driver,
                                    workspace_label="Qt synthetic test")

        controller = WorkspaceController(factory, capture_clock=lambda: CAPTURE_TIME,
                                         worker_name=f"qt-test-{label}")
        window = MainWindow(controller, locale=locale)
        window.resize(1400, 880)
        window.show()
        try:
            pump(window, lambda: window.index.loaded and idle(window))
            yield window, controller, kit
        finally:
            window.close()
            controller.close()


def save_note(window, text: str) -> None:
    notes = window.notes
    window.show_page("notes")
    notes.editor.setPlainText(text)
    notes.save()
    pump(window, lambda: notes.save_state in ("saved", "failed", "unknown") and idle(window))


def organize_demo(window) -> None:
    """Save the demonstration note, then ask the demonstration organizer for suggestions."""
    scenario = window.notes.scenarios[0]
    save_note(window, scenario["note_text"])
    assert window.notes.save_state == "saved", window.notes.save_message
    pump(window, lambda: window.notes.current_note is not None
         and window.notes.current_note.get("text") == scenario["note_text"] and idle(window))
    note = window.notes.current_note
    window.start_demo_organization(scenario["scenario_id"], note["source_id"], note["revision"])
    pump(window, lambda: window.organize.review is not None and len(window.organize.cards) >= 3
         and idle(window))


def card_by_state(page, state: str):
    return next(c for c in page.cards if c.card.state == state)


def card_by_key(page, key: str):
    return next(c for c in page.cards if c.card.group_key == key)


TECHNICAL = re.compile(r"\b(grp|prop|req|src|rec|rel|appr|rcpt|tmp)_[0-9a-zA-Z]{4,}|sha256:|\{\"|"
                       r"\bcreate_object\b|\badd_relation\b|\bgroup_key\b")


def visible_texts(widget) -> list[str]:
    texts = []
    for child in widget.findChildren(QLabel):
        if child.isVisibleTo(widget) and child.text():
            texts.append(child.text())
    for child in widget.findChildren(QAbstractButton):
        if child.isVisibleTo(widget) and child.text():
            texts.append(child.text())
    return texts


class FakeBridge:
    """Records calls; used to check pages never resubmit writes by themselves."""

    def __init__(self) -> None:
        self.calls: list = []
        self.snapshot = None

    def call(self, method, *args, **kwargs):
        self.calls.append((method, args, kwargs))
        return len(self.calls)

    def submit(self, channel, fn, **kwargs):
        self.calls.append(("submit", channel, kwargs.get("label")))
        return len(self.calls)

    def busy(self, channel=None):
        return False
