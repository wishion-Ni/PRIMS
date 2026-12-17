"""Research Notes: write, find, read and reopen notes."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import model
from .strings import Tr
from .widgets import (
    HEADER_ROLE,
    PAYLOAD_ROLE,
    SUBTITLE_ROLE,
    TONE_ROLE,
    Banner,
    Chip,
    SourceView,
    TwoLineDelegate,
    clear_layout,
    wrap_label,
)

CAPTURE_LIMIT = 20000


class NoteEditor(QPlainTextEdit):
    """Multiline note editor that preserves the exact typed text (incl. NBSP)."""

    def note_text(self) -> str:
        # toPlainText() replaces NBSP with a space; toRawText keeps it (UI01 finding).
        return self.document().toRawText().replace(" ", "\n")


class NotesPage(QWidget):
    openOrganization = Signal(str, str, int)    # request_id, source_id, revision
    statusMessage = Signal(str)
    technical = Signal(object)

    def __init__(self, bridge: Any, tr: Tr, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.tr_ = tr
        self.index = model.WorkspaceIndex()
        self.rows: list[model.NoteRow] = []
        self.search_result: dict | None = None
        self.search_query = ""
        self.current_note: dict | None = None
        self.current_requests: list = []
        self.save_state = "empty"
        self.save_message = ""
        self.last_saved_time = ""
        self.scenarios: list = []
        self._pending_select: tuple | None = None
        self._build()
        self.retranslate()

    # -- layout -----------------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        outer.addWidget(self.title)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        # left: note list
        left = QWidget()
        left.setMinimumWidth(260)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        self.list_title = QLabel()
        self.list_title.setObjectName("paneTitle")
        lv.addWidget(self.list_title)
        row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(self._on_search)
        self.search_button = QPushButton()
        self.search_button.clicked.connect(self._on_search)
        row.addWidget(self.search_edit, 1)
        row.addWidget(self.search_button)
        lv.addLayout(row)
        self.clear_search_button = QPushButton()
        self.clear_search_button.clicked.connect(self.clear_search)
        self.clear_search_button.hide()
        lv.addWidget(self.clear_search_button)
        self.list_model = QStandardItemModel(self)
        self.list_view = QListView()
        self.list_view.setModel(self.list_model)
        self.list_view.setItemDelegate(TwoLineDelegate(self.list_view))
        self.list_view.setUniformItemSizes(False)
        self.list_view.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.list_view.selectionModel().currentChanged.connect(self._on_list_current)
        lv.addWidget(self.list_view, 1)
        self.coverage = wrap_label(muted=True)
        lv.addWidget(self.coverage)
        self.more_button = QPushButton()
        self.more_button.clicked.connect(self._on_more)
        lv.addWidget(self.more_button)
        splitter.addWidget(left)

        # right: editor on top, detail below
        right = QSplitter(Qt.Orientation.Vertical)
        right.setChildrenCollapsible(False)
        editor_box = QGroupBox()
        self.editor_box = editor_box
        ev = QVBoxLayout(editor_box)
        self.editor = NoteEditor()
        self.editor.setMinimumHeight(120)
        self.editor.setTabChangesFocus(True)
        self.editor.textChanged.connect(self._on_text_changed)
        ev.addWidget(self.editor, 1)
        erow = QHBoxLayout()
        self.char_count = QLabel()
        self.save_status = wrap_label()
        self.save_button = QPushButton()
        self.save_button.setProperty("primary", True)
        self.save_button.clicked.connect(self.save)
        erow.addWidget(self.save_status, 1)
        erow.addWidget(self.char_count)
        erow.addWidget(self.save_button)
        ev.addLayout(erow)
        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.editor)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(self.save)
        shortcut2 = QShortcut(QKeySequence("Ctrl+Enter"), self.editor)
        shortcut2.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut2.activated.connect(self.save)
        right.addWidget(editor_box)

        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.detail = QWidget()
        self.detail_layout = QVBoxLayout(self.detail)
        self.detail_layout.setContentsMargins(4, 8, 4, 8)
        detail_scroll.setWidget(self.detail)
        right.addWidget(detail_scroll)
        right.setStretchFactor(0, 1)
        right.setStretchFactor(1, 3)
        right.setSizes([230, 600])
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        self.splitter = splitter
        self.banner = Banner()
        outer.addWidget(self.banner)

    # -- localisation -------------------------------------------------------------
    def _host(self, name: str):
        """A main-window action, or a no-op when the page is hosted elsewhere (tests)."""
        return getattr(self.window(), name, lambda *a, **k: None)

    def retranslate(self) -> None:
        t = self.tr_
        self.title.setText(t("nav.notes"))
        self.list_title.setText(t("notes.list.title"))
        self.search_edit.setPlaceholderText(t("notes.list.filter"))
        self.search_button.setText(t("notes.list.search"))
        self.clear_search_button.setText(t("notes.list.clear"))
        self.more_button.setText(t("notes.list.more"))
        self.editor_box.setTitle(t("notes.new.title"))
        self.editor.setPlaceholderText(t("notes.new.placeholder"))
        self.editor.setAccessibleName(t("notes.new.title"))
        self.save_button.setText(t("notes.save"))
        self.save_button.setToolTip(t("notes.save.tip"))
        self.list_view.setAccessibleName(t("notes.list.title"))
        self._render_save_state()
        self._render_list()
        self._render_detail()
        self._show_error(getattr(self, "_error", None))

    # -- index / list -------------------------------------------------------------
    def set_index(self, index: model.WorkspaceIndex) -> None:
        self.index = index
        self.rows = model.note_rows(index.sources, index.stream)
        self._render_list()
        if self._pending_select:
            source_id, revision = self._pending_select
            self._pending_select = None
            self.open_note(source_id, revision)
        elif self.current_note:
            self._render_detail()

    def set_scenarios(self, scenarios: list) -> None:
        self.scenarios = list(scenarios or [])

    def _row_subtitle(self, row: model.NoteRow) -> str:
        t = self.tr_
        parts = [model.local_time(row.recorded_utc, t.locale)]
        if row.structured:
            parts.append(t("notes.row.structured")
                         + (f" · {t.type_label(row.type_key)}" if row.type_key else ""))
        elif row.has_proposal:
            parts.append(t("notes.row.organized"))
        elif row.has_request:
            parts.append(t("notes.row.requested"))
        else:
            parts.append(t("notes.row.unorganized"))
        if row.corrected:
            parts.append(t("notes.row.corrected"))
        if row.prior_request_revision:
            parts.append(t("notes.row.earlier_has_suggestions"))
        return " · ".join(p for p in parts if p)

    def _render_list(self) -> None:
        t = self.tr_
        current = self._current_key()
        self.list_model.clear()
        if self.search_result is not None:
            items = self.search_result.get("items") or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                title = model.first_line_title(item.get("preview")) or t("notes.row.structured_untitled")
                if model.is_structured(item):
                    summary = model.structured_summary(item.get("preview"))
                    title = summary["label"] if summary else t("notes.row.structured_untitled")
                std = QStandardItem(title)
                std.setData(model.local_time(item.get("recorded_utc"), t.locale), SUBTITLE_ROLE)
                std.setData(("note", item.get("source_id"), item.get("revision")), PAYLOAD_ROLE)
                std.setToolTip(title)
                self.list_model.appendRow(std)
            self.clear_search_button.show()
            self.more_button.hide()
            q = self.search_query
            n = len(items)
            coverage = self.search_result.get("coverage") or {}
            complete = (t("notes.search.complete") if coverage.get("complete_within_scope")
                        and not self.search_result.get("truncated") else t("notes.search.incomplete"))
            head = t("notes.search.results", n=n, q=q) if n else t("notes.search.none", q=q)
            self.coverage.setText(f"{head} {complete}")
        else:
            self.clear_search_button.hide()
            last_day = None
            for row in self.rows:
                day = model.local_day(row.recorded_utc, t.locale)
                if day and day != last_day:
                    header = QStandardItem(day)
                    header.setData(True, HEADER_ROLE)
                    header.setFlags(Qt.ItemFlag.NoItemFlags)
                    self.list_model.appendRow(header)
                    last_day = day
                title = row.title or (t("notes.row.structured_untitled") if row.structured else "…")
                std = QStandardItem(title)
                std.setData(self._row_subtitle(row), SUBTITLE_ROLE)
                std.setData(("note", row.source_id, row.revision), PAYLOAD_ROLE)
                if row.structured:
                    std.setData("historical", TONE_ROLE)
                elif not row.has_request:
                    std.setData("warning", TONE_ROLE)
                std.setToolTip(title)
                std.setAccessibleText(f"{title}. {self._row_subtitle(row)}")
                self.list_model.appendRow(std)
            n = len(self.rows)
            if not self.index.loaded:
                self.coverage.setText(t("notes.list.loading"))
            elif self.index.error is not None:
                self.coverage.setText(t("notes.list.error", message=t.error_text(self.index.error)))
            elif n == 0:
                self.coverage.setText(t("notes.list.empty"))
            elif self.index.sources_has_more:
                self.coverage.setText(t("notes.list.coverage.partial", n=n))
            else:
                self.coverage.setText(t("notes.list.coverage.complete", n=n))
            self.more_button.setVisible(bool(self.index.sources_has_more))
        if current:
            self._select_key(current)

    def _current_key(self) -> tuple | None:
        if self.current_note:
            return (self.current_note.get("source_id"), self.current_note.get("revision"))
        return None

    def _select_key(self, key: tuple) -> None:
        for row in range(self.list_model.rowCount()):
            item = self.list_model.item(row)
            payload = item.data(PAYLOAD_ROLE)
            if payload and payload[1] == key[0]:
                self.list_view.selectionModel().blockSignals(True)
                self.list_view.setCurrentIndex(item.index())
                self.list_view.selectionModel().blockSignals(False)
                return

    def _on_list_current(self, current, _previous) -> None:
        payload = current.data(PAYLOAD_ROLE) if current.isValid() else None
        if payload and payload[0] == "note":
            row = next((r for r in self.rows if r.source_id == payload[1]), None)
            revision = row.revision if row else payload[2]
            self.open_note(payload[1], revision)

    def _on_more(self) -> None:
        self._host("load_index")(more=True)

    # -- search -------------------------------------------------------------------
    def search(self, query: str) -> None:
        self.search_edit.setText(query)
        self._on_search()

    def _on_search(self) -> None:
        query = self.search_edit.text().strip()
        if not query:
            self.clear_search()
            return
        self.search_query = query
        self.bridge.call("search_sources", query)

    def clear_search(self) -> None:
        self.search_result = None
        self.search_query = ""
        self.search_edit.clear()
        self._render_list()

    def on_search_result(self, result: Any) -> None:
        if result.ok and result.snapshot is not None:
            self.search_result = result.snapshot.get("source_search") or {"items": []}
            self._render_list()
            self.technical.emit({"search": self.search_result})
        elif not result.ok:
            self._show_error(result.error)

    def _show_error(self, error: Any) -> None:
        self._error = error
        if error is None:
            self.banner.clear_message()
        else:
            self.banner.show_message(self.tr_.error_text(error), "danger")

    # -- open note ----------------------------------------------------------------
    def select_note(self, source_id: str, revision: int | None = None) -> None:
        """Open a note from elsewhere (e.g. library evidence)."""
        self.open_note(source_id, revision)

    def open_note(self, source_id: str, revision: int | None) -> None:
        def task(service, sid=source_id, rev=revision):
            snap = service.open_source(sid, revision=rev)
            return snap.get("current_source")
        self._show_error(None)
        self._loading_detail = True
        self.bridge.submit("note", task, label="Open note", supersede=True)

    def on_note_result(self, result: Any) -> None:
        self._loading_detail = False
        if result.stale:
            return
        if not result.ok:
            self._show_error(result.error)
            return
        note = result.value if isinstance(result.value, dict) else None
        self.current_note = note
        if note:
            self._select_key((note.get("source_id"), note.get("revision")))
            self._load_requests_for(note)
            self.technical.emit({"note": note})
        self._render_detail()

    def _load_requests_for(self, note: dict) -> None:
        key = (note.get("source_id"), note.get("revision"))
        self.current_requests = list(self.index.requests.get(key, []))

    def _render_detail(self) -> None:
        t = self.tr_
        layout = self.detail_layout
        clear_layout(layout)
        note = self.current_note
        if not note:
            layout.addWidget(wrap_label(t("notes.detail.empty"), muted=True))
            layout.addStretch(1)
            return
        structured = model.is_structured(note)
        text = note.get("text") or ""
        if structured:
            summary = model.structured_summary(text)
            title = summary["label"] if summary else t("notes.row.structured_untitled")
        else:
            title = model.first_line_title(text)
        layout.addWidget(wrap_label(title, bold=True, point_delta=2, selectable=True))
        meta = QHBoxLayout()
        written = model.local_time(note.get("captured_at") or note.get("recorded_utc"), t.locale)
        meta.addWidget(wrap_label(t("notes.detail.written", time=written), muted=True), 1)
        latest = note.get("latest_revision") or note.get("revision")
        if note.get("is_latest"):
            meta.addWidget(Chip(t("notes.detail.version_current", rev=note.get("revision")), "neutral"))
        else:
            meta.addWidget(Chip(t("notes.detail.version", rev=note.get("revision"), latest=latest),
                                "historical"))
        layout.addLayout(meta)
        if note.get("clock_status") == "suspect":
            warn = Banner()
            warn.show_message(t("notes.detail.clock_warning"), "warning")
            layout.addWidget(warn)
        if note.get("correction_reason"):
            layout.addWidget(wrap_label(t("notes.detail.correction", reason=note["correction_reason"]),
                                        selectable=True))
        if structured:
            layout.addWidget(wrap_label(t("notes.detail.structured"), muted=True))
            summary = model.structured_summary(text)
            if summary:
                layout.addWidget(wrap_label(t("notes.detail.structured_fields",
                                              type=t.type_label(summary.get("type")),
                                              label=summary["label"]), selectable=True))
        else:
            view = SourceView()
            view.set_source(text)
            view.setMinimumHeight(90)
            view.setMaximumHeight(260)
            view.setAccessibleName(t("org.note.title"))
            self.source_view = view
            layout.addWidget(view)
        if not structured:
            layout.addWidget(self._organization_box(note))
        layout.addWidget(self._history_box(note))
        layout.addStretch(1)

    def _organization_box(self, note: dict) -> QWidget:
        t = self.tr_
        box = QGroupBox(t("notes.detail.organization"))
        v = QVBoxLayout(box)
        requests = self.current_requests
        if requests:
            for req in requests:
                section, status_key = model.classify_request(req)
                row = QHBoxLayout()
                counts = model.group_counts(req.get("groups"))
                status = t(status_key)
                if counts:
                    status += " · " + ", ".join(t(f"count.{s}", n=n) for s, n in counts)
                row.addWidget(wrap_label(status), 1)
                button = QPushButton(t("notes.detail.org.open"))
                button.clicked.connect(
                    lambda _=False, r=req: self.openOrganization.emit(
                        r.get("request_id"), r.get("source_id"), int(r.get("source_revision") or 0)))
                row.addWidget(button)
                v.addLayout(row)
            return box
        v.addWidget(wrap_label(t("notes.detail.org.none")))
        scenario = model.scenario_for_text(self.scenarios, note.get("text"))
        if not note.get("is_latest"):
            v.addWidget(wrap_label(t("notes.detail.org.historical"), muted=True))
        elif scenario is not None:
            button = QPushButton(t("notes.detail.org.start"))
            button.setProperty("primary", True)
            button.clicked.connect(lambda _=False, n=note, s=scenario: self._host("start_demo_organization")(
                s.get("scenario_id"), n.get("source_id"), n.get("revision")))
            v.addWidget(button)
        else:
            v.addWidget(wrap_label(t("notes.detail.org.only_demo"), muted=True))
            if self.scenarios:
                demo = QPushButton(t("notes.detail.copy_demo"))
                demo.clicked.connect(self._insert_demo)
                v.addWidget(demo)
        return box

    def _history_box(self, note: dict) -> QWidget:
        t = self.tr_
        box = QGroupBox(t("notes.history.title"))
        v = QVBoxLayout(box)
        v.addWidget(wrap_label(t("notes.history.intro"), muted=True))
        for key in ("supplement", "correct", "interpret", "record"):
            row = QHBoxLayout()
            name = wrap_label(t(f"notes.history.{key}"), bold=True)
            name.setMinimumWidth(180)
            row.addWidget(name, 2)
            row.addWidget(wrap_label(t(f"notes.history.{key}.state"), muted=True), 3)
            v.addLayout(row)
        latest = note.get("latest_revision")
        if isinstance(latest, int) and latest > 1:
            v.addWidget(wrap_label(t("notes.history.versions"), bold=True))
            versions = QHBoxLayout()
            for rev in range(1, latest + 1):
                b = QPushButton(t("notes.detail.view_version", rev=rev))
                b.setEnabled(rev != note.get("revision"))
                b.clicked.connect(lambda _=False, r=rev, sid=note.get("source_id"): self.open_note(sid, r))
                versions.addWidget(b)
            versions.addStretch(1)
            v.addLayout(versions)
        return box

    def _insert_demo(self) -> None:
        if not self.scenarios:
            return
        if self.editor.note_text().strip():
            return
        self.editor.setPlainText(self.scenarios[0].get("note_text") or "")
        self.editor.setFocus()

    # -- capture ------------------------------------------------------------------
    def _on_text_changed(self) -> None:
        text = self.editor.note_text()
        if self.save_state in ("saved", "empty", "failed") or not text:
            self.save_state = "draft" if text else "empty"
        self._render_save_state()

    def _render_save_state(self) -> None:
        t = self.tr_
        text = self.editor.note_text()
        self.char_count.setText(t("notes.chars", n=len(text)))
        state = self.save_state
        if state == "saving":
            message = t("notes.state.saving")
        elif state == "saved":
            message = t("notes.state.saved", time=self.last_saved_time)
        elif state == "unknown":
            message = t("notes.state.unknown")
        elif state == "failed":
            message = t("notes.state.failed", message=self.save_message)
        elif state == "draft":
            message = t("notes.state.draft")
        else:
            message = t("notes.state.empty")
        self.save_status.setText(message)
        busy = self.bridge.busy("capture")
        self.save_button.setEnabled(bool(text.strip()) and not busy
                                    and len(text) <= CAPTURE_LIMIT)

    def save(self) -> None:
        text = self.editor.note_text()
        if not text.strip():
            return
        token = self.bridge.call("save_note", text)
        if token is None:
            self.statusMessage.emit(self.tr_("status.busy_channel"))
            return
        self.save_state = "saving"
        self._saving_text = text
        self._render_save_state()

    def on_capture_result(self, result: Any) -> None:
        t = self.tr_
        if result.ok:
            snap = result.snapshot or {}
            receipt = ((snap.get("last_capture") or {}).get("receipt") or {})
            self.last_saved_time = model.local_time(receipt.get("committed_at"), t.locale) or \
                model.local_time((snap.get("current_source") or {}).get("recorded_utc"), t.locale)
            # Clear the editor only if it still holds exactly what was saved.
            if self.editor.note_text() == getattr(self, "_saving_text", None):
                self.editor.blockSignals(True)
                self.editor.clear()
                self.editor.blockSignals(False)
            self.save_state = "saved"
            source = snap.get("current_source") or {}
            if source.get("source_id"):
                self._pending_select = (source.get("source_id"), source.get("revision"))
            self.statusMessage.emit(t("status.saved"))
        else:
            error = result.error
            if t.is_unknown(error) or getattr(error, "retryable", False) \
                    or getattr(error, "code", "") == "CAP_NOT_DURABLE":
                self.save_state = "unknown"
            else:
                self.save_state = "failed"
                self.save_message = t.error_text(error)
        self._render_save_state()
