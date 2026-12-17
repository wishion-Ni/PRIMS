"""Review & Organize: flat inbox, note with evidence, suggestion cards, discussion."""

from __future__ import annotations

import html
import uuid
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import model, textspan
from .strings import Tr
from .widgets import (
    HEADER_ROLE,
    PAYLOAD_ROLE,
    SECTION_TONES,
    STATE_TONES,
    SUBTITLE_ROLE,
    TONE_ROLE,
    Banner,
    Chip,
    SourceView,
    TwoLineDelegate,
    clear_layout,
    wrap_label,
)

_WRITE_KINDS = {"approve": "res.confirmed", "defer": "res.deferred", "reject": "res.rejected",
                "reopen": "res.reopened", "edit": "res.edited", "admit": "res.added"}


def _default_reason(parent: QWidget, title: str, prompt: str) -> str | None:
    text, ok = QInputDialog.getMultiLineText(parent, title, prompt)
    return text if ok else None


def _default_confirm(parent: QWidget, title: str, prompt: str, accept_text: str) -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, title, prompt, parent=parent)
    ok = box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    return box.clickedButton() is ok


class ClickLabel(QLabel):
    """A wrapping checkbox caption: QCheckBox text itself cannot wrap."""

    def __init__(self, text: str, box: QCheckBox) -> None:
        super().__init__(text)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setBuddy(box)
        self._box = box

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._box.isEnabled():
            self._box.toggle()
        super().mousePressEvent(event)


class SuggestionCard(QFrame):
    selected = Signal(object)

    def __init__(self, page: "OrganizePage", card: model.CardView, actions: dict,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.page = page
        self.card = card
        self.actions = actions
        self.setObjectName("card")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.ack_boxes: list[QCheckBox] = []
        self.buttons: dict[str, QPushButton] = {}
        self.evidence_buttons: list[QPushButton] = []
        self._build()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.selected.emit(self)
        super().mousePressEvent(event)

    def title(self) -> str:
        t = self.page.tr_
        if self.card.summary:
            return self.card.summary
        if self.card.items:
            return self.card.items[0].label or t("card.untitled")
        return t("card.untitled")

    def _build(self) -> None:
        t = self.page.tr_
        card = self.card
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        head = QHBoxLayout()
        title = wrap_label(self.title(), bold=True, point_delta=1, selectable=True)
        head.addWidget(title, 1)
        state_key = f"card.state.{card.state}" if card.state in STATE_TONES else "card.state.other"
        self.chip = Chip(t(state_key), STATE_TONES.get(card.state, "neutral"))
        head.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(head)

        # actions sit in the card header, never at the bottom of the window
        # Two short rows so every action stays reachable in a narrow pane.
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar2 = QHBoxLayout()
        bar2.setSpacing(6)
        specs = (("confirm", "card.confirm", True), ("add", "card.add", True),
                 ("later", "card.later", False), ("reject", "card.reject", False),
                 ("reopen", "card.reopen", False), ("edit_fields", "card.edit", False),
                 ("edit_summary", "card.edit_summary", False))
        relevant = self._relevant_actions()
        for name, key, primary in specs:
            if name not in relevant:
                continue
            b = QPushButton(t(key))
            if primary:
                b.setProperty("primary", True)
            b.setEnabled(bool(self.actions.get(name)))
            b.clicked.connect(lambda _=False, n=name: self.page.card_action(self, n))
            self.buttons[name] = b
            (bar2 if name in ("edit_fields", "edit_summary") else bar).addWidget(b)
        discuss = QPushButton(t("card.discuss"))
        discuss.clicked.connect(lambda: self.page.discuss_card(self))
        self.buttons["discuss"] = discuss
        bar2.addWidget(discuss)
        bar.addStretch(1)
        bar2.addStretch(1)
        v.addLayout(bar)
        v.addLayout(bar2)
        if "edit_fields" in relevant and card.codes:
            v.addWidget(wrap_label(t("card.edit.locked"), muted=True))

        note_key = {"approved": "card.approved.note", "admitted": "card.admitted.note",
                    "rejected": "card.rejected.note"}.get(card.state)
        if note_key:
            v.addWidget(wrap_label(t(note_key), muted=True))
        if card.state == "blocked":
            blocked = Banner()
            text = t("card.blocked.note")
            if card.block_codes:
                reasons = "; ".join(t.error_text(type("E", (), {"code": c})()) for c in card.block_codes)
                text += "\n" + t("card.blocked.reason", reason=reasons)
            else:
                text += "\n" + t("card.blocked.no_reason")
            blocked.show_message(text, "danger")
            v.addWidget(blocked)

        for item in card.items:
            v.addWidget(self._item_widget(item))
        if card.links:
            v.addWidget(wrap_label(t("card.links"), bold=True))
            for link in card.links:
                v.addLayout(self._link_row(link))
        if card.codes:
            v.addWidget(wrap_label(t("card.checks.title"), bold=True))
            for code, path in card.codes:
                where = t("code.path.group") if path == "group" else path
                text = f"{t.code_text(code)} ({where})"
                box = QCheckBox()
                box.setAccessibleName(text)
                box.setProperty("ack", {"code": code, "path": path})
                box.setChecked((code, path) in self.page.acks_for(card.group_id))
                box.toggled.connect(lambda on, c=code, p=path: self.page.set_ack(card.group_id, c, p, on))
                box.toggled.connect(self._update_confirm)
                box.setEnabled(card.state in ("pending_review", "deferred") and bool(self.actions.get("confirm")))
                self.ack_boxes.append(box)
                row = QHBoxLayout()
                row.addWidget(box, 0, Qt.AlignmentFlag.AlignTop)
                label = ClickLabel(text, box)
                row.addWidget(label, 1)
                v.addLayout(row)
            if card.state in ("pending_review", "deferred"):
                v.addWidget(wrap_label(t("card.checks.hint"), muted=True))
        self._update_confirm()

    def _relevant_actions(self) -> set:
        state = self.card.state
        if state in ("pending_review",):
            return {"confirm", "later", "reject", "edit_fields", "edit_summary"}
        if state == "deferred":
            return {"confirm", "reject", "edit_fields", "edit_summary"}
        if state == "approved":
            return {"add", "reject", "edit_fields", "edit_summary"}
        if state == "rejected":
            return {"reopen"}
        return set()

    def _item_widget(self, item: model.ItemView) -> QWidget:
        t = self.page.tr_
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(12)
        heading = wrap_label(f"{t('card.item.new', type=t.type_label(item.type_key))} · {item.label}",
                             bold=True, selectable=True)
        grid.addWidget(heading, 0, 0, 1, 3)
        row = 1
        if item.anchor and item.anchor.span:
            grid.addWidget(self._evidence_button(item.anchor, f"{item.label}"), row, 0, 1, 3,
                           Qt.AlignmentFlag.AlignLeft)
            row += 1
        for field in item.fields:
            name = wrap_label(t.attr_label(field.name), muted=True)
            grid.addWidget(name, row, 0)
            if field.unknown:
                reason = field.unknown_reason
                value = t("card.field.unknown", reason=reason) if reason else t("card.field.unknown_plain")
            else:
                value = model.display_value(field.value)
            value_label = wrap_label(value, selectable=True)
            grid.addWidget(value_label, row, 1)
            if field.evidence is not None and field.evidence.span is not None:
                grid.addWidget(self._evidence_button(field.evidence,
                                                     f"{item.label} · {t.attr_label(field.name)}"), row, 2)
            row += 1
        grid.setColumnStretch(1, 1)
        return box

    def _link_row(self, link: model.LinkView) -> QHBoxLayout:
        t = self.page.tr_
        row = QHBoxLayout()
        sentence = t("card.link.sentence", subject=link.subject or "…", rel=t.rel_label(link.rel_type),
                     object=link.obj or "…")
        if link.evidence_status:
            sentence += f" ({t.optional('card.link.status', link.evidence_status, link.evidence_status)})"
        row.addWidget(wrap_label(sentence, selectable=True), 1)
        if link.evidence is not None and link.evidence.span is not None:
            row.addWidget(self._evidence_button(link.evidence, sentence))
        return row

    def _evidence_button(self, evidence: model.Evidence, target_label: str) -> QPushButton:
        t = self.page.tr_
        quote = evidence.span.quote if evidence.span else ""
        full_quote = quote
        if len(quote) > 32:  # long quotes are elided on the button; the note shows them in full
            quote = quote[:31] + "…"
        key = "card.evidence.stated" if evidence.located else "card.evidence.not_found"
        b = QPushButton(t(key, quote=quote))
        b.setProperty("evidence", True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        tip = t("card.evidence.tip")
        if evidence.basis or evidence.certainty:
            tip += "\n" + t("card.evidence.basis",
                            basis=t.optional("basis", evidence.basis, evidence.basis or ""),
                            certainty=t.optional("certainty", evidence.certainty, evidence.certainty or ""))
        b.setToolTip(tip)
        b.setAccessibleName(f"{t('card.evidence.tip')}: {full_quote}")
        b.clicked.connect(lambda _=False, e=evidence, lbl=target_label: self.page.show_evidence(e, lbl))
        self.evidence_buttons.append(b)
        return b

    def acknowledged(self) -> list:
        return [dict(box.property("ack")) for box in self.ack_boxes if box.isChecked()]

    def _update_confirm(self) -> None:
        button = self.buttons.get("confirm")
        if button is None:
            return
        allowed = bool(self.actions.get("confirm"))
        all_ticked = all(box.isChecked() for box in self.ack_boxes)
        button.setEnabled(allowed and all_ticked)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)


class EditDialog(QDialog):
    """Edit one item of a suggestion. New values must quote the source note."""

    def __init__(self, page: "OrganizePage", card: model.CardView, cancelled: int) -> None:
        super().__init__(page)
        self.page = page
        self.card = card
        t = page.tr_
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.items = [i for i in card.items]
        label = card.summary or (self.items[0].label if self.items else "")
        self.setWindowTitle(t("edit.title", label=label))
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.addWidget(wrap_label(t("edit.intro")))
        warn = Banner()
        warn.show_message(t("edit.warning", n=cancelled) if cancelled else t("edit.warning_none"),
                          "warning")
        v.addWidget(warn)
        form = QFormLayout()
        self.target = QComboBox()
        self.targets: list[tuple] = []
        for item in self.items:
            self.targets.append(("label", item, None))
            self.target.addItem(f"{item.label} · {t('edit.name')}")
            for field in item.fields:
                self.targets.append(("field", item, field))
                self.target.addItem(f"{item.label} · {t.attr_label(field.name)}")
        form.addRow(t("edit.field.value") + " —", self.target)
        self.value = QLineEdit()
        form.addRow(t("edit.field.value"), self.value)
        qrow = QHBoxLayout()
        self.quote_label = wrap_label(t("edit.field.no_quote"), muted=True)
        self.use_selection = QPushButton(t("edit.field.use_selection"))
        self.use_selection.clicked.connect(self._use_selection)
        qrow.addWidget(self.quote_label, 1)
        qrow.addWidget(self.use_selection)
        form.addRow(t("edit.field.quote"), qrow)
        self.unknown = QCheckBox(t("edit.field.mark_unknown"))
        self.unknown.toggled.connect(self._sync)
        form.addRow("", self.unknown)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText(t("edit.field.reason"))
        form.addRow("", self.reason)
        v.addLayout(form)
        self.message = Banner()
        v.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.save_button = QPushButton(t("edit.apply_field"))
        self.save_button.setProperty("primary", True)
        self.save_button.clicked.connect(self._save)
        cancel = QPushButton(t("dlg.cancel"))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        v.addLayout(buttons)
        self.span: textspan.Span | None = None
        self.target.currentIndexChanged.connect(self._on_target)
        self._on_target(0)

    def _current(self) -> tuple:
        index = self.target.currentIndex()
        return self.targets[index] if 0 <= index < len(self.targets) else (None, None, None)

    def _on_target(self, _index: int) -> None:
        t = self.page.tr_
        kind, item, field = self._current()
        self.span = None
        self.quote_label.setText(t("edit.field.no_quote"))
        self.message.clear_message()
        if kind == "label":
            self.value.setText(item.label)
            self.save_button.setText(t("edit.apply_name"))
        elif kind == "field":
            self.value.setText("" if field.unknown else model.display_value(field.value))
            self.save_button.setText(t("edit.apply_field"))
        self._sync()

    def _sync(self) -> None:
        t = self.page.tr_
        kind, _item, field = self._current()
        is_field = kind == "field"
        editable = is_field and field.kind in model.EDITABLE_KINDS
        self.unknown.setVisible(is_field)
        self.reason.setVisible(is_field and self.unknown.isChecked())
        self.use_selection.setVisible(is_field and not self.unknown.isChecked())
        self.quote_label.setVisible(is_field and not self.unknown.isChecked())
        self.value.setEnabled(kind == "label" or (editable and not self.unknown.isChecked()))
        if is_field and not editable and not self.unknown.isChecked():
            self.message.show_message(t("edit.field.unsupported"), "info")

    def _use_selection(self) -> None:
        span = self.page.source_view.selected_span()
        if span is None:
            self.message.show_message(self.page.tr_("edit.err.quote_required"), "warning")
            return
        self.span = span
        self.quote_label.setText(self.page.tr_("card.evidence.stated", quote=span.quote))
        if not self.value.text().strip():
            self.value.setText(span.quote)
        self.message.clear_message()

    def build(self) -> dict:
        kind, item, field = self._current()
        payload = self.page.group_payload(self.card.group_id)
        if kind == "label":
            return model.build_label_edit(payload, item.op_index, self.value.text())
        if self.unknown.isChecked():
            return model.build_field_edit(payload, item.op_index, field.name, field.kind,
                                          unknown_reason=self.reason.text())
        return model.build_field_edit(payload, item.op_index, field.name, field.kind,
                                      raw_value=self.value.text(), span=self.span,
                                      source_text=self.page.source_view.source_text())

    def _save(self) -> None:
        try:
            new_group = self.build()
        except model.EditError as exc:
            self.message.show_message(self.page.tr_(exc.key), "warning")
            return
        if self.page.submit_edit(self.card.group_id, new_group):
            self.accept()


class OrganizePage(QWidget):
    statusMessage = Signal(str)
    technical = Signal(object)
    openNote = Signal(str, int)

    def __init__(self, bridge: Any, tr: Tr, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.tr_ = tr
        self.index = model.WorkspaceIndex()
        self.entries: list[model.InboxEntry] = []
        self.selected_entry: model.InboxEntry | None = None
        self.review: dict | None = None
        self.snapshot: dict = {}
        self.cards: list[SuggestionCard] = []
        self.card_views: list[model.CardView] = []
        self.selected_card: SuggestionCard | None = None
        self.discussion_target: tuple = ("proposal", "")
        self.unorganized_note: dict | None = None
        self.feedback: dict = {}
        self.scenarios: list = []
        self.reason_dialog: Callable[[QWidget, str, str], str | None] = _default_reason
        self.confirm_dialog: Callable[[QWidget, str, str, str], bool] = _default_confirm
        self.edit_dialog: EditDialog | None = None
        self._pending_open: str | None = None
        self._acks: dict = {}
        self._build()
        self.retranslate()

    # -- layout -------------------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        outer.addWidget(self.title)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        outer.addWidget(self.splitter, 1)

        inbox = QWidget()
        inbox.setMinimumWidth(200)
        iv = QVBoxLayout(inbox)
        iv.setContentsMargins(0, 0, 6, 0)
        head = QHBoxLayout()
        self.inbox_title = QLabel()
        self.inbox_title.setObjectName("paneTitle")
        self.refresh_button = QPushButton()
        self.refresh_button.clicked.connect(lambda: self._host("load_index")())
        head.addWidget(self.inbox_title, 1)
        head.addWidget(self.refresh_button)
        iv.addLayout(head)
        self.inbox_model = QStandardItemModel(self)
        self.inbox_view = QListView()
        self.inbox_view.setModel(self.inbox_model)
        self.inbox_view.setItemDelegate(TwoLineDelegate(self.inbox_view))
        self.inbox_view.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.inbox_view.selectionModel().currentChanged.connect(self._on_inbox_current)
        iv.addWidget(self.inbox_view, 1)
        self.inbox_coverage = wrap_label(muted=True)
        iv.addWidget(self.inbox_coverage)
        self.inbox_more = QPushButton()
        self.inbox_more.clicked.connect(lambda: self._host("load_index")(more=True))
        iv.addWidget(self.inbox_more)
        self.splitter.addWidget(inbox)

        note = QWidget()
        note.setMinimumWidth(220)
        nv = QVBoxLayout(note)
        nv.setContentsMargins(6, 0, 6, 0)
        self.note_title = QLabel()
        self.note_title.setObjectName("paneTitle")
        nv.addWidget(self.note_title)
        self.note_meta = wrap_label(muted=True)
        nv.addWidget(self.note_meta)
        self.history_banner = Banner()
        nv.addWidget(self.history_banner)
        self.source_view = SourceView()
        self.source_view.selectionChangedSpan.connect(self._on_source_selection)
        nv.addWidget(self.source_view, 1)
        self.evidence_label = wrap_label(muted=True, selectable=True)
        nv.addWidget(self.evidence_label)
        self.splitter.addWidget(note)

        right = QWidget()
        right.setMinimumWidth(320)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        self.tabs = QTabWidget()
        rv.addWidget(self.tabs, 1)
        # suggestions tab
        sug = QWidget()
        sv = QVBoxLayout(sug)
        sv.setContentsMargins(4, 6, 4, 4)
        self.org_header = wrap_label(bold=True)
        sv.addWidget(self.org_header)
        self.org_source = wrap_label(muted=True)
        sv.addWidget(self.org_source)
        self.counts_row = QHBoxLayout()
        sv.addLayout(self.counts_row)
        self.guide = Banner()
        sv.addWidget(self.guide)
        self.message = Banner()
        sv.addWidget(self.message)
        self.refresh_review_button = QPushButton()
        self.refresh_review_button.clicked.connect(self.refresh_review)
        self.refresh_review_button.hide()
        sv.addWidget(self.refresh_review_button)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_host = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(10)
        self.scroll.setWidget(self.cards_host)
        sv.addWidget(self.scroll, 1)
        self.tabs.addTab(sug, "")
        # discussion tab
        disc = QWidget()
        dv = QVBoxLayout(disc)
        dv.setContentsMargins(4, 6, 4, 4)
        self.disc_banner = Banner()
        dv.addWidget(self.disc_banner)
        self.disc_target = wrap_label(bold=True)
        dv.addWidget(self.disc_target)
        self.disc_history = QTextBrowser()
        self.disc_history.setOpenLinks(False)
        dv.addWidget(self.disc_history, 1)
        self.disc_input = QPlainTextEdit()
        self.disc_input.setMaximumHeight(90)
        dv.addWidget(self.disc_input)
        drow = QHBoxLayout()
        self.disc_add = QPushButton()
        self.disc_add.clicked.connect(self._add_comment)
        self.disc_sim = QPushButton()
        self.disc_sim.clicked.connect(self._simulate)
        self.disc_clear = QPushButton()
        self.disc_clear.clicked.connect(lambda: self.bridge.call("clear_feedback"))
        drow.addWidget(self.disc_add)
        drow.addWidget(self.disc_sim)
        drow.addStretch(1)
        drow.addWidget(self.disc_clear)
        dv.addLayout(drow)
        self.tabs.addTab(disc, "")
        self.splitter.addWidget(right)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 4)

    def _host(self, name: str):
        """A main-window action, or a no-op when the page is hosted elsewhere (tests)."""
        return getattr(self.window(), name, lambda *a, **k: None)

    def retranslate(self) -> None:
        t = self.tr_
        self.title.setText(t("nav.organize"))
        self.inbox_title.setText(t("org.inbox.title"))
        self.refresh_button.setText(t("org.inbox.refresh"))
        self.inbox_more.setText(t("org.inbox.more"))
        self.note_title.setText(t("org.note.title"))
        self.refresh_review_button.setText(t("menu.view.refresh"))
        self.tabs.setTabText(0, t("org.tab.suggestions"))
        self.tabs.setTabText(1, t("org.tab.discussion"))
        self.disc_banner.show_message(t("disc.banner"), "warning")
        self.disc_input.setPlaceholderText(t("disc.placeholder"))
        self.disc_add.setText(t("disc.add"))
        self.disc_sim.setText(t("disc.simulate"))
        self.disc_clear.setText(t("disc.clear"))
        self.inbox_view.setAccessibleName(t("org.inbox.title"))
        self.source_view.setAccessibleName(t("org.note.title"))
        self._render_inbox()
        self._render_review()
        self._render_discussion()
        self._render_message()
        self._render_evidence_label()

    # -- index / inbox --------------------------------------------------------------
    def set_index(self, index: model.WorkspaceIndex) -> None:
        self.index = index
        rows = model.note_rows(index.sources, index.stream)
        self.entries = model.build_inbox(rows, index.requests)
        self._render_inbox()

    def set_scenarios(self, scenarios: list) -> None:
        self.scenarios = list(scenarios or [])

    def attention_count(self) -> int:
        return sum(1 for e in self.entries if e.section in ("review", "ready", "attention"))

    def _entry_key(self, entry: model.InboxEntry | None) -> tuple | None:
        if entry is None:
            return None
        return (entry.kind, entry.source_id, entry.source_revision, entry.request_id)

    def _render_inbox(self) -> None:
        t = self.tr_
        selected_key = self._entry_key(self.selected_entry)
        self.inbox_view.selectionModel().blockSignals(True)
        self.inbox_model.clear()
        current_index = None
        section = None
        for entry in self.entries:
            if entry.section != section:
                section = entry.section
                count = sum(1 for e in self.entries if e.section == section)
                header = QStandardItem(f"{t(f'org.section.{section}')} · {count}")
                header.setData(True, HEADER_ROLE)
                header.setData(SECTION_TONES.get(section, "neutral"), TONE_ROLE)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                self.inbox_model.appendRow(header)
            item = QStandardItem(entry.title or "…")
            status = t(entry.status_key)
            if entry.counts:
                status += " · " + ", ".join(t(f"count.{s}", n=n) for s, n in entry.counts)
            when = model.local_time(entry.time_utc, t.locale)
            item.setData(f"{status} · {when}" if when else status, SUBTITLE_ROLE)
            item.setData(SECTION_TONES.get(entry.section, "neutral"), TONE_ROLE)
            item.setData(entry, PAYLOAD_ROLE)
            item.setToolTip(f"{entry.title}\n{status}")
            item.setAccessibleText(f"{t(f'org.section.{entry.section}')}: {entry.title}. {status}")
            self.inbox_model.appendRow(item)
            if self._entry_key(entry) == selected_key:
                current_index = item.index()
        if current_index is not None:
            self.inbox_view.setCurrentIndex(current_index)
        self.inbox_view.selectionModel().blockSignals(False)
        n = len(self.index.sources)
        if not self.index.loaded:
            self.inbox_coverage.setText(t("org.inbox.loading"))
        elif self.index.error is not None:
            self.inbox_coverage.setText(t("notes.list.error", message=t.error_text(self.index.error)))
        elif not self.entries:
            self.inbox_coverage.setText(t("org.inbox.empty"))
        else:
            text = t("org.inbox.coverage.partial" if self.index.sources_has_more
                     else "org.inbox.coverage.complete", n=n)
            if self.index.request_pages_incomplete:
                text += " " + t("org.inbox.requests_incomplete")
            self.inbox_coverage.setText(text)
        self.inbox_more.setVisible(bool(self.index.sources_has_more))

    def _on_inbox_current(self, current, _previous) -> None:
        entry = current.data(PAYLOAD_ROLE) if current.isValid() else None
        if isinstance(entry, model.InboxEntry):
            self.select_entry(entry)

    def select_entry(self, entry: model.InboxEntry) -> None:
        self.selected_entry = entry
        self._say(None)
        if entry.kind == "request" and entry.request_id:
            self.open_request(entry.request_id)
        else:
            self.review = None
            self.unorganized_note = None
            self._render_review(loading=True)

            def task(service, sid=entry.source_id, rev=entry.source_revision):
                return service.open_source(sid, revision=rev).get("current_source")
            self.bridge.submit("org-note", task, label="Open note", supersede=True)

    def open_request(self, request_id: str) -> None:
        self._pending_open = request_id
        self._render_review(loading=True)
        self.bridge.submit("review-open", lambda s, rid=request_id: s.open_review(rid),
                           label="Open review", supersede=True)

    def focus_request(self, request_id: str) -> None:
        entry = next((e for e in self.entries if e.request_id == request_id), None)
        if entry is not None:
            self.selected_entry = entry
            self._render_inbox()
        self.open_request(request_id)

    # -- results ------------------------------------------------------------------
    def on_snapshot(self, snapshot: dict) -> None:
        self.snapshot = snapshot or {}
        self.feedback = self.snapshot.get("feedback") or {}
        self._render_discussion()

    def on_open_result(self, result: Any) -> None:
        if result.stale:
            return
        if not result.ok:
            self.review = None
            self._render_review()
            self._say(error=result.error, tone="danger")
            return
        self._accept_review(result.snapshot)
        self._render_review()

    def on_org_note_result(self, result: Any) -> None:
        if result.stale or not result.ok:
            if not result.ok:
                self._say(error=result.error, tone="danger")
            return
        self.unorganized_note = result.value if isinstance(result.value, dict) else None
        self._render_review()

    def on_write_result(self, result: Any) -> None:
        t = self.tr_
        snap = result.snapshot or self.bridge.snapshot or {}
        if result.ok:
            self._accept_review(snap)
            self._render_review()
            action = (snap.get("last_action") or {})
            key = _WRITE_KINDS.get(action.get("kind"))
            title = self._title_for_group(action.get("group_id"))
            if key:
                self._say(key, "success", title=title)
                self.statusMessage.emit(t(key, title=title))
        else:
            error = result.error
            if snap:
                self._accept_review(snap)
            self._render_review()
            if t.is_unknown(error):
                self._say("err.unknown", "warning")
                self.refresh_review_button.show()
            elif t.is_stale(error):
                self._say("err.stale", "warning")
            elif getattr(error, "code", "") == "UI_HISTORICAL_SOURCE":
                self._say("err.historical", "warning")
            else:
                self._say(error=error, tone="danger")
        self._host("load_index")()

    def on_fixture_result(self, result: Any) -> None:
        t = self.tr_
        if not result.ok:
            self._say(error=result.error, tone="danger")
            self._host("load_index")()
            return
        snap = result.snapshot or {}
        review = snap.get("review") or {}
        request_id = (review.get("batch") or {}).get("request_id")
        self._pending_open = request_id
        self._accept_review(snap)
        self.selected_entry = None
        self._render_review()
        self._say("res.organized", "success")
        self._host("load_index")()

    def _accept_review(self, snap: dict | None) -> None:
        if not snap:
            return
        review = snap.get("review")
        if not isinstance(review, dict):
            return
        request_id = (review.get("batch") or {}).get("request_id")
        wanted = self._pending_open
        if wanted and request_id != wanted:
            return
        self.review = review
        self.snapshot = snap
        self.unorganized_note = None
        if self.selected_entry is None or self.selected_entry.request_id != request_id:
            entry = next((e for e in self.entries if e.request_id == request_id), None)
            if entry is not None:
                self.selected_entry = entry
        self.technical.emit({"review": review})

    def after_index(self) -> None:
        """Keep the inbox selection on the open organization after the index reloads."""
        if self.review:
            rid = (self.review.get("batch") or {}).get("request_id")
            entry = next((e for e in self.entries if e.request_id == rid), None)
            if entry is not None:
                self.selected_entry = entry
                self._render_inbox()

    # -- rendering ------------------------------------------------------------------
    def _busy(self) -> bool:
        return bool(self.bridge.busy("review"))

    def _render_review(self, loading: bool = False) -> None:
        t = self.tr_
        clear_layout(self.cards_layout)
        clear_layout(self.counts_row)
        self.cards = []
        self.card_views = []
        self.selected_card = None
        self.refresh_review_button.hide()
        self.history_banner.clear_message()
        if loading:
            self.org_header.setText(t("org.loading"))
            self.org_source.setText("")
            self.guide.clear_message()
            self.cards_layout.addStretch(1)
            return
        if self.review is None:
            self._render_without_review()
            return
        review = self.review
        source = review.get("source") or {}
        text = source.get("text") or ""
        if self.source_view.source_text() != text:
            self.source_view.set_source(text)
        self.note_meta.setText(t("org.note.version",
                                 time=model.local_time(source.get("captured_at") or source.get("recorded_utc"),
                                                       t.locale),
                                 rev=source.get("revision")))
        self.org_header.setText(model.first_line_title(text))
        self.org_source.setText(t("org.header.source"))
        batch = review.get("batch") or {}
        historical = bool(review.get("historical"))
        if historical:
            self.history_banner.show_message(
                t("org.guide.historical", orig=source.get("revision"),
                  cur=review.get("current_source_revision") or "?"), "historical")
        views = model.build_cards(review, block_codes=model.fixture_block_codes(self.snapshot, batch))
        self.card_views = views
        counts = model.group_counts([{"group_state": v.state} for v in views])
        for state, n in counts:
            self.counts_row.addWidget(Chip(t(f"count.{state}", n=n), STATE_TONES.get(state, "neutral")))
        self.counts_row.addStretch(1)
        busy = self._busy()
        states = {v.state for v in views}
        if historical:
            self.guide.clear_message()
        elif states & {"pending_review", "deferred"}:
            self.guide.show_message(t("org.guide.review"), "info")
        elif "approved" in states:
            self.guide.show_message(t("org.guide.ready"), "success")
        elif "blocked" in states:
            self.guide.show_message(t("org.guide.blocked"), "danger")
        else:
            self.guide.show_message(t("org.guide.done"), "neutral")
        for view in views:
            actions = model.available_actions(view, historical=historical, busy=busy)
            card = SuggestionCard(self, view, actions)
            card.selected.connect(self._select_card)
            self.cards.append(card)
            self.cards_layout.addWidget(card)
        unmatched = batch.get("unresolved") or []
        if unmatched:
            self.cards_layout.addWidget(self._unmatched_card(unmatched, review))
        self.cards_layout.addStretch(1)
        self._update_discussion_target()

    def _render_without_review(self) -> None:
        t = self.tr_
        note = self.unorganized_note
        self.guide.clear_message()
        if note is None:
            self.source_view.set_source("")
            self.note_meta.setText("")
            self.org_header.setText("")
            self.org_source.setText("")
            self.cards_layout.addWidget(wrap_label(t("org.empty"), muted=True))
            self.cards_layout.addStretch(1)
            return
        text = note.get("text") or ""
        self.source_view.set_source(text)
        self.note_meta.setText(t("org.note.version",
                                 time=model.local_time(note.get("captured_at") or note.get("recorded_utc"),
                                                       t.locale), rev=note.get("revision")))
        self.org_header.setText(model.first_line_title(text))
        self.org_source.setText(t("inbox.status.unorganized"))
        scenario = model.scenario_for_text(self.scenarios, text)
        if scenario is not None and note.get("is_latest"):
            button = QPushButton(t("notes.detail.org.start"))
            button.setProperty("primary", True)
            button.clicked.connect(lambda _=False, n=note, s=scenario: self._host("start_demo_organization")(
                s.get("scenario_id"), n.get("source_id"), n.get("revision")))
            self.cards_layout.addWidget(button)
        else:
            self.cards_layout.addWidget(wrap_label(t("notes.detail.org.only_demo"), muted=True))
        self.cards_layout.addStretch(1)

    def _unmatched_card(self, unmatched: list, review: dict) -> QWidget:
        t = self.tr_
        candidates = {c.get("object_id"): c.get("label") for c in review.get("candidates") or ()
                      if isinstance(c, dict)}
        frame = QFrame()
        frame.setObjectName("card")
        v = QVBoxLayout(frame)
        v.setContentsMargins(12, 10, 12, 10)
        v.addWidget(wrap_label(t("org.unmatched.title", n=len(unmatched)), bold=True))
        text = self.source_view.source_text()
        for item in unmatched:
            if not isinstance(item, dict):
                continue
            row = QHBoxLayout()
            row.addWidget(wrap_label(t("org.unmatched.item", mention=item.get("mention") or "",
                                       reason=item.get("reason") or ""), selectable=True), 1)
            span = textspan.parse_anchor(item.get("anchor"))
            if span is not None:
                ev = model.Evidence(None, None, None, span, textspan.verify(text, span), None, None)
                b = QPushButton(t("card.evidence.stated", quote=span.quote))
                b.setProperty("evidence", True)
                b.clicked.connect(lambda _=False, e=ev, m=item.get("mention"): self.show_evidence(e, m or ""))
                row.addWidget(b)
            v.addLayout(row)
            labels = [candidates.get(cid) for cid in item.get("candidate_ids") or () if candidates.get(cid)]
            v.addWidget(wrap_label(t("org.unmatched.candidates", labels=", ".join(labels)) if labels
                                   else t("org.unmatched.none"), muted=True))
        return frame

    def _title_for_group(self, group_id: Any) -> str:
        for view in self.card_views:
            if view.group_id == group_id:
                return view.summary or (view.items[0].label if view.items else self.tr_("card.untitled"))
        return self.tr_("card.untitled")

    def group_payload(self, group_id: str) -> dict:
        for group in ((self.review or {}).get("batch") or {}).get("groups") or ():
            if group.get("group_id") == group_id:
                return group.get("group") or {}
        return {}

    # -- messages are stored as keys so a language switch re-renders them -----------
    def _say(self, key: str | None = None, tone: str = "info", *, error: Any = None, **kwargs: Any) -> None:
        self._message_spec = None if key is None and error is None else (key, tone, error, kwargs)
        self._render_message()

    def _render_message(self) -> None:
        spec = getattr(self, "_message_spec", None)
        if spec is None:
            self.message.clear_message()
            return
        key, tone, error, kwargs = spec
        text = self.tr_.error_text(error) if error is not None else self.tr_(key, **kwargs)
        self.message.show_message(text, tone)

    def _render_evidence_label(self) -> None:
        spec = getattr(self, "_evidence_spec", None)
        self.evidence_label.setText(self.tr_(spec[0], **spec[1]) if spec else "")

    # -- evidence -------------------------------------------------------------------
    def show_evidence(self, evidence: model.Evidence, target_label: str) -> bool:
        t = self.tr_
        located = self.source_view.highlight(evidence.span) if evidence.located else False
        if located:
            self._evidence_spec = ("org.note.selected", {"quote": evidence.span.quote})
        else:
            self.source_view.highlight(None)
            self._evidence_spec = ("org.note.not_located", {})
        self._render_evidence_label()
        self.discussion_target = ("attribute_or_field", target_label)
        self._update_discussion_target()
        return located

    def _on_source_selection(self, span: textspan.Span | None) -> None:
        if span is not None and span.quote.strip():
            self.discussion_target = ("source_evidence", span.quote)
            self._update_discussion_target()

    def _select_card(self, card: SuggestionCard) -> None:
        if self.selected_card is not None and self.selected_card is not card:
            self.selected_card.set_selected(False)
        self.selected_card = card
        card.set_selected(True)
        self.technical.emit({"suggestion": next((g for g in ((self.review or {}).get("batch") or {})
                                                .get("groups") or () if g.get("group_id")
                                                == card.card.group_id), None)})

    # -- acknowledgements survive re-rendering (e.g. language switch), not a new revision
    def _ack_scope(self, group_id: str) -> tuple:
        batch = (self.review or {}).get("batch") or {}
        return (batch.get("proposal_id"), batch.get("proposal_revision"), group_id)

    def acks_for(self, group_id: str) -> set:
        return self._acks.get(self._ack_scope(group_id), set())

    def set_ack(self, group_id: str, code: str, path: str, on: bool) -> None:
        acks = self._acks.setdefault(self._ack_scope(group_id), set())
        if on:
            acks.add((code, path))
        else:
            acks.discard((code, path))

    # -- actions --------------------------------------------------------------------
    def card_action(self, card: SuggestionCard, action: str) -> None:
        t = self.tr_
        gid = card.card.group_id
        title = card.title()
        self._say(None)
        if action == "confirm":
            self._call("approve_group", gid, card.acknowledged())
        elif action == "later":
            self._call("defer_group", gid)
        elif action == "reject":
            reason = self.reason_dialog(self, t("dlg.reject.title"), t("dlg.reject.prompt", title=title))
            if reason is None:
                return
            if not reason.strip():
                self._say("dlg.reason.required", "warning")
                return
            self._call("reject_group", gid, reason.strip())
        elif action == "reopen":
            reason = self.reason_dialog(self, t("dlg.reopen.title"), t("dlg.reopen.prompt", title=title))
            if reason is None:
                return
            if not reason.strip():
                self._say("dlg.reason.required", "warning")
                return
            self._call("reopen_group", gid, reason.strip())
        elif action == "add":
            if not self.confirm_dialog(self, t("dlg.add.title"), t("dlg.add.prompt", title=title),
                                       t("dlg.add.confirm")):
                return
            operation_id = f"ui-admit-{uuid.uuid4().hex}"

            def task(service, g=gid, op=operation_id):
                # Recover the stored confirmation for this exact selection (read only),
                # then perform the one explicit admission the user asked for.
                service.recover_approval(g)
                return service.admit_group(g, operation_id=op)
            self._submit_write(task, "Add to library")
        elif action == "edit_summary":
            text = self.reason_dialog(self, t("dlg.rename.title"), t("dlg.rename.prompt"))
            if text is None:
                return
            try:
                new_group = model.build_summary_edit(self.group_payload(gid), text)
            except model.EditError as exc:
                self._say(exc.key, "warning")
                return
            self.submit_edit(gid, new_group)
        elif action == "edit_fields":
            self.open_edit(card)

    def open_edit(self, card: SuggestionCard) -> EditDialog:
        if self.edit_dialog is not None:
            self.edit_dialog.close()
        cancelled = model.confirmations_cancelled_by_edit(self.card_views)
        self.edit_dialog = EditDialog(self, card.card, cancelled)
        self.edit_dialog.show()
        return self.edit_dialog

    def submit_edit(self, group_id: str, new_group: dict) -> bool:
        return self._call("edit_group", group_id, new_group)

    def _call(self, method: str, *args: Any) -> bool:
        token = self.bridge.call(method, *args)
        if token is None:
            self._say("status.busy_channel", "warning")
            return False
        self._render_busy()
        return True

    def _submit_write(self, fn: Callable, label: str) -> bool:
        token = self.bridge.submit("review", fn, label=label)
        if token is None:
            self._say("status.busy_channel", "warning")
            return False
        self._render_busy()
        return True

    def _render_busy(self) -> None:
        busy = self._busy()
        for card in self.cards:
            for name, button in card.buttons.items():
                if name != "discuss":
                    button.setEnabled(False if busy else button.isEnabled())
        if busy:
            self.statusMessage.emit(self.tr_("status.working"))

    def refresh_review(self) -> None:
        if self.review:
            rid = (self.review.get("batch") or {}).get("request_id")
            if rid:
                self.open_request(rid)

    # -- discussion (session-only, simulated) -----------------------------------------
    def discuss_card(self, card: SuggestionCard) -> None:
        self._select_card(card)
        self.discussion_target = ("group", card.title())
        self._update_discussion_target()
        self.tabs.setCurrentIndex(1)
        self.disc_input.setFocus()

    def _target_text(self) -> str:
        t = self.tr_
        kind, ref = self.discussion_target
        key = {"proposal": "disc.target.proposal", "group": "disc.target.group",
               "attribute_or_field": "disc.target.field", "relation": "disc.target.relation",
               "source_evidence": "disc.target.source"}.get(kind, "disc.target.proposal")
        return t(key, ref=ref)

    def _update_discussion_target(self) -> None:
        self.disc_target.setText(f"{self.tr_('disc.target')}: {self._target_text()}")

    def _add_comment(self) -> None:
        t = self.tr_
        text = self.disc_input.toPlainText().strip()
        if not text:
            return
        if self.review is None:
            self.statusMessage.emit(t("disc.need_review"))
            return
        kind, ref = self.discussion_target
        if self.bridge.call("add_feedback", kind, ref, text) is not None:
            self.disc_input.clear()

    def _simulate(self) -> None:
        if not (self.feedback.get("comments")):
            return
        self.bridge.call("simulate_feedback")

    def on_feedback_result(self, result: Any) -> None:
        if result.snapshot:
            self.feedback = result.snapshot.get("feedback") or {}
        if not result.ok:
            self.statusMessage.emit(self.tr_.error_text(result.error))
        self._render_discussion()

    def _render_discussion(self) -> None:
        t = self.tr_
        comments = self.feedback.get("comments") or []
        responses = self.feedback.get("responses") or []
        parts = []
        if not comments and not responses:
            parts.append(f"<p><i>{html.escape(t('disc.empty'))}</i></p>")
        kind_labels = {"proposal": t("disc.target.proposal"), "group": t("org.tab.suggestions"),
                       "attribute_or_field": t("edit.field.value"), "relation": t("card.links"),
                       "source_evidence": t("org.note.title"), "entity_or_operation": t("card.untitled")}
        for c in comments:
            target = c.get("target_reference") or kind_labels.get(c.get("target_kind"), "")
            parts.append("<p><b>" + html.escape(t("disc.comment", target=target)) + "</b><br>"
                         + html.escape(c.get("text") or "").replace("\n", "<br>") + "</p>")
        for r in responses:
            ctx = dict(r.get("context") or {})
            ctx["kind"] = kind_labels.get(ctx.get("target_kind"), ctx.get("target_kind") or "")
            title = t.common(r.get("title_key") or "", default=r.get("title") or "") \
                if r.get("title_key") else (r.get("title") or "")
            body = t.common(r.get("text_key"), **ctx) if r.get("text_key") else (r.get("text") or "")
            parts.append("<p style='background:#fcefd7;padding:6px'><b>"
                         + html.escape(t("disc.reply", title=title)) + "</b><br>"
                         + html.escape(body) + "<br><i>" + html.escape(t("disc.not_applied"))
                         + "</i></p>")
        self.disc_history.setHtml("".join(parts))
        self.disc_sim.setEnabled(bool(comments))
        self.disc_clear.setEnabled(bool(comments))
        self._update_discussion_target()
