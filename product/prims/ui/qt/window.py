"""Main window: persistent navigation, language switch, technical details dock."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import library_port, model
from .bridge import WorkspaceBridge
from .library_page import LibraryPage
from .notes_page import NotesPage
from .organize_page import OrganizePage
from .strings import LOCALE_LABELS, SUPPORTED_LOCALES, Tr
from .widgets import STYLE, Chip

PAGES = ("notes", "organize", "library")


def build_index(service: Any, more: bool = False) -> model.WorkspaceIndex:
    """Read the durable discovery window and the requests of every listed note.

    Runs on the service worker thread. Only accepted public reads are used;
    a request page that could not be read is reported as incomplete.
    """
    snap = service.load_more_workspace_sources() if more else service.refresh_workspace_sources()
    discovery = snap.get("discovery") or {}
    index = model.WorkspaceIndex(
        sources=list(discovery.get("sources") or []),
        sources_has_more=bool(discovery.get("sources_has_more")),
        sources_complete=bool(discovery.get("sources_complete")),
        error=discovery.get("sources_error"), loaded=True)
    try:
        stream = service.refresh_sources()
        index.stream = list(stream.get("sources") or [])
    except Exception:  # noqa: BLE001 - structured labels fall back to a generic title
        index.stream = []
    for source in index.sources:
        if not isinstance(source, dict):
            continue
        sid = source.get("source_id")
        revisions = []
        if source.get("has_request"):
            revisions.append(source.get("revision"))
        prior = source.get("latest_prior_source_revision_with_request")
        if isinstance(prior, int):
            revisions.append(prior)
        for rev in revisions:
            if not isinstance(rev, int):
                continue
            try:
                found = (service.open_workspace_source(sid, rev).get("discovery") or {})
            except Exception:  # noqa: BLE001 - shown as incomplete, never as empty
                index.request_pages_incomplete.add((sid, rev))
                continue
            index.requests[(sid, rev)] = list(found.get("requests") or [])
            if found.get("requests_has_more") or found.get("requests_error"):
                index.request_pages_incomplete.add((sid, rev))
    return index


class MainWindow(QMainWindow):
    def __init__(self, controller: Any, *, locale: str = "en",
                 library_reads: library_port.LibraryBrowse | None = None) -> None:
        super().__init__()
        self.tr_ = Tr(locale)
        self.bridge = WorkspaceBridge(controller, parent=self)
        self.index = model.WorkspaceIndex()
        self._closing = False
        self._last_technical: Any = None
        self.setStyleSheet(STYLE)
        self.setMinimumSize(960, 600)
        self._build(library_reads)
        self.bridge.resultReady.connect(self._on_result)
        self.bridge.snapshotChanged.connect(self._on_snapshot)
        self.bridge.busyChanged.connect(self._on_busy)
        self.bridge.refused.connect(lambda _c: self.statusBar().showMessage(self.tr_("status.busy_channel"), 5000))
        self.retranslate()
        self.load_index()

    # -- layout -----------------------------------------------------------------------
    def _build(self, library_reads: Any) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top = QFrame()
        top.setObjectName("topBar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(12, 6, 12, 6)
        self.app_title = QLabel()
        self.app_title.setObjectName("paneTitle")
        tl.addWidget(self.app_title)
        tl.addSpacing(16)
        self.global_search = QLineEdit()
        self.global_search.setClearButtonEnabled(True)
        self.global_search.setMaximumWidth(420)
        self.global_search.returnPressed.connect(self._global_search)
        tl.addWidget(self.global_search, 1)
        tl.addStretch(1)
        self.badge_synthetic = Chip("", "warning")
        self.badge_local = Chip("", "neutral")
        self.badge_demo = Chip("", "historical")
        for badge in (self.badge_synthetic, self.badge_local, self.badge_demo):
            tl.addWidget(badge)
        tl.addSpacing(12)
        self.language_label = QLabel()
        tl.addWidget(self.language_label)
        self.language = QComboBox()
        for loc in SUPPORTED_LOCALES:
            self.language.addItem(LOCALE_LABELS.get(loc, loc), loc)
        self.language.setCurrentIndex(SUPPORTED_LOCALES.index(self.tr_.locale))
        self.language.currentIndexChanged.connect(self._on_language)
        self.language_label.setBuddy(self.language)
        tl.addWidget(self.language)
        root.addWidget(top)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("navRail")
        rail.setFixedWidth(180)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(0, 8, 0, 8)
        self.nav = QListWidget()
        self.nav.setObjectName("navList")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setWordWrap(True)
        self.nav.setTextElideMode(Qt.TextElideMode.ElideNone)
        for key in PAGES:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.nav.addItem(item)
        self.nav.currentRowChanged.connect(self._on_nav)
        rl.addWidget(self.nav, 1)
        body.addWidget(rail)

        self.stack = QStackedWidget()
        self.notes = NotesPage(self.bridge, self.tr_)
        self.organize = OrganizePage(self.bridge, self.tr_)
        self.library = LibraryPage(self.bridge, self.tr_, reads=library_reads)
        for page in (self.notes, self.organize, self.library):
            self.stack.addWidget(page)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        self.setCentralWidget(central)

        self.notes.openOrganization.connect(self._open_organization)
        self.notes.statusMessage.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.organize.statusMessage.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.library.openNote.connect(self._open_note)
        for page in (self.notes, self.organize, self.library):
            page.technical.connect(self._set_technical)

        self.status_attention = QLabel()
        self.statusBar().addPermanentWidget(self.status_attention)

        self.tech_dock = QDockWidget(self)
        self.tech_dock.setObjectName("technicalDetails")
        self.tech_text = QPlainTextEdit()
        self.tech_text.setReadOnly(True)
        self.tech_dock.setWidget(self.tech_text)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.tech_dock)
        self.tech_dock.hide()
        self.tech_dock.visibilityChanged.connect(lambda v: v and self._render_technical())

        self.view_menu = self.menuBar().addMenu("")
        self.tech_action = self.tech_dock.toggleViewAction()
        self.tech_action.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.view_menu.addAction(self.tech_action)
        self.refresh_action = QAction(self)
        self.refresh_action.setShortcut(QKeySequence("F5"))
        self.refresh_action.triggered.connect(self.load_index)
        self.view_menu.addAction(self.refresh_action)

        for i, key in enumerate(("Ctrl+1", "Ctrl+2", "Ctrl+3")):
            QShortcut(QKeySequence(key), self, activated=lambda i=i: self.nav.setCurrentRow(i))
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._focus_search)
        self.nav.setCurrentRow(0)

    def retranslate(self) -> None:
        t = self.tr_
        self.setWindowTitle(t("app.title"))
        self.app_title.setText(t("app.title"))
        self.global_search.setPlaceholderText(t("app.search.placeholder"))
        self.global_search.setAccessibleName(t("app.search.placeholder"))
        self.badge_synthetic.setText(t("app.badge.synthetic"))
        self.badge_local.setText(t("app.badge.local"))
        self.badge_demo.setText(t("app.badge.demo_ai"))
        for badge in (self.badge_synthetic, self.badge_local, self.badge_demo):
            badge.setToolTip(t("app.badge.tooltip"))
        self.language_label.setText(t("app.language"))
        self.language.setAccessibleName(t("app.language"))
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            key = item.data(Qt.ItemDataRole.UserRole)
            item.setText(t(f"nav.{key}"))
            item.setToolTip(t(f"nav.{key}.tip"))
        self.nav.setAccessibleName(t("app.title"))
        self.view_menu.setTitle(t("menu.view"))
        self.tech_action.setText(t("menu.view.technical"))
        self.refresh_action.setText(t("menu.view.refresh"))
        self.tech_dock.setWindowTitle(t("tech.title"))
        self._render_technical()
        self._render_attention()
        for page in (self.notes, self.organize, self.library):
            page.retranslate()
        self.statusBar().showMessage(t("status.ready"))

    # -- navigation ---------------------------------------------------------------------
    def _on_nav(self, row: int) -> None:
        if 0 <= row < self.stack.count():
            self.stack.setCurrentIndex(row)

    def show_page(self, key: str) -> None:
        self.nav.setCurrentRow(PAGES.index(key))

    def _focus_search(self) -> None:
        self.global_search.setFocus()
        self.global_search.selectAll()

    def _global_search(self) -> None:
        query = self.global_search.text().strip()
        if query:
            self.show_page("notes")
            self.notes.search(query)

    def _open_organization(self, request_id: str, _source_id: str, _revision: int) -> None:
        self.show_page("organize")
        self.organize.focus_request(request_id)

    def _open_note(self, source_id: str, revision: int) -> None:
        self.show_page("notes")
        self.notes.select_note(source_id, revision or None)

    def _on_language(self, index: int) -> None:
        locale = self.language.itemData(index)
        if locale and locale != self.tr_.locale:
            # Only interface text changes; drafts, selections and content are untouched.
            self.tr_.set_locale(locale)
            self.retranslate()

    # -- workspace index ------------------------------------------------------------------
    def load_index(self, more: bool = False) -> None:
        self.bridge.submit("inbox", lambda s, m=more: build_index(s, more=m),
                           label="Load workspace", supersede=True)

    def start_demo_organization(self, scenario_id: str, source_id: str, revision: int) -> None:
        self.show_page("organize")
        self.organize.selected_entry = None
        self.organize._pending_open = None
        self.organize._render_review(loading=True)
        self.bridge.call("request_or_resume_synthetic_proposal", scenario_id,
                         source_id=source_id, source_revision=revision)

    # -- results ---------------------------------------------------------------------------
    def _on_snapshot(self, snapshot: dict) -> None:
        scenarios = snapshot.get("scenarios") or []
        self.notes.set_scenarios(scenarios)
        self.organize.set_scenarios(scenarios)
        self.organize.on_snapshot(snapshot)
        self.library.on_snapshot(snapshot)

    def _on_result(self, result: Any) -> None:
        channel = result.channel
        if channel == "inbox":
            if result.stale:
                return
            if result.ok and isinstance(result.value, model.WorkspaceIndex):
                self.index = result.value
            else:
                self.index = model.WorkspaceIndex(loaded=True, error=result.error)
            self.notes.set_index(self.index)
            self.organize.set_index(self.index)
            self.organize.after_index()
            self._render_attention()
        elif channel == "capture":
            self.notes.on_capture_result(result)
            if result.ok:
                self.load_index()
        elif channel == "source-search":
            self.notes.on_search_result(result)
        elif channel == "note":
            self.notes.on_note_result(result)
        elif channel == "org-note":
            self.organize.on_org_note_result(result)
        elif channel == "review-open":
            self.organize.on_open_result(result)
        elif channel == "review":
            self.organize.on_write_result(result)
        elif channel == "fixture":
            self.organize.on_fixture_result(result)
        elif channel == "feedback":
            self.organize.on_feedback_result(result)
        elif channel == "candidate-search":
            self.library.on_search_result(result)
        elif channel == "record":
            self.library.on_record_result(result)
        elif channel == "relation":
            self.library.on_relation_result(result)

    def _on_busy(self, busy: bool) -> None:
        if busy:
            self.statusBar().showMessage(self.tr_("status.working"))
        elif self.statusBar().currentMessage() == self.tr_("status.working"):
            self.statusBar().showMessage(self.tr_("status.ready"), 3000)
        self.notes._render_save_state()

    def _render_attention(self) -> None:
        n = self.organize.attention_count()
        self.status_attention.setText(self.tr_("status.attention", n=n) if n else "")

    # -- technical details (hidden by default) -------------------------------------------
    def _set_technical(self, payload: Any) -> None:
        self._last_technical = payload
        if self.tech_dock.isVisible():
            self._render_technical()

    def _render_technical(self) -> None:
        if self._last_technical is None:
            self.tech_text.setPlainText(self.tr_("tech.note") + "\n\n" + self.tr_("tech.empty"))
            return
        try:
            body = json.dumps(self._last_technical, ensure_ascii=False, indent=2, sort_keys=True,
                              default=str)
        except (TypeError, ValueError):
            body = repr(self._last_technical)
        self.tech_text.setPlainText(self.tr_("tech.note") + "\n\n" + body)

    # -- shutdown --------------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._closing:
            self._closing = True
            if self.bridge.busy():
                self.statusBar().showMessage(self.tr_("status.closing"))
            self.bridge.close(timeout=10.0)
        event.accept()
