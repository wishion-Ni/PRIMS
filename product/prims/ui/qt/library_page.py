"""Research Library: find items by name, inspect evidence and every version.

Only the existing public reads are used (candidate search, record, relation
and revision reads). Listing every item of a category, every relationship, or
the items related to a record needs the DATA-01A read extension; until that
contract is adopted through the facade, ``library_port`` reports those
capabilities as unavailable and nothing is invented here.
"""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import library_port, model
from .strings import Tr
from .widgets import PAYLOAD_ROLE, SUBTITLE_ROLE, Banner, Chip, TwoLineDelegate, clear_layout, wrap_label

CATEGORY_ORDER = ("samples", "experiments", "instruments", "records", "relationships", "history")


class LibraryPage(QWidget):
    openNote = Signal(str, int)
    technical = Signal(object)

    def __init__(self, bridge: Any, tr: Tr, reads: library_port.LibraryBrowse | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.tr_ = tr
        self.reads = reads or library_port.UnavailableLibraryReads()
        self.category = "samples"
        self.search_result: dict | None = None
        self.search_query = ""
        self.record: dict | None = None
        self.revisions: list = []
        self.relation: dict | None = None
        self.snapshot: dict = {}
        self._build()
        self.retranslate()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        outer.addWidget(self.title)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        self.categories = QListWidget()
        self.categories.setMinimumWidth(150)
        for key in CATEGORY_ORDER:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.categories.addItem(item)
        self.categories.currentRowChanged.connect(self._on_category)
        splitter.addWidget(self.categories)

        middle = QWidget()
        middle.setMinimumWidth(220)
        mv = QVBoxLayout(middle)
        mv.setContentsMargins(6, 0, 6, 0)
        self.category_title = QLabel()
        self.category_title.setObjectName("paneTitle")
        mv.addWidget(self.category_title)
        self.unavailable = Banner()
        mv.addWidget(self.unavailable)
        row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(self._on_search)
        self.search_button = QPushButton()
        self.search_button.clicked.connect(self._on_search)
        row.addWidget(self.search_edit, 1)
        row.addWidget(self.search_button)
        mv.addLayout(row)
        self.results_note = wrap_label(muted=True)
        mv.addWidget(self.results_note)
        self.results_model = QStandardItemModel(self)
        self.results = QListView()
        self.results.setModel(self.results_model)
        self.results.setItemDelegate(TwoLineDelegate(self.results))
        self.results.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.results.selectionModel().currentChanged.connect(self._on_result)
        mv.addWidget(self.results, 1)
        self.session_title = wrap_label(bold=True)
        mv.addWidget(self.session_title)
        self.session_model = QStandardItemModel(self)
        self.session_list = QListView()
        self.session_list.setModel(self.session_model)
        self.session_list.setItemDelegate(TwoLineDelegate(self.session_list))
        self.session_list.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.session_list.selectionModel().currentChanged.connect(self._on_result)
        mv.addWidget(self.session_list, 1)
        self.session_note = wrap_label(muted=True)
        mv.addWidget(self.session_note)
        splitter.addWidget(middle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumWidth(300)
        self.detail = QWidget()
        self.detail_layout = QVBoxLayout(self.detail)
        self.detail_layout.setContentsMargins(6, 0, 4, 8)
        scroll.setWidget(self.detail)
        splitter.addWidget(scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 3)
        splitter.setSizes([200, 560, 520])
        self.splitter = splitter
        self.categories.setCurrentRow(0)

    # -- localisation -----------------------------------------------------------------
    def retranslate(self) -> None:
        t = self.tr_
        self.title.setText(t("nav.library"))
        for i in range(self.categories.count()):
            item = self.categories.item(i)
            item.setText(t(f"lib.nav.{item.data(Qt.ItemDataRole.UserRole)}"))
        self.search_edit.setPlaceholderText(t("lib.search.placeholder"))
        self.search_button.setText(t("lib.search"))
        self.session_title.setText(t("lib.session.title"))
        self.session_note.setText(t("lib.session.note"))
        self.categories.setAccessibleName(t("nav.library"))
        self._render_category()
        self._render_results()
        self._render_session()
        self._render_detail()

    # -- categories ---------------------------------------------------------------------
    def _on_category(self, row: int) -> None:
        if 0 <= row < len(CATEGORY_ORDER):
            self.category = CATEGORY_ORDER[row]
            self.search_result = None
            self._render_category()
            self._render_results()
            self._render_session()

    def _catalog_types(self) -> tuple:
        catalog = ((self.snapshot.get("review") or {}).get("catalog") or {})
        return tuple((catalog.get("object_types") or {}).keys())

    def _render_category(self) -> None:
        t = self.tr_
        self.category_title.setText(t(f"lib.nav.{self.category}"))
        searchable = self.category not in ("relationships", "history")
        self.search_edit.setVisible(searchable)
        self.search_button.setVisible(searchable)
        if self.category == "relationships":
            capability = self.reads.relationship_listing()
            message = "" if capability.available else t(capability.reason_key)
            self.unavailable.show_message(message, "info")
        elif self.category == "history":
            self.unavailable.show_message(t("lib.history.intro"), "info")
        else:
            capability = self.reads.category_listing(self.category)
            self.unavailable.show_message("" if capability.available else t(capability.reason_key), "info")

    # -- search -------------------------------------------------------------------------
    def search(self, query: str) -> None:
        self.search_edit.setText(query)
        self._on_search()

    def _on_search(self) -> None:
        query = self.search_edit.text().strip()
        if not query:
            self.search_result = None
            self._render_results()
            return
        self.search_query = query
        keys = library_port.type_keys_for(self.category, self._catalog_types())
        self.bridge.call("find_candidates", query, limit=50, type_keys=keys)

    def on_search_result(self, result: Any) -> None:
        if result.stale:
            return
        if not result.ok:
            self.results_note.setText(self.tr_.error_text(result.error))
            return
        self.search_result = (result.snapshot or {}).get("candidate_search") or {"items": []}
        self.technical.emit({"library_search": self.search_result})
        self._render_results()

    def _render_results(self) -> None:
        t = self.tr_
        self.results_model.clear()
        searchable = self.category not in ("relationships", "history")
        self.results.setVisible(searchable and self.search_result is not None)
        if not searchable or self.search_result is None:
            self.results_note.setText("")
            return
        items = [i for i in self.search_result.get("items") or () if isinstance(i, dict)]
        for item in items:
            std = QStandardItem(str(item.get("label") or ""))
            std.setData(t.type_label(item.get("type")), SUBTITLE_ROLE)
            std.setData(("record", item.get("object_id"), None), PAYLOAD_ROLE)
            self.results_model.appendRow(std)
        coverage = self.search_result.get("coverage") or {}
        complete = (t("lib.results.complete") if coverage.get("complete_within_scope")
                    and not self.search_result.get("truncated") else t("lib.results.truncated"))
        head = (t("lib.results.count", n=len(items)) if items
                else t("lib.results.none", q=self.search_query))
        self.results_note.setText(f"{head} {t('lib.results.coverage', complete=complete)}")

    # -- session-known items (this session only; not a library listing) ------------------
    def on_snapshot(self, snapshot: dict) -> None:
        self.snapshot = snapshot or {}
        self._render_session()

    def _render_session(self) -> None:
        t = self.tr_
        self.session_model.clear()
        records = [r for r in self.snapshot.get("known_records") or () if isinstance(r, dict)]
        relations = [r for r in self.snapshot.get("known_relations") or () if isinstance(r, dict)]
        keys = library_port.CATEGORIES.get(self.category)
        rows = 0
        if self.category == "relationships":
            for rel in relations:
                text = t("lib.detail.relation", subject=rel.get("subject_label") or "…",
                         rel=t.rel_label(rel.get("rel_type")), object=rel.get("object_label") or "…")
                std = QStandardItem(text)
                std.setData(t("lib.nav.relationships"), SUBTITLE_ROLE)
                std.setData(("relation", rel.get("relation_id"), None), PAYLOAD_ROLE)
                self.session_model.appendRow(std)
                rows += 1
        else:
            for rec in records:
                if keys and rec.get("type") not in keys:
                    continue
                std = QStandardItem(str(rec.get("label") or ""))
                std.setData(t.type_label(rec.get("type")), SUBTITLE_ROLE)
                std.setData(("record", rec.get("record_id"), None), PAYLOAD_ROLE)
                self.session_model.appendRow(std)
                rows += 1
        if rows == 0:
            placeholder = QStandardItem(t("lib.session.empty"))
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.session_model.appendRow(placeholder)

    # -- detail -----------------------------------------------------------------------
    def _on_result(self, current, _previous) -> None:
        payload = current.data(PAYLOAD_ROLE) if current.isValid() else None
        if not payload:
            return
        kind, ident, revision = payload
        if kind == "record":
            self.open_record(ident, revision)
        elif kind == "relation":
            self.bridge.call("open_relation", ident)

    def open_record(self, record_id: str, revision: int | None = None) -> None:
        self.bridge.call("open_record", record_id, revision=revision)

    def on_record_result(self, result: Any) -> None:
        if result.stale:
            return
        if not result.ok:
            self._show_error(result.error)
            return
        snap = result.snapshot or {}
        self.record = snap.get("selected_record")
        self.revisions = list(snap.get("record_revisions") or [])
        self.relation = None
        self.technical.emit({"record": self.record, "revisions": self.revisions})
        self._render_detail()

    def on_relation_result(self, result: Any) -> None:
        if result.stale:
            return
        if not result.ok:
            self._show_error(result.error)
            return
        snap = result.snapshot or {}
        self.relation = snap.get("selected_relation")
        self.record = None
        self.technical.emit({"relation": self.relation})
        self._render_detail()

    def _show_error(self, error: Any) -> None:
        clear_layout(self.detail_layout)
        banner = Banner()
        banner.show_message(self.tr_.error_text(error), "danger")
        self.detail_layout.addWidget(banner)
        self.detail_layout.addStretch(1)

    def _label_for(self, record_id: Any) -> str:
        resolved = (self.snapshot.get("resolved_objects") or {}).get(record_id) or {}
        return str(resolved.get("label") or "…")

    def _render_detail(self) -> None:
        t = self.tr_
        layout = self.detail_layout
        clear_layout(layout)
        if self.record:
            self._render_record(self.record)
        elif self.relation:
            self._render_relation(self.relation)
        else:
            layout.addWidget(wrap_label(t("lib.detail.empty"), muted=True))
        layout.addStretch(1)

    def _render_record(self, rec: dict) -> None:
        t = self.tr_
        layout = self.detail_layout
        layout.addWidget(wrap_label(str(rec.get("label") or ""), bold=True, point_delta=2, selectable=True))
        current = t("lib.detail.current") if rec.get("is_current") else ""
        meta = QHBoxLayout()
        meta.addWidget(wrap_label(t("lib.detail.type", type=t.type_label(rec.get("type")),
                                    rev=rec.get("revision"), current=current), muted=True), 1)
        if rec.get("status") == "admitted":
            meta.addWidget(Chip(t("card.state.admitted"), "success"))
        layout.addLayout(meta)
        evidence = rec.get("evidence") or {}
        fields = QGroupBox(t("lib.detail.fields"))
        grid = QGridLayout(fields)
        row = 0
        for name, value in (rec.get("attributes") or {}).items():
            grid.addWidget(wrap_label(t.attr_label(name), muted=True), row, 0)
            if model.is_unknown_value(value):
                reason = value.get("reason")
                text = t("card.field.unknown", reason=reason) if reason else t("card.field.unknown_plain")
            else:
                text = model.display_value(value)
            grid.addWidget(wrap_label(text, selectable=True), row, 1)
            ev = evidence.get(f"attributes.{name}") or {}
            basis = t.optional("basis", ev.get("basis"), ev.get("basis") or "")
            quote = (ev.get("anchor") or {}).get("quote")
            grid.addWidget(wrap_label(f"“{quote}”" if quote else basis, muted=True), row, 2)
            row += 1
        grid.setColumnStretch(1, 1)
        layout.addWidget(fields)
        layout.addWidget(self._evidence_box(rec))
        layout.addWidget(self._relations_box(rec))
        layout.addWidget(self._versions_box(rec))

    def _evidence_box(self, view: dict) -> QWidget:
        t = self.tr_
        box = QGroupBox(t("lib.detail.evidence"))
        v = QVBoxLayout(box)
        sources = []
        for anchor in view.get("operation_anchors") or ():
            if isinstance(anchor, dict):
                sources.append((anchor.get("source") or {}, (anchor.get("anchor") or {}).get("quote")))
        for ev in (view.get("evidence") or {}).values():
            if isinstance(ev, dict) and (ev.get("anchor") or {}).get("quote"):
                sources.append((ev.get("source") or {}, ev["anchor"]["quote"]))
        seen = set()
        for source, quote in sources:
            key = (source.get("source_id"), source.get("revision"), quote)
            if key in seen or not source.get("source_id"):
                continue
            seen.add(key)
            row = QHBoxLayout()
            row.addWidget(wrap_label(t("card.evidence.stated", quote=quote or ""), selectable=True), 1)
            button = QPushButton(t("lib.detail.open_source"))
            button.clicked.connect(lambda _=False, s=source: self.openNote.emit(
                s.get("source_id"), int(s.get("revision") or 0)))
            row.addWidget(button)
            v.addLayout(row)
        if not seen:
            v.addWidget(wrap_label(t("lib.detail.evidence.none"), muted=True))
        return box

    def _relations_box(self, rec: dict) -> QWidget:
        t = self.tr_
        box = QGroupBox(t("lib.nav.relationships"))
        v = QVBoxLayout(box)
        rid = rec.get("record_id")
        for rel in self.snapshot.get("known_relations") or ():
            if not isinstance(rel, dict) or rid not in (rel.get("subject_record_id"), rel.get("object_record_id")):
                continue
            text = t("lib.detail.relation", subject=rel.get("subject_label") or "…",
                     rel=t.rel_label(rel.get("rel_type")), object=rel.get("object_label") or "…")
            link = wrap_label()
            link.setTextFormat(Qt.TextFormat.RichText)
            link.setText(f'<a href="relation">{html.escape(text)}</a>')
            link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                         | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            link.setAccessibleName(text)
            link.linkActivated.connect(lambda _href, r=rel.get("relation_id"): self.bridge.call("open_relation", r))
            v.addWidget(link)
        capability = self.reads.related_items()
        if not capability.available:
            v.addWidget(wrap_label(t(capability.reason_key), muted=True))
        return box

    def _versions_box(self, rec: dict) -> QWidget:
        t = self.tr_
        box = QGroupBox(t("lib.detail.versions"))
        v = QVBoxLayout(box)
        for revision in self.revisions:
            if not isinstance(revision, dict):
                continue
            kind = revision.get("revision_kind")
            text = t("lib.detail.version_row", rev=revision.get("revision"),
                     kind=t.optional("lib.revision_kind", kind, kind or ""),
                     time=model.local_time(revision.get("recorded_utc"), t.locale))
            button = QPushButton(text)
            button.setEnabled(revision.get("revision") != rec.get("revision"))
            button.clicked.connect(lambda _=False, r=revision.get("revision"), i=rec.get("record_id"):
                                   self.open_record(i, r))
            v.addWidget(button)
        return box

    def _render_relation(self, rel: dict) -> None:
        t = self.tr_
        layout = self.detail_layout
        subject = (rel.get("subject") or {}).get("record_id")
        obj = (rel.get("object") or {}).get("record_id")
        layout.addWidget(wrap_label(t("lib.detail.relation", subject=self._label_for(subject),
                                      rel=t.rel_label(rel.get("rel_type")), object=self._label_for(obj)),
                                    bold=True, point_delta=2, selectable=True))
        status = rel.get("evidence_status")
        if status:
            layout.addWidget(wrap_label(t.optional("card.link.status", status, status), muted=True))
        ends = QHBoxLayout()
        for record_id in (subject, obj):
            if record_id:
                button = QPushButton(self._label_for(record_id))
                button.clicked.connect(lambda _=False, r=record_id: self.open_record(r))
                ends.addWidget(button)
        ends.addStretch(1)
        layout.addLayout(ends)
        layout.addWidget(self._evidence_box(rel))
