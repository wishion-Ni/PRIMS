"""Bounded Tk/ttk researcher workspace (WP06, R1-U1-A01 / RP01).

This is intentionally a validation interface, not a polished production GUI.
All stateful service operations go through WorkspaceController; this module
never imports a store, SQLite, a service/request module or a test package.
The visible interface is bilingual (Simplified Chinese / English) via the
toolkit-neutral resource dictionary in ``prims.ui.common.i18n``.
"""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

from prims.ui.common.feedback import TARGET_KINDS
from prims.ui.common.i18n import DEFAULT_LOCALE, LOCALE_LABELS, Localizer, normalize_locale
from prims.ui.common.presentation import (
    ReviewPresentation,
    discovery_prior_revisions,
    discovery_request_details,
    discovery_request_state,
    discovery_source_category,
    discovery_source_organization,
    discovery_source_organization_for_view,
    discovery_source_title,
    library_coverage_text,
    local_time_with_offset,
    record_detail_text,
    relation_detail_text,
    review_code_label,
    source_detail_text,
)

_RESULT_LABEL_KEYS = {
    "Open workspace": "operation.open_workspace",
    "Save note": "operation.save_note",
    "Refresh notes": "operation.refresh_notes",
    "Load more notes": "operation.load_more_notes",
    "Search notes": "operation.search_notes",
    "Open source": "operation.open_source",
    "Refresh workspace discovery": "operation.refresh_discovery",
    "Load more workspace notes": "operation.load_more_sources",
    "Open workspace source": "operation.open_workspace_source",
    "Load more source requests": "operation.load_more_requests",
    "Request or resume synthetic proposal": "operation.request_or_resume",
    "Recover approval": "operation.recover_approval",
    "Request synthetic fixture proposal": "operation.request_fixture",
    "Open review": "operation.open_review",
    "Refresh review": "operation.refresh_review",
    "Approve group": "operation.approve",
    "Defer group": "operation.defer",
    "Reject group": "operation.reject",
    "Reopen group": "operation.reopen",
    "Edit group": "operation.edit",
    "Admit group": "operation.admit",
    "Search candidates": "operation.search_candidates",
    "Open record": "operation.open_record",
    "Open relation": "operation.open_relation",
    "Add feedback comment": "operation.add_feedback",
    "Clear feedback": "operation.clear_feedback",
    "Simulate feedback": "operation.simulate_feedback",
}


class TkWorkspaceApp:
    def __init__(self, controller: Any, *, root: tk.Tk | None = None,
                 title: str | None = None, locale: str = DEFAULT_LOCALE) -> None:
        self.controller = controller
        self.locale = normalize_locale(locale)
        self.localizer = Localizer(self.locale)
        self._owns_root = root is None
        self.root = root if root is not None else tk.Tk()
        self.root.title(title or self.localizer.t("app.title"))
        if self._owns_root:
            self.root.geometry("1400x950")
            self.root.minsize(1200, 760)
        self._buttons: list[ttk.Button] = []
        self._scenario_ids: list[str] = []
        self._scenario_display: dict[str, str] = {}
        self._source_items: dict[str, dict] = {}
        self._inbox_nodes: dict[str, dict] = {}
        self._inbox_selection_key: tuple | None = None
        self._last_inbox_activated_key: tuple | None = None
        self._note_selection_key: tuple | None = None
        self._candidate_items: dict[str, dict] = {}
        self._item_rows: dict[str, dict] = {}
        self._current_group_id: str | None = None
        self._review_editor_key: tuple | None = None
        self._last_source_key: tuple | None = None
        self._ack_vars: list[tk.BooleanVar] = []
        self._ack_codes: list[dict] = []
        self._snapshot: dict | None = None
        self._closed = False
        self._last_feedback_submitted: str | None = None
        self._pump_scheduled = False
        self._advanced_visible = False
        self._stream_advanced_visible = False
        self._explore_advanced_visible = False
        self._selected_item_meta: dict | None = None
        self._selected_operation_index: int | None = None
        self._known_items: dict[str, tuple[str, str]] = {}
        self._configure_fonts()
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(40, self._pump)
        self._pump_scheduled = True

    # -- construction -------------------------------------------------------------
    def _configure_fonts(self) -> None:
        try:
            families = set(tkfont.families(self.root))
            chosen = "Microsoft YaHei UI" if "Microsoft YaHei UI" in families else None
            if chosen:
                for name in ("TkDefaultFont", "TkTextFont"):
                    tkfont.nametofont(name, root=self.root).configure(family=chosen, size=10)
        except Exception:
            pass

    def _button(self, parent, text: str, command) -> ttk.Button:
        button = ttk.Button(parent, text=text, command=command)
        self._buttons.append(button)
        return button

    def _scroll_text(self, parent, *, height: int = 8, readonly: bool = False) -> tk.Text:
        frame = ttk.Frame(parent)
        text = tk.Text(frame, height=height, wrap="word", undo=not readonly)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        text._frame = frame  # type: ignore[attr-defined]
        if readonly:
            text.configure(state="disabled")
        return text

    def _set_text(self, widget: tk.Text, value: str) -> None:
        was = widget.cget("state")
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state=was)

    def _get_text(self, widget: tk.Text) -> str:
        return widget.get("1.0", "end-1c")

    def _build_ui(self) -> None:
        loc = self.localizer
        top = ttk.Frame(self.root, padding=(8, 6))
        top.pack(fill="x")
        self.mode_label = tk.Label(top, text=loc.t("app.banner.synthetic"),
                                   font=("Segoe UI", 11, "bold"), fg="#7a1f1f")
        self.mode_label.pack(anchor="w")
        self.store_label = tk.Label(top, text=loc.t("status.opening"), anchor="w", justify="left")
        self.store_label.pack(fill="x")
        lang_row = ttk.Frame(top)
        lang_row.pack(fill="x", pady=(2, 0))
        ttk.Label(lang_row, text=loc.t("app.language")).pack(side="left")
        self.language_combo = ttk.Combobox(
            lang_row, state="readonly", width=12,
            values=[LOCALE_LABELS["en"], LOCALE_LABELS["zh-Hans"]])
        self.language_combo.set(LOCALE_LABELS[self.locale])
        self.language_combo.pack(side="left", padx=4)
        self.language_combo.bind("<<ComboboxSelected>>", self._on_language_selected)
        ttk.Label(lang_row, text=loc.t("app.language.help"), foreground="#555555").pack(
            side="left", padx=(6, 0))
        self.limitations_label = tk.Label(
            top, text=loc.t("app.banner.limitations"), anchor="w", justify="left",
            wraplength=1320, fg="#555555")
        self.limitations_label.pack(fill="x")
        busy_row = ttk.Frame(top)
        busy_row.pack(fill="x", pady=(2, 0))
        self.busy_label = ttk.Label(busy_row, text=loc.t("app.busy.idle"))
        self.busy_label.pack(side="left")
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._build_stream_tab()
        self._build_review_tab()
        self._build_explore_tab()
        status_frame = ttk.Frame(self.root, padding=(8, 4))
        status_frame.pack(fill="x")
        self.status_label = tk.Label(status_frame, text="", anchor="w", justify="left",
                                     wraplength=1320, fg="#333333")
        self.status_label.pack(fill="x")

    # -- Stream -------------------------------------------------------------------
    def _build_stream_tab(self) -> None:
        loc = self.localizer
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text=loc.t("nav.notes"))
        ttk.Label(tab, text=loc.t("nav.notes.help"), anchor="w", justify="left",
                  wraplength=1300).pack(fill="x", pady=(0, 4))
        editor_frame = ttk.LabelFrame(tab, text=loc.t("stream.editor.title"))
        editor_frame.pack(fill="x", pady=(0, 6))
        self.note_text = self._scroll_text(editor_frame, height=9)
        self.note_text._frame.pack(fill="both", expand=True, padx=4, pady=4)
        row = ttk.Frame(editor_frame)
        row.pack(fill="x", padx=4, pady=(0, 4))
        self.save_note_button = self._button(row, loc.t("stream.save"), self._on_save_note)
        self.save_note_button.pack(side="left")
        self.capture_status_var = tk.StringVar(value=loc.t("stream.capture.none"))
        ttk.Label(row, textvariable=self.capture_status_var).pack(side="left", padx=(10, 0))

        source_frame = ttk.LabelFrame(tab, text=loc.t("stream.sources.title"))
        source_frame.pack(fill="both", expand=True)
        search_row = ttk.Frame(source_frame)
        search_row.pack(fill="x", padx=4, pady=4)
        ttk.Label(search_row, text=loc.t("stream.search.label")).pack(side="left")
        self.source_query = ttk.Entry(search_row, width=40)
        self.source_query.pack(side="left", padx=4)
        self.search_button = self._button(search_row, loc.t("stream.search.button"),
                                          self._on_search_sources)
        self.search_button.pack(side="left")
        self.refresh_notes_button = self._button(
            search_row, loc.t("stream.refresh"), self._on_refresh_sources)
        self.refresh_notes_button.pack(side="left", padx=4)
        self.load_more_button = self._button(
            search_row, loc.t("stream.load_more"), self._on_load_more_sources)
        self.load_more_button.pack(side="left")
        self.search_info = tk.Label(source_frame, text="", anchor="w", justify="left",
                                    wraplength=1300)
        self.search_info.pack(fill="x", padx=4)
        self.stream_advanced_var = tk.BooleanVar(value=self._stream_advanced_visible)
        self.stream_advanced_check = ttk.Checkbutton(
            source_frame, text=loc.t("stream.advanced.toggle"),
            variable=self.stream_advanced_var, command=self._toggle_stream_advanced)
        self.stream_advanced_check.pack(anchor="w", padx=4, pady=(2, 0))

        paned = ttk.PanedWindow(source_frame, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=4, pady=4)
        tree_frame = ttk.Frame(paned)
        self.source_tree = ttk.Treeview(
            tree_frame, columns=("note", "organization", "recorded"), show="headings", height=8)
        for col, label, width in (
                ("note", loc.t("notes.col.note"), 380),
                ("organization", loc.t("notes.col.organization"), 260),
                ("recorded", loc.t("notes.col.recorded"), 190)):
            self.source_tree.heading(col, text=label)
            self.source_tree.column(col, width=width, anchor="w")
        source_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.source_tree.yview)
        self.source_tree.configure(yscrollcommand=source_scroll.set)
        self.source_tree.pack(side="left", fill="both", expand=True)
        source_scroll.pack(side="right", fill="y")
        self.source_tree.bind("<<TreeviewSelect>>", self._on_source_tree_select)
        paned.add(tree_frame, weight=1)

        detail_frame = ttk.Frame(paned)
        rev_row = ttk.Frame(detail_frame)
        rev_row.pack(fill="x")
        self.previous_source_button = self._button(
            rev_row, loc.t("stream.source.previous"), self._on_previous_source)
        self.previous_source_button.pack(side="left")
        self.current_source_button = self._button(
            rev_row, loc.t("stream.source.open_current"), self._on_current_source)
        self.current_source_button.pack(side="left", padx=4)
        self.open_note_work_button = self._button(
            rev_row, loc.t("notes.open_organizing"), self._on_open_note_work)
        self.open_note_work_button.pack(side="left", padx=4)
        self.source_detail = self._scroll_text(detail_frame, height=11, readonly=True)
        self.source_detail._frame.pack(fill="both", expand=True, pady=(4, 0))
        paned.add(detail_frame, weight=2)

        self.stream_advanced_frame = ttk.LabelFrame(
            source_frame, text=loc.t("stream.advanced.title"))
        self._build_stream_advanced(self.stream_advanced_frame)
        if self._stream_advanced_visible:
            self.stream_advanced_frame.pack(fill="x", padx=4, pady=(0, 4))

    def _build_stream_advanced(self, parent) -> None:
        loc = self.localizer
        row = ttk.Frame(parent)
        row.pack(fill="x", padx=4, pady=2)
        ttk.Label(row, text=loc.t("library.advanced.source_id")).pack(side="left")
        self.source_id_entry = ttk.Entry(row, width=34)
        self.source_id_entry.pack(side="left", padx=(2, 6))
        ttk.Label(row, text=loc.t("library.advanced.revision")).pack(side="left")
        self.source_rev_entry = ttk.Entry(row, width=6)
        self.source_rev_entry.pack(side="left", padx=(2, 6))
        self.open_source_button = self._button(row, loc.t("operation.open_source"),
                                               self._on_open_source)
        self.open_source_button.pack(side="left")
        self.stream_advanced_detail = self._scroll_text(parent, height=6, readonly=True)
        self.stream_advanced_detail._frame.pack(fill="both", expand=True, padx=4, pady=2)

    # -- Review -------------------------------------------------------------------
    def _build_review_tab(self) -> None:
        loc = self.localizer
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text=loc.t("nav.review"))
        ttk.Label(tab, text=loc.t("nav.review.help"), anchor="w", justify="left",
                  wraplength=1300).pack(fill="x", pady=(0, 3))
        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.refresh_review_button = self._button(
            top, loc.t("review.refresh"), self._on_refresh_review)
        self.refresh_review_button.pack(side="left")
        inbox = ttk.LabelFrame(tab, text=loc.t("review.inbox.heading"))
        inbox.pack(fill="x", pady=(3, 4))
        ttk.Label(inbox, text=loc.t("inbox.help"), anchor="w", justify="left",
                  wraplength=1300, foreground="#555555").pack(fill="x", padx=4, pady=(2, 1))
        inbox_controls = ttk.Frame(inbox)
        inbox_controls.pack(fill="x", padx=4, pady=2)
        self.refresh_inbox_button = self._button(
            inbox_controls, loc.t("inbox.refresh"), self._on_refresh_inbox)
        self.refresh_inbox_button.pack(side="left")
        self.load_more_inbox_button = self._button(
            inbox_controls, loc.t("inbox.load_more_sources"), self._on_load_more_inbox_sources)
        self.load_more_inbox_button.pack(side="left", padx=4)
        self.load_more_requests_button = self._button(
            inbox_controls, loc.t("inbox.load_more_requests"), self._on_load_more_inbox_requests)
        self.load_more_requests_button.pack(side="left")
        self.inbox_status_label = tk.Label(inbox, text="", anchor="w", justify="left",
                                           wraplength=1300, fg="#555555")
        self.inbox_status_label.pack(fill="x", padx=4)
        inbox_tree_frame = ttk.Frame(inbox)
        inbox_tree_frame.pack(fill="x", padx=4, pady=(2, 3))
        self.inbox_tree = ttk.Treeview(
            inbox_tree_frame, columns=("work", "state", "recorded"),
            show="headings", height=6)
        for col, label, width in (
                ("work", loc.t("inbox.col.work"), 480),
                ("state", loc.t("inbox.col.state"), 260),
                ("recorded", loc.t("inbox.col.recorded"), 280)):
            self.inbox_tree.heading(col, text=label)
            self.inbox_tree.column(col, width=width, anchor="w")
        inbox_scroll = ttk.Scrollbar(inbox_tree_frame, orient="vertical",
                                     command=self.inbox_tree.yview)
        self.inbox_tree.configure(yscrollcommand=inbox_scroll.set)
        self.inbox_tree.pack(side="left", fill="both", expand=True)
        inbox_scroll.pack(side="right", fill="y")
        self.inbox_tree.bind("<<TreeviewSelect>>", self._on_inbox_select)
        self.proposal_info_label = tk.Label(tab, text=loc.t("review.no_review"), anchor="w",
                                            justify="left", wraplength=1300)
        self.proposal_info_label.pack(fill="x", pady=(3, 2))

        scenario = ttk.LabelFrame(tab, text=loc.t("review.scenario.title"))
        scenario.pack(fill="x", pady=(0, 4))
        srow = ttk.Frame(scenario)
        srow.pack(fill="x", padx=4, pady=3)
        ttk.Label(srow, text=loc.t("review.scenario.label")).pack(side="left")
        self.scenario_combo = ttk.Combobox(srow, state="readonly", width=55)
        self.scenario_combo.pack(side="left", padx=4)
        self.scenario_combo.bind("<<ComboboxSelected>>", lambda _e: self._render_scenario_description())
        self.capture_scenario_button = self._button(
            srow, loc.t("review.scenario.capture"), self._on_capture_scenario)
        self.capture_scenario_button.pack(side="left", padx=4)
        self.request_fixture_button = self._button(
            srow, loc.t("review.scenario.request_or_resume"), self._on_request_fixture)
        self.request_fixture_button.pack(side="left")
        self.scenario_desc_label = tk.Label(scenario, text="", anchor="w", justify="left",
                                            wraplength=1300)
        self.scenario_desc_label.pack(fill="x", padx=4, pady=(0, 3))

        self.review_inner = ttk.Notebook(tab)
        self.review_inner.pack(fill="both", expand=True)
        details = ttk.Frame(self.review_inner, padding=4)
        self.review_inner.add(details, text=loc.t("review.inner.details"))
        self._build_review_details(details)
        feedback = ttk.Frame(self.review_inner, padding=4)
        self.review_inner.add(feedback, text=loc.t("review.inner.feedback"))
        self._build_feedback(feedback)

    def _build_review_details(self, parent) -> None:
        loc = self.localizer
        paned = ttk.PanedWindow(parent, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned)
        ttk.Label(left, text=loc.t("review.groups.heading")).pack(anchor="w")
        self.group_tree = ttk.Treeview(
            left, columns=("group", "state", "notes"), show="headings", height=6)
        for col, label, width in (
                ("group", loc.t("review.groups.col.group"), 220),
                ("state", loc.t("review.groups.col.state"), 130),
                ("notes", loc.t("review.groups.col.notes"), 180)):
            self.group_tree.heading(col, text=label)
            self.group_tree.column(col, width=width, anchor="w")
        self.group_tree.pack(fill="both", expand=True, pady=(2, 4))
        self.group_tree.bind("<<TreeviewSelect>>", self._on_group_tree_select)
        ttk.Label(left, text=loc.t("review.items.heading")).pack(anchor="w", pady=(4, 0))
        self.item_tree = ttk.Treeview(
            left, columns=("item", "kind", "detail"), show="headings", height=10)
        for col, label, width in (
                ("item", loc.t("review.items.col.item"), 190),
                ("kind", loc.t("review.items.col.kind"), 90),
                ("detail", loc.t("review.items.col.detail"), 260)):
            self.item_tree.heading(col, text=label)
            self.item_tree.column(col, width=width, anchor="w")
        self.item_tree.pack(fill="both", expand=True, pady=(2, 0))
        self.item_tree.bind("<<TreeviewSelect>>", self._on_item_select)
        paned.add(left, weight=1)

        right = ttk.Frame(paned)
        self.review_detail = self._scroll_text(right, height=9, readonly=True)
        self.review_detail._frame.pack(fill="both", expand=True)
        ttk.Label(right, text=loc.t("review.action.guidance"), anchor="w", justify="left",
                  wraplength=780, foreground="#555555").pack(fill="x", pady=(3, 2))
        ack_frame = ttk.LabelFrame(right, text=loc.t("review.ack.title"))
        ack_frame.pack(fill="x", pady=(2, 2))
        self.ack_frame = ttk.Frame(ack_frame)
        self.ack_frame.pack(fill="x", padx=4, pady=2)
        self.ack_label = ttk.Label(self.ack_frame, text=loc.t("review.ack.none"))
        self.ack_label.pack(anchor="w")
        action_row = ttk.Frame(right)
        action_row.pack(fill="x", pady=2)
        self.approve_button = self._button(
            action_row, loc.t("review.button.confirm"), self._on_approve)
        self.approve_button.pack(side="left")
        self.defer_button = self._button(
            action_row, loc.t("review.button.defer"), self._on_defer)
        self.defer_button.pack(side="left", padx=4)
        self.reject_button = self._button(
            action_row, loc.t("review.button.reject"), self._on_reject)
        self.reject_button.pack(side="left")
        self.reopen_button = self._button(
            action_row, loc.t("review.button.reopen"), self._on_reopen)
        self.reopen_button.pack(side="left", padx=4)
        self.admit_button = self._button(
            action_row, loc.t("review.button.admit"), self._on_admit)
        self.admit_button.pack(side="left")
        self.recover_approval_button = self._button(
            action_row, loc.t("review.recover.label"), self._on_recover_approval)
        self.recover_approval_button.pack(side="left", padx=4)
        ttk.Label(action_row, text=loc.t("review.reason.label")).pack(side="left", padx=(8, 2))
        self.review_reason = ttk.Entry(action_row, width=30)
        self.review_reason.pack(side="left")

        edit = ttk.LabelFrame(right, text=loc.t("review.edit.title"))
        edit.pack(fill="x", pady=(2, 0))
        summary_row = ttk.Frame(edit)
        summary_row.pack(fill="x", padx=4, pady=2)
        ttk.Label(summary_row, text=loc.t("review.edit.summary.label")).pack(side="left")
        self.edit_summary = ttk.Entry(summary_row, width=60)
        self.edit_summary.pack(side="left", padx=4)
        self.apply_summary_button = self._button(
            summary_row, loc.t("review.edit.summary.button"), self._on_apply_summary_edit)
        self.apply_summary_button.pack(side="left")
        label_row = ttk.Frame(edit)
        label_row.pack(fill="x", padx=4, pady=2)
        ttk.Label(label_row, text=loc.t("review.edit.label.label")).pack(side="left")
        self.edit_entity_label = ttk.Entry(label_row, width=42)
        self.edit_entity_label.pack(side="left", padx=4)
        self.apply_entity_label_button = self._button(
            label_row, loc.t("review.edit.label.button"), self._on_apply_label_edit)
        self.apply_entity_label_button.pack(side="left")
        ttk.Label(edit, text=loc.t("review.edit.label.help"), anchor="w", foreground="#555555").pack(
            fill="x", padx=4, pady=(0, 2))
        self.advanced_var = tk.BooleanVar(value=self._advanced_visible)
        self.advanced_check = ttk.Checkbutton(
            edit, text=loc.t("review.edit.advanced.toggle"),
            variable=self.advanced_var, command=self._toggle_advanced)
        self.advanced_check.pack(anchor="w", padx=4, pady=(0, 2))
        self.advanced_frame = ttk.Frame(edit)
        self._build_review_advanced(self.advanced_frame)
        if self._advanced_visible:
            self.advanced_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        paned.add(right, weight=2)

    def _build_review_advanced(self, parent) -> None:
        loc = self.localizer
        ttk.Label(parent, text=loc.t("review.edit.advanced.heading"),
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(2, 1))
        request_row = ttk.Frame(parent)
        request_row.pack(fill="x", pady=2)
        ttk.Label(request_row, text=loc.t("review.request.id")).pack(side="left")
        self.request_id_entry = ttk.Entry(request_row, width=38)
        self.request_id_entry.pack(side="left", padx=4)
        self.open_review_button = self._button(
            request_row, loc.t("review.open_request"), self._on_open_review)
        self.open_review_button.pack(side="left")
        ttk.Label(parent, text=loc.t("review.edit.advanced.detail")).pack(anchor="w", pady=(2, 0))
        self.review_advanced_detail = self._scroll_text(parent, height=6, readonly=True)
        self.review_advanced_detail._frame.pack(fill="both", expand=True, pady=2)
        ttk.Label(parent, text=loc.t("review.edit.json.label")).pack(anchor="w", pady=(2, 0))
        self.group_json_editor = self._scroll_text(parent, height=7)
        self.group_json_editor._frame.pack(fill="both", expand=True, pady=2)
        json_row = ttk.Frame(parent)
        json_row.pack(fill="x", pady=(0, 3))
        self.apply_json_button = self._button(
            json_row, loc.t("review.edit.json.button"), self._on_apply_json_edit)
        self.apply_json_button.pack(side="left")
        self.reload_json_button = self._button(
            json_row, loc.t("review.edit.json.reload"), self._on_reload_json)
        self.reload_json_button.pack(side="left", padx=4)

    def _build_feedback(self, parent) -> None:
        loc = self.localizer
        note = tk.Label(
            parent, text=loc.t("review.feedback.help"), anchor="w", justify="left",
            wraplength=1300, fg="#7a1f1f")
        note.pack(fill="x")
        target_row = ttk.Frame(parent)
        target_row.pack(fill="x", pady=3)
        ttk.Label(target_row, text=loc.t("review.feedback.target.label")).pack(side="left")
        self.feedback_target_combo = ttk.Combobox(
            target_row, state="readonly", width=30,
            values=[loc.t(f"target.{k}") for k in TARGET_KINDS])
        self.feedback_target_combo.current(0)
        self.feedback_target_combo.pack(side="left", padx=4)
        ttk.Label(target_row, text=loc.t("review.feedback.target.ref.label")).pack(
            side="left", padx=(4, 0))
        self.feedback_target_ref = ttk.Entry(target_row, width=44)
        self.feedback_target_ref.pack(side="left", padx=4)
        comment_frame = ttk.Frame(parent)
        comment_frame.pack(fill="x", pady=3)
        ttk.Label(comment_frame, text=loc.t("review.feedback.comment.label")).pack(anchor="w")
        self.feedback_text = self._scroll_text(comment_frame, height=3)
        self.feedback_text._frame.pack(side="left", fill="both", expand=True)
        buttons = ttk.Frame(comment_frame)
        buttons.pack(side="left", padx=(4, 0), fill="y")
        self.add_comment_button = self._button(
            buttons, loc.t("review.feedback.add"), self._on_add_comment)
        self.add_comment_button.pack(fill="x")
        self.simulate_feedback_button = self._button(
            buttons, loc.t("review.feedback.simulate"), self._on_simulate_feedback)
        self.simulate_feedback_button.pack(fill="x", pady=(4, 0))
        lists = ttk.PanedWindow(parent, orient="horizontal")
        lists.pack(fill="both", expand=True, pady=(3, 0))
        comments_frame = ttk.LabelFrame(lists, text=loc.t("review.feedback.comments.title"))
        self.feedback_comments = self._scroll_text(comments_frame, height=10, readonly=True)
        self.feedback_comments._frame.pack(fill="both", expand=True)
        lists.add(comments_frame, weight=1)
        responses_frame = ttk.LabelFrame(lists, text=loc.t("review.feedback.responses.title"))
        self.feedback_transcript = self._scroll_text(responses_frame, height=10, readonly=True)
        self.feedback_transcript._frame.pack(fill="both", expand=True)
        lists.add(responses_frame, weight=2)

    # -- Explore ------------------------------------------------------------------
    def _build_explore_tab(self) -> None:
        loc = self.localizer
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text=loc.t("nav.library"))
        ttk.Label(tab, text=loc.t("nav.library.help"), anchor="w", justify="left",
                  wraplength=1300).pack(fill="x", pady=(0, 4))
        candidate = ttk.LabelFrame(tab, text=loc.t("library.search.title"))
        candidate.pack(fill="x", pady=(0, 4))
        c_row = ttk.Frame(candidate)
        c_row.pack(fill="x", padx=4, pady=3)
        ttk.Label(c_row, text=loc.t("library.search.mention")).pack(side="left")
        self.candidate_mention = ttk.Entry(c_row, width=34)
        self.candidate_mention.pack(side="left", padx=4)
        self.find_candidates_button = self._button(
            c_row, loc.t("library.search.button"), self._on_find_candidates)
        self.find_candidates_button.pack(side="left")
        self.candidate_coverage = tk.Label(candidate, text=loc.t("library.search.coverage_unknown"),
                                           anchor="w", justify="left", wraplength=1300)
        self.candidate_coverage.pack(fill="x", padx=4)
        ttk.Label(candidate, text=loc.t("library.search.limits"), anchor="w",
                  foreground="#555555").pack(fill="x", padx=4)
        self.candidate_tree = ttk.Treeview(
            candidate, columns=("label", "type", "basis"), show="headings", height=4)
        for col, label, width in (
                ("label", loc.t("library.candidates.name"), 360),
                ("type", loc.t("library.candidates.type"), 180),
                ("basis", loc.t("library.candidates.match"), 180)):
            self.candidate_tree.heading(col, text=label)
            self.candidate_tree.column(col, width=width, anchor="w")
        self.candidate_tree.pack(fill="x", padx=4, pady=(0, 4))
        self.candidate_tree.bind("<<TreeviewSelect>>", self._on_candidate_select)

        known = ttk.LabelFrame(tab, text=loc.t("library.known.title"))
        known.pack(fill="x", pady=(0, 4))
        self.known_items_tree = ttk.Treeview(
            known, columns=("item", "kind", "details"), show="headings", height=3)
        for col, label, width in (
                ("item", loc.t("review.items.col.item"), 360),
                ("kind", loc.t("review.items.col.kind"), 100),
                ("details", loc.t("review.items.col.detail"), 520)):
            self.known_items_tree.heading(col, text=label)
            self.known_items_tree.column(col, width=width, anchor="w")
        self.known_items_tree.pack(fill="x", padx=4, pady=3)
        self.known_items_tree.bind("<<TreeviewSelect>>", self._on_known_item_select)

        paned = ttk.PanedWindow(tab, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned)
        ttk.Label(left, text=loc.t("library.record.title")).pack(anchor="w")
        self.record_revisions_tree = ttk.Treeview(
            left, columns=("rev", "kind", "label"), show="headings", height=3)
        for col, label, width in (
                ("rev", loc.t("library.record.col.revision"), 60),
                ("kind", loc.t("library.record.col.kind"), 150),
                ("label", loc.t("library.record.col.label"), 260)):
            self.record_revisions_tree.heading(col, text=label)
            self.record_revisions_tree.column(col, width=width, anchor="w")
        self.record_revisions_tree.pack(fill="x", pady=(2, 2))
        self.record_revisions_tree.bind("<<TreeviewSelect>>", self._on_record_revision_select)
        self.record_detail = self._scroll_text(left, height=13, readonly=True)
        self.record_detail._frame.pack(fill="both", expand=True, pady=(2, 5))
        ttk.Label(left, text=loc.t("library.relation.title")).pack(anchor="w")
        self.relation_detail = self._scroll_text(left, height=8, readonly=True)
        self.relation_detail._frame.pack(fill="both", expand=True, pady=(2, 0))
        paned.add(left, weight=1)

        right = ttk.Frame(paned)
        ttk.Label(right, text=loc.t("library.source.title")).pack(anchor="w")
        rev_row = ttk.Frame(right)
        rev_row.pack(fill="x")
        self.library_previous_source_button = self._button(
            rev_row, loc.t("stream.source.previous"), self._on_previous_source)
        self.library_previous_source_button.pack(side="left")
        self.library_current_source_button = self._button(
            rev_row, loc.t("stream.source.open_current"), self._on_current_source)
        self.library_current_source_button.pack(side="left", padx=4)
        self.explore_source_detail = self._scroll_text(right, height=20, readonly=True)
        self.explore_source_detail._frame.pack(fill="both", expand=True, pady=(3, 0))
        paned.add(right, weight=1)

        self.explore_advanced_var = tk.BooleanVar(value=self._explore_advanced_visible)
        self.explore_advanced_check = ttk.Checkbutton(
            tab, text=loc.t("library.advanced.toggle"),
            variable=self.explore_advanced_var, command=self._toggle_explore_advanced)
        self.explore_advanced_check.pack(anchor="w", pady=(2, 0))
        self.explore_advanced_frame = ttk.LabelFrame(
            tab, text=loc.t("library.advanced.heading"))
        self._build_explore_advanced(self.explore_advanced_frame)
        if self._explore_advanced_visible:
            self.explore_advanced_frame.pack(fill="x", pady=(0, 2))

    def _build_explore_advanced(self, parent) -> None:
        loc = self.localizer
        row1 = ttk.Frame(parent)
        row1.pack(fill="x", padx=4, pady=2)
        ttk.Label(row1, text=loc.t("library.search.types")).pack(side="left")
        self.candidate_types = ttk.Entry(row1, width=28)
        self.candidate_types.pack(side="left", padx=4)
        row2 = ttk.Frame(parent)
        row2.pack(fill="x", padx=4, pady=2)
        ttk.Label(row2, text=loc.t("library.advanced.record_id")).pack(side="left")
        self.record_id_entry = ttk.Entry(row2, width=36)
        self.record_id_entry.pack(side="left", padx=4)
        self.open_record_button = self._button(
            row2, loc.t("library.advanced.open_record"), self._on_open_record)
        self.open_record_button.pack(side="left")
        ttk.Label(row2, text=loc.t("library.advanced.relation_id")).pack(side="left", padx=(8, 0))
        self.relation_id_entry = ttk.Entry(row2, width=36)
        self.relation_id_entry.pack(side="left", padx=4)
        self.open_relation_button = self._button(
            row2, loc.t("library.advanced.open_relation"), self._on_open_relation)
        self.open_relation_button.pack(side="left")
        row3 = ttk.Frame(parent)
        row3.pack(fill="x", padx=4, pady=2)
        ttk.Label(row3, text=loc.t("library.advanced.source_id")).pack(side="left")
        self.explore_source_id_entry = ttk.Entry(row3, width=36)
        self.explore_source_id_entry.pack(side="left", padx=4)
        ttk.Label(row3, text=loc.t("library.advanced.revision")).pack(side="left")
        self.explore_source_rev_entry = ttk.Entry(row3, width=6)
        self.explore_source_rev_entry.pack(side="left", padx=4)
        self.open_explore_source_button = self._button(
            row3, loc.t("library.advanced.open_source"), self._on_open_explore_source)
        self.open_explore_source_button.pack(side="left")
        self.known_relations_tree = ttk.Treeview(
            parent, columns=("relation", "rel_type"), show="headings", height=2)
        for col, label, width in (
                ("relation", loc.t("library.known.relations"), 360),
                ("rel_type", loc.t("library.candidates.type"), 180)):
            self.known_relations_tree.heading(col, text=label)
            self.known_relations_tree.column(col, width=width, anchor="w")
        self.known_relations_tree.pack(fill="x", padx=4, pady=2)
        self.known_relations_tree.bind("<<TreeviewSelect>>", self._on_known_relation_select)
        self.library_advanced_detail = self._scroll_text(parent, height=6, readonly=True)
        self.library_advanced_detail._frame.pack(fill="both", expand=True, padx=4, pady=2)

    # -- controller polling -------------------------------------------------------
    def _pump(self) -> None:
        if self._closed:
            return
        try:
            results = self.controller.poll()
        except Exception:
            results = []
        for result in results:
            if result.stale:
                self._set_status(self.localizer.t("status.stale"), error=True)
                continue
            if result.error is not None:
                self._set_status(self.localizer.error_message(result.error), error=True)
                if result.error.code in {
                        "UI_HISTORICAL_SOURCE", "UI_SELECTION_STALE",
                        "REV_STALE_GROUP", "GROUP_IDENTITY_MISMATCH"}:
                    review = (self._snapshot or {}).get("review")
                    if isinstance(review, dict):
                        self.controller.refresh_review()
                        self.controller.refresh_workspace_sources()
            elif result.label:
                operation = self.localizer.t(
                    _RESULT_LABEL_KEYS.get(result.label, "operation.open_workspace"),
                    default=result.label)
                self._set_status(self.localizer.t("status.result.completed", operation=operation))
            if result.snapshot:
                self._snapshot = result.snapshot
                self._apply_snapshot(result.snapshot)
                if result.ok and result.channel == "review":
                    self._set_review_action_status(result.snapshot)
            if result.ok and result.channel == "capture":
                self._set_capture_status(result.snapshot)
            if result.ok and result.channel == "feedback" and result.label == "Add feedback comment":
                if self._last_feedback_submitted is not None and \
                        self._get_text(self.feedback_text) == self._last_feedback_submitted:
                    self.feedback_text.delete("1.0", "end")
                self._last_feedback_submitted = None
            if result.ok and result.channel == "record":
                self._populate_source_from_evidence(
                    ((self._snapshot or {}).get("selected_record") or {}).get("evidence") or {})
            if result.ok and result.channel == "relation":
                self._populate_source_from_evidence(
                    ((self._snapshot or {}).get("selected_relation") or {}).get("evidence") or {})
        self._refresh_busy()
        if not self._closed:
            self.root.after(40, self._pump)

    def _set_capture_status(self, snapshot: dict | None) -> None:
        capture = ((snapshot or {}).get("last_capture") or {})
        receipt = capture.get("receipt") or {}
        if not receipt:
            return
        revision = receipt.get("revision")
        current = (snapshot or {}).get("current_source") or {}
        latest = current.get("latest_revision", revision)
        suffix = (self.localizer.t("stream.capture.replayed")
                  if capture.get("replayed") else "")
        self.capture_status_var.set(self.localizer.t(
            "stream.capture.saved", revision=revision, latest=latest, suffix=suffix))

    def _refresh_busy(self) -> None:
        try:
            busy = self.controller.is_busy()
        except Exception:
            busy = False
        self.busy_label.configure(
            text=self.localizer.t("app.busy.working" if busy else "app.busy.idle"))
        for button in self._buttons:
            try:
                button.configure(state="disabled" if busy else "normal")
            except tk.TclError:
                pass
        self._refresh_action_states(busy)

    def _review_mutable(self) -> bool:
        snapshot = self._snapshot
        if not isinstance(snapshot, dict):
            return False
        review = snapshot.get("review")
        if not isinstance(review, dict):
            return False
        if review.get("source_changed") is not False:
            return False
        return self._selected_group() is not None

    def _refresh_action_states(self, busy: bool) -> None:
        try:
            mutable = (not busy) and self._review_mutable()
            for button in (self.approve_button, self.defer_button, self.reject_button,
                           self.reopen_button, self.admit_button,
                           self.apply_summary_button, self.apply_entity_label_button,
                           self.apply_json_button):
                button.configure(state="normal" if mutable else "disabled")
            group = self._selected_group()
            approvals = (self._snapshot or {}).get("approval_ids") or {}
            can_recover = (mutable and isinstance(group, dict)
                           and group.get("group_state") == "approved"
                           and group.get("group_id") not in approvals)
            self.recover_approval_button.configure(
                state="normal" if can_recover else "disabled")
        except tk.TclError:
            pass

    def _set_status(self, message: str, *, error: bool = False) -> None:
        self.status_label.configure(text=message, fg="#9a1b1b" if error else "#333333")

    def _localized_discovery_error(self, error: Any) -> str:
        if not isinstance(error, dict):
            return self.localizer.t("value.not_available")
        code = error.get("code")
        if isinstance(code, str) and self.localizer.has(f"error.{code}"):
            return self.localizer.t(f"error.{code}")
        message = error.get("message")
        return message if isinstance(message, str) and message else \
            self.localizer.t("error.UI_UNEXPECTED")

    def _set_review_action_status(self, snapshot: dict) -> None:
        loc = self.localizer
        action = snapshot.get("last_action") or {}
        kind = action.get("kind")
        result = action.get("result") or {}
        if kind == "approve":
            self._set_status(loc.t("review.action.approve_status",
                                   state=loc.label("state", result.get("group_state"),
                                                   unknown="state.unknown")))
        elif kind == "defer":
            self._set_status(loc.t("review.action.defer_status",
                                   state=loc.label("state", result.get("group_state"),
                                                   unknown="state.unknown")))
        elif kind == "reject":
            self._set_status(loc.t("review.action.reject_status",
                                   state=loc.label("state", result.get("group_state"),
                                                   unknown="state.unknown")))
        elif kind == "reopen":
            self._set_status(loc.t("review.action.reopen_status",
                                   state=loc.label("state", result.get("group_state"),
                                                   unknown="state.unknown"),
                                   generation=result.get("review_generation")))
        elif kind == "edit":
            self._set_status(loc.t("review.action.edit_status",
                                   revision=result.get("proposal_revision"),
                                   invalidated=result.get("invalidated_approvals")))
        elif kind == "admit":
            if result.get("receipt"):
                self._set_status(loc.t("review.action.admit_status"))
            else:
                code = result.get("code")
                self._set_status(
                    loc.t(f"error.{code}", default=loc.t("error.UI_UNEXPECTED")),
                    error=True)
        elif kind == "recover":
            self._set_status(loc.t("review.action.recover_status"))

    # -- locale switching ---------------------------------------------------------
    def _capture_ui_state(self) -> dict:
        state: dict[str, Any] = {}
        for attr in ("note_text", "feedback_text", "group_json_editor"):
            state[attr] = self._get_text(getattr(self, attr))
        for attr in ("source_query", "source_id_entry", "source_rev_entry",
                     "request_id_entry", "feedback_target_ref", "edit_summary",
                     "edit_entity_label", "review_reason", "candidate_mention",
                     "candidate_types", "record_id_entry", "relation_id_entry",
                     "explore_source_id_entry", "explore_source_rev_entry"):
            state[attr] = getattr(self, attr).get()
        state["scenario_id"] = self._selected_scenario_id()
        state["group_id"] = self._current_group_id
        state["active_tab"] = self.notebook.index("current")
        state["active_inner"] = self.review_inner.index("current")
        state["feedback_kind"] = self._feedback_target_kind()
        state["selected_item"] = (dict(self._selected_item_meta)
                                  if self._selected_item_meta else None)
        state["selected_operation_index"] = self._selected_operation_index
        state["acknowledged"] = [dict(code) for code in self._acknowledged_selection()]
        state["advanced"] = self._advanced_visible
        state["stream_advanced"] = self._stream_advanced_visible
        state["explore_advanced"] = self._explore_advanced_visible
        state["inbox_selection_key"] = self._inbox_selection_key
        state["inbox_active_key"] = self._last_inbox_activated_key
        state["note_selection_key"] = self._note_selection_key
        state["snapshot"] = self._snapshot
        return state

    def _restore_ui_state(self, state: dict) -> None:
        loc = self.localizer
        self._current_group_id = state.get("group_id")
        self._snapshot = state.get("snapshot")
        self._last_source_key = None
        self._review_editor_key = None
        self._scenario_ids = []
        self._scenario_display = {}
        self._inbox_selection_key = state.get("inbox_selection_key")
        self._last_inbox_activated_key = state.get("inbox_active_key")
        self._note_selection_key = state.get("note_selection_key")
        if self._snapshot:
            self._apply_snapshot(self._snapshot)
        for attr in ("note_text", "feedback_text", "group_json_editor"):
            self._set_text(getattr(self, attr), state.get(attr, ""))
        for attr in ("source_query", "source_id_entry", "source_rev_entry",
                     "request_id_entry", "feedback_target_ref", "edit_summary",
                     "edit_entity_label", "review_reason", "candidate_mention",
                     "candidate_types", "record_id_entry", "relation_id_entry",
                     "explore_source_id_entry", "explore_source_rev_entry"):
            widget = getattr(self, attr)
            widget.delete(0, "end")
            widget.insert(0, state.get(attr, ""))
        sid = state.get("scenario_id")
        if sid and sid in self._scenario_display:
            self.scenario_combo.set(self._scenario_display[sid])
        self._render_scenario_description()
        if state.get("selected_item"):
            for iid, meta in self._item_rows.items():
                if (meta.get("target_kind"), meta.get("target_reference"),
                        meta.get("operation_index")) == (
                        state["selected_item"].get("target_kind"),
                        state["selected_item"].get("target_reference"),
                        state["selected_item"].get("operation_index")):
                    self.item_tree.selection_set(iid)
                    self.item_tree.focus(iid)
                    self._selected_item_meta = meta
                    self._selected_operation_index = meta.get("operation_index") \
                        if meta.get("is_create") else None
                    break
        kind = state.get("feedback_kind") or "proposal"
        self.feedback_target_combo.set(loc.t(f"target.{kind}"))
        self.feedback_target_ref.delete(0, "end")
        self.feedback_target_ref.insert(0, state.get("feedback_target_ref", ""))
        acknowledged = state.get("acknowledged") or []
        for code, var in zip(self._ack_codes, self._ack_vars):
            var.set(any(code == selected for selected in acknowledged))
        self._set_text(self.feedback_text, state.get("feedback_text", ""))
        self.edit_entity_label.delete(0, "end")
        self.edit_entity_label.insert(0, state.get("edit_entity_label", ""))
        try:
            self.notebook.select(state.get("active_tab", 0))
            self.review_inner.select(state.get("active_inner", 0))
        except tk.TclError:
            pass
        self._advanced_visible = bool(state.get("advanced"))
        self._stream_advanced_visible = bool(state.get("stream_advanced"))
        self._explore_advanced_visible = bool(state.get("explore_advanced"))
        self.advanced_var.set(self._advanced_visible)
        self.stream_advanced_var.set(self._stream_advanced_visible)
        self.explore_advanced_var.set(self._explore_advanced_visible)
        self._set_advanced_visibility()
        self._refresh_busy()

    def _set_advanced_visibility(self) -> None:
        if self._advanced_visible:
            self.advanced_frame.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        else:
            self.advanced_frame.pack_forget()
        if self._stream_advanced_visible:
            self.stream_advanced_frame.pack(fill="x", padx=4, pady=(0, 4))
        else:
            self.stream_advanced_frame.pack_forget()
        if self._explore_advanced_visible:
            self.explore_advanced_frame.pack(fill="x", pady=(0, 2))
        else:
            self.explore_advanced_frame.pack_forget()

    def _toggle_advanced(self) -> None:
        self._advanced_visible = bool(self.advanced_var.get())
        self._set_advanced_visibility()
        self._render_review_advanced()

    def _toggle_stream_advanced(self) -> None:
        self._stream_advanced_visible = bool(self.stream_advanced_var.get())
        self._set_advanced_visibility()
        self._render_stream_advanced()

    def _toggle_explore_advanced(self) -> None:
        self._explore_advanced_visible = bool(self.explore_advanced_var.get())
        self._set_advanced_visibility()
        self._render_explore_advanced()

    def _on_language_selected(self, _event=None) -> None:
        selected = self.language_combo.get()
        target = next((code for code, label in LOCALE_LABELS.items() if label == selected),
                      "en")
        self.set_locale(target)

    def set_locale(self, locale: str) -> None:
        target = normalize_locale(locale)
        if target == self.locale:
            return
        state = self._capture_ui_state()
        self.locale = target
        self.localizer = Localizer(target)
        self.root.title(self.localizer.t("app.title"))
        for child in self.root.winfo_children():
            child.destroy()
        self._buttons = []
        self._ack_vars = []
        self._ack_codes = []
        self._scenario_ids = []
        self._scenario_display = {}
        self._build_ui()
        self._restore_ui_state(state)
        self._set_status(self.localizer.t(
            "status.language.changed", language=LOCALE_LABELS[target]))

    # -- snapshot application -----------------------------------------------------
    def _apply_snapshot(self, snapshot: dict) -> None:
        loc = self.localizer
        workspace = snapshot.get("workspace_label") or "PRIMS Synthetic Workspace"
        self.store_label.configure(text=loc.t("app.store.workspace", workspace=workspace))
        self.limitations_label.configure(text=loc.t("app.banner.limitations"))
        self._update_scenarios(snapshot.get("scenarios") or [])
        self._update_source_tree(snapshot)
        self._update_review(snapshot)
        self._update_inbox(snapshot)
        self._update_explore(snapshot)
        self._update_feedback(snapshot)

    def _update_scenarios(self, scenarios: list[dict]) -> None:
        ids = [s.get("scenario_id") for s in scenarios]
        if ids != self._scenario_ids or not self._scenario_display:
            self._scenario_ids = ids
            self._scenario_display = {}
            for s in scenarios:
                titles = s.get("title_i18n") or {}
                display = titles.get(self.locale) or s.get("title") or s.get("scenario_id")
                self._scenario_display[s.get("scenario_id")] = display
            self.scenario_combo.configure(
                values=[self._scenario_display[i] for i in ids])
            if ids and self.scenario_combo.get() not in self._scenario_display.values():
                self.scenario_combo.current(0)
        self._render_scenario_description()

    def _selected_scenario_id(self) -> str:
        value = self.scenario_combo.get()
        for sid, display in self._scenario_display.items():
            if display == value:
                return sid
        return self._scenario_ids[0] if self._scenario_ids else ""

    def _render_scenario_description(self) -> None:
        sid = self._selected_scenario_id()
        desc = ""
        if self._snapshot:
            for scenario in self._snapshot.get("scenarios", []):
                if scenario.get("scenario_id") == sid:
                    descriptions = scenario.get("description_i18n") or {}
                    text = descriptions.get(self.locale) or scenario.get("description", "")
                    desc = (text + "\n" + self.localizer.t("review.scenario.exact_label") + "\n"
                            + scenario.get("note_text", "") + "\n"
                            + self.localizer.t("inbox.ai_unavailable"))
                    break
        self.scenario_desc_label.configure(text=desc)

    def _update_inbox(self, snapshot: dict) -> None:
        loc = self.localizer
        discovery = snapshot.get("discovery") or {}
        for child in self.inbox_tree.get_children():
            self.inbox_tree.delete(child)
        self._inbox_nodes = {}
        status = []
        if discovery.get("sources_error"):
            status.append(loc.t("inbox.status.sources_error",
                                detail=self._localized_discovery_error(
                                    discovery.get("sources_error"))))
        elif discovery.get("sources_loaded"):
            if not discovery.get("sources"):
                status.append(loc.t("inbox.empty.sources"))
            elif discovery.get("sources_has_more"):
                status.append(loc.t("inbox.pagination.sources_more"))
            else:
                status.append(loc.t("inbox.pagination.sources_complete"))
        if discovery.get("sources") and not discovery.get("selected_source_id"):
            status.append(loc.t("inbox.no_selected_source"))
        if discovery.get("requests_loaded"):
            if discovery.get("requests_error"):
                status.append(loc.t("inbox.status.requests_error",
                                    detail=self._localized_discovery_error(
                                        discovery.get("requests_error"))))
            elif discovery.get("requests"):
                status.append(loc.t("inbox.pagination.requests_more"
                                    if discovery.get("requests_has_more")
                                    else "inbox.pagination.requests_complete"))
            else:
                status.append(loc.t("inbox.empty.requests"
                                    if discovery.get("requests_complete", True)
                                    else "inbox.empty.requests_partial"))
        self.inbox_status_label.configure(text=" • ".join(dict.fromkeys(status)))
        sources = discovery.get("sources") or []
        requests = discovery.get("requests") or []
        requests_loaded = bool(discovery.get("requests_loaded"))
        requests_source_id = discovery.get("requests_source_id")
        requests_revision = discovery.get("requests_source_revision")
        for index, source in enumerate(sources):
            source_id = source.get("source_id")
            source_revision = source.get("revision")
            iid = f"inbox-src-{index}"
            self._inbox_nodes[iid] = {
                "kind": "source", "source": source, "source_id": source_id,
                "revision": source_revision,
                "key": ("source", source_id, source_revision),
            }
            work = (f"{discovery_source_category(loc, source)} — "
                    f"{discovery_source_title(loc, source)}").replace("\n", " ")
            recorded = local_time_with_offset(source.get("recorded_utc"))
            recorded = recorded + " • " + loc.t(
                "inbox.source.latest_revision", revision=source_revision)
            self.inbox_tree.insert("", "end", iid=iid, values=(
                work, discovery_source_organization_for_view(loc, source, discovery),
                recorded))
            prior_nodes = {}
            for prior_revision, _kind in discovery_prior_revisions(source):
                piid = f"inbox-prior-{index}-{prior_revision}"
                self.inbox_tree.insert(iid, "end", iid=piid, values=(
                    loc.t("inbox.source.prior_label", revision=prior_revision),
                    loc.t("inbox.source.prior_state"), ""))
                self._inbox_nodes[piid] = {
                    "kind": "prior", "source": source, "source_id": source_id,
                    "revision": prior_revision,
                    "key": ("prior", source_id, prior_revision),
                }
                prior_nodes[prior_revision] = piid
            if requests_loaded and requests_source_id == source_id:
                parent = (iid if requests_revision == source_revision
                          else prior_nodes.get(requests_revision))
                if parent is None and requests_revision != source_revision:
                    piid = f"inbox-prior-{index}-{requests_revision}"
                    self.inbox_tree.insert(iid, "end", iid=piid, values=(
                        loc.t("inbox.source.prior_label", revision=requests_revision),
                        loc.t("inbox.source.prior_state"), ""))
                    self._inbox_nodes[piid] = {
                        "kind": "prior", "source": source, "source_id": source_id,
                        "revision": requests_revision,
                        "key": ("prior", source_id, requests_revision),
                    }
                    parent = piid
                if parent is not None:
                    if requests:
                        for ridx, request in enumerate(requests):
                            riid = f"inbox-req-{ridx}"
                            self.inbox_tree.insert(parent, "end", iid=riid, values=(
                                loc.t("inbox.request.label", index=ridx + 1),
                                discovery_request_state(loc, request),
                                discovery_request_details(loc, request)))
                            self._inbox_nodes[riid] = {
                                "kind": "request", "request": request,
                                "key": ("request", request.get("request_id")),
                            }
                    else:
                        eiid = f"inbox-empty-req-{index}"
                        text = loc.t("inbox.empty.requests"
                                     if discovery.get("requests_complete", True)
                                     else "inbox.empty.requests_partial")
                        self.inbox_tree.insert(parent, "end", iid=eiid, values=(
                            text, "", ""))
                        self._inbox_nodes[eiid] = {
                            "kind": "empty",
                            "key": ("empty", source_id, requests_revision),
                        }
        if self._inbox_selection_key:
            for iid, node in self._inbox_nodes.items():
                if node.get("key") == self._inbox_selection_key:
                    self.inbox_tree.selection_set(iid)
                    self.inbox_tree.see(iid)
                    break

    def _on_refresh_inbox(self) -> None:
        self._last_inbox_activated_key = None
        if self.controller.refresh_workspace_sources() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_load_more_inbox_sources(self) -> None:
        if self.controller.load_more_workspace_sources() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_load_more_inbox_requests(self) -> None:
        if self.controller.load_more_workspace_source_requests() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_inbox_select(self, _event=None) -> None:
        selection = self.inbox_tree.selection()
        if not selection:
            return
        node = self._inbox_nodes.get(selection[0])
        if not node:
            return
        key = node.get("key")
        if key is not None and key == self._last_inbox_activated_key:
            return
        self._inbox_selection_key = key
        kind = node.get("kind")
        if kind in ("source", "prior"):
            self._last_inbox_activated_key = key
            if self.controller.open_workspace_source(
                    str(node.get("source_id")), node.get("revision")) is None:
                self._set_status(self.localizer.t("status.task_running"), error=True)
        elif kind == "request":
            request = node.get("request") or {}
            self._last_inbox_activated_key = key
            if request.get("proposal_id"):
                if self.controller.open_review(request.get("request_id")) is None:
                    self._set_status(self.localizer.t("status.task_running"), error=True)
            else:
                self._set_status(self.localizer.t("inbox.request.no_proposal"))

    def _update_source_tree(self, snapshot: dict) -> None:
        loc = self.localizer
        search = snapshot.get("source_search")
        discovery = snapshot.get("discovery") or {}
        items = (search.get("items", []) if isinstance(search, dict)
                 else discovery.get("sources", []))
        self._source_items = {}
        for child in self.source_tree.get_children():
            self.source_tree.delete(child)
        for index, item in enumerate(items):
            iid = f"src-{index}"
            self._source_items[iid] = item
            if isinstance(search, dict):
                title = (item.get("preview") or item.get("text") or "")[:200]
                title = str(title).replace("\n", " ") or loc.t("inbox.source.no_preview")
                category = loc.t("inbox.category.ordinary")
                state = loc.t("notes.search.result_state")
                recorded = loc.t("value.not_available")
            else:
                category = discovery_source_category(loc, item)
                title = discovery_source_title(loc, item).replace("\n", " ")
                state = discovery_source_organization_for_view(loc, item, discovery)
                recorded = local_time_with_offset(item.get("recorded_utc"))
                recorded = (recorded + " • " + loc.t(
                    "inbox.source.latest_revision", revision=item.get("revision")))
            work = f"{category} — {title}"
            self.source_tree.insert("", "end", iid=iid, values=(
                work, state, recorded))
        if self._note_selection_key:
            for iid, item in self._source_items.items():
                if (item.get("source_id"), item.get("revision")) == self._note_selection_key:
                    self.source_tree.selection_set(iid)
                    break
        if isinstance(search, dict):
            self.search_info.configure(text=loc.t(
                "stream.search.info", count=len(search.get("items", [])),
                truncated=search.get("truncated"), lag=search.get("projection_lag")))
        else:
            if discovery.get("sources_error"):
                self.search_info.configure(text=loc.t(
                    "inbox.status.sources_error",
                    detail=self._localized_discovery_error(discovery.get("sources_error"))))
            elif discovery.get("sources_loaded") and not discovery.get("sources"):
                self.search_info.configure(text=loc.t("inbox.empty.sources"))
            else:
                text = loc.t("inbox.pagination.sources_more" if discovery.get("sources_has_more")
                             else "inbox.pagination.sources_complete")
                self.search_info.configure(
                    text=loc.t("stream.list.info", count=len(items),
                               load_more=text))
        current = snapshot.get("current_source")
        if isinstance(current, dict):
            key = (current.get("source_id"), current.get("revision"), current.get("text_sha256"))
            if key != self._last_source_key:
                self._last_source_key = key
                self.source_id_entry.delete(0, "end")
                self.source_id_entry.insert(0, str(current.get("source_id") or ""))
                self.source_rev_entry.delete(0, "end")
                self.source_rev_entry.insert(0, str(current.get("revision") or ""))
                self._render_source_detail(current)
        else:
            self._set_text(self.source_detail, loc.t("stream.source.no_id"))
        self._render_stream_advanced(snapshot)

    def _render_source_detail(self, view: dict) -> None:
        self._set_text(self.source_detail, source_detail_text(view, self.localizer))

    def _render_stream_advanced(self, snapshot: dict | None = None) -> None:
        snapshot = snapshot or self._snapshot or {}
        payload = {
            "store": snapshot.get("store"),
            "scenario": snapshot.get("scenarios"),
            "source": snapshot.get("current_source"),
            "source_search": snapshot.get("source_search"),
            "discovery": snapshot.get("discovery"),
        }
        self._set_text(self.stream_advanced_detail,
                       json.dumps(payload, ensure_ascii=False, indent=2))

    # -- Stream handlers ----------------------------------------------------------
    def _on_save_note(self) -> None:
        text = self._get_text(self.note_text)
        token = self.controller.save_note(text)
        if token is None:
            self._set_status(self.localizer.t("status.capture_running"), error=True)
        else:
            self._set_status(self.localizer.t("status.saving_note"))

    def _on_refresh_sources(self) -> None:
        if self.controller.refresh_workspace_sources() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_load_more_sources(self) -> None:
        if self.controller.load_more_workspace_sources() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_search_sources(self) -> None:
        if self.controller.search_sources(self.source_query.get()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_source_tree_select(self, _event=None) -> None:
        selection = self.source_tree.selection()
        if not selection:
            return
        item = self._source_items.get(selection[0])
        if not item:
            return
        self.source_id_entry.delete(0, "end")
        self.source_id_entry.insert(0, str(item.get("source_id") or ""))
        self.source_rev_entry.delete(0, "end")
        self.source_rev_entry.insert(0, str(item.get("revision") or ""))
        self._note_selection_key = (item.get("source_id"), item.get("revision"))
        self._inbox_selection_key = ("source", item.get("source_id"), item.get("revision"))
        self._last_inbox_activated_key = self._inbox_selection_key
        if self.controller.open_workspace_source(str(item.get("source_id") or ""),
                                                 item.get("revision")) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_open_note_work(self) -> None:
        current = (self._snapshot or {}).get("current_source") or {}
        source_id = current.get("source_id")
        if not source_id:
            self._set_status(self.localizer.t("stream.source.no_id"), error=True)
            return
        self.notebook.select(1)
        self._inbox_selection_key = ("source", source_id, current.get("revision"))
        self._last_inbox_activated_key = self._inbox_selection_key
        if self.controller.open_workspace_source(
                str(source_id), current.get("revision")) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_open_source(self) -> None:
        source_id = self.source_id_entry.get().strip()
        rev_text = self.source_rev_entry.get().strip()
        revision = int(rev_text) if rev_text.isdigit() else None
        if self.controller.open_source(source_id, revision) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_previous_source(self) -> None:
        current = (self._snapshot or {}).get("current_source") or {}
        source_id = current.get("source_id")
        revision = current.get("base_revision") or (
            current.get("revision") - 1 if isinstance(current.get("revision"), int)
            and current.get("revision") > 1 else None)
        if not source_id or not revision:
            self._set_status(self.localizer.t("status.source.previous_missing"), error=True)
            return
        if self.controller.open_source(str(source_id), int(revision)) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_current_source(self) -> None:
        current = (self._snapshot or {}).get("current_source") or {}
        source_id = current.get("source_id")
        if not source_id:
            self._set_status(self.localizer.t("stream.source.no_id"), error=True)
            return
        if self.controller.open_source(str(source_id), None) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    # -- Review handlers ----------------------------------------------------------
    def _on_open_review(self) -> None:
        request_id = self.request_id_entry.get().strip()
        if not request_id:
            self._set_status(self.localizer.t("review.no_review"), error=True)
            return
        if self.controller.open_review(request_id) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_refresh_review(self) -> None:
        if self.controller.refresh_review() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_capture_scenario(self) -> None:
        sid = self._selected_scenario_id()
        snapshot = self._snapshot or {}
        scenario = next((s for s in snapshot.get("scenarios", [])
                         if s.get("scenario_id") == sid), None)
        if scenario is None:
            self._set_status(self.localizer.t("status.select_scenario"), error=True)
            return
        if self.controller.save_note(scenario.get("note_text", "")) is None:
            self._set_status(self.localizer.t("status.capture_running"), error=True)
        else:
            self._set_status(self.localizer.t("status.capture_scenario"))

    def _on_request_fixture(self) -> None:
        sid = self._selected_scenario_id()
        if not sid:
            self._set_status(self.localizer.t("status.select_scenario"), error=True)
            return
        if self.controller.request_or_resume_synthetic_proposal(sid) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_recover_approval(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        if self.controller.recover_approval(group["group_id"]) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _selected_group(self) -> dict | None:
        if not self._snapshot:
            return None
        review = self._snapshot.get("review") or {}
        batch = review.get("batch") or {}
        for group in batch.get("groups", []):
            if group.get("group_id") == self._current_group_id:
                return group
        return None

    def _presentation(self) -> ReviewPresentation:
        return ReviewPresentation(self._snapshot or {}, self.localizer)

    def _update_review(self, snapshot: dict) -> None:
        loc = self.localizer
        review = snapshot.get("review")
        if not isinstance(review, dict):
            self.proposal_info_label.configure(text=loc.t("review.no_review"), fg="#000000")
            for child in self.group_tree.get_children():
                self.group_tree.delete(child)
            for child in self.item_tree.get_children():
                self.item_tree.delete(child)
            self._set_text(self.review_detail, loc.t("review.no_review"))
            for child in self.ack_frame.winfo_children():
                child.destroy()
            self._ack_vars = []
            self._ack_codes = []
            self.ack_label = ttk.Label(self.ack_frame, text=loc.t("review.ack.none"))
            self.ack_label.pack(anchor="w")
            self._set_text(self.review_advanced_detail, "")
            return
        batch = review.get("batch") or {}
        source = review.get("source") or {}
        if batch.get("request_id") and not self.request_id_entry.get().strip():
            self.request_id_entry.insert(0, str(batch.get("request_id")))
        info = loc.t("review.proposal.info", revision=batch.get("proposal_revision"),
                     source_revision=source.get("revision"))
        color = "#000000"
        if review.get("source_changed") is True:
            info += "\n" + loc.t(
                "review.historical.warning", original=source.get("revision"),
                current=review.get("current_source_revision"))
            color = "#7a1f1f"
        elif review.get("source_changed") is None:
            info += "\n" + loc.t("review.historical.unknown")
            color = "#7a1f1f"
        self.proposal_info_label.configure(text=info, fg=color)
        presenter = self._presentation()
        groups = batch.get("groups", [])
        ids = [g.get("group_id") for g in groups]
        if self._current_group_id not in ids:
            self._current_group_id = (
                snapshot.get("selected_group_id")
                if snapshot.get("selected_group_id") in ids
                else (ids[0] if ids else None))
        for child in self.group_tree.get_children():
            self.group_tree.delete(child)
        for index, group in enumerate(groups):
            codes = [review_code_label(loc, c.get("code"))
                     for c in group.get("codes", []) if isinstance(c, dict)]
            self.group_tree.insert("", "end", iid=group.get("group_id"), values=(
                f"{index + 1}. {presenter.group_label(group)}",
                presenter.state_label(group),
                ", ".join(codes) if codes else loc.t("review.detail.no_review_codes")))
        if self._current_group_id in ids:
            self.group_tree.selection_set(self._current_group_id)
        self._render_review_detail()
        self._render_review_advanced()

    def _render_review_detail(self) -> None:
        loc = self.localizer
        review = (self._snapshot or {}).get("review")
        if not isinstance(review, dict):
            self._set_text(self.review_detail, loc.t("review.no_review"))
            return
        group = self._selected_group()
        presenter = self._presentation()
        self._set_text(self.review_detail, presenter.review_detail(group))
        self._update_review_items(group)
        self._update_review_editor(group)
        self._render_review_advanced()

    def _update_review_items(self, group: dict | None) -> None:
        loc = self.localizer
        for child in self.item_tree.get_children():
            self.item_tree.delete(child)
        self._item_rows = {}
        if not isinstance((self._snapshot or {}).get("review"), dict):
            return
        presenter = self._presentation()
        for index, item in enumerate(presenter.items_for_group(group)):
            iid = f"item-{index}"
            self._item_rows[iid] = item
            self.item_tree.insert("", "end", iid=iid, values=(
                item.get("label"), item.get("kind"), item.get("details")))
        if self._selected_item_meta:
            for iid, meta in self._item_rows.items():
                if (meta.get("target_kind"), meta.get("target_reference"),
                        meta.get("operation_index")) == (
                        self._selected_item_meta.get("target_kind"),
                        self._selected_item_meta.get("target_reference"),
                        self._selected_item_meta.get("operation_index")):
                    self.item_tree.selection_set(iid)
                    break

    def _render_review_advanced(self) -> None:
        if not hasattr(self, "review_advanced_detail"):
            return
        group = self._selected_group()
        if isinstance((self._snapshot or {}).get("review"), dict):
            self._set_text(self.review_advanced_detail,
                           self._presentation().advanced_group_text(group))
        else:
            self._set_text(self.review_advanced_detail, "")

    def _update_review_editor(self, group: dict | None) -> None:
        if not group:
            return
        key = (group.get("group_id"), group.get("group_digest"),
               group.get("review_generation"))
        if key == self._review_editor_key:
            return
        self._review_editor_key = key
        payload = group.get("group") or {}
        self._set_text(self.group_json_editor,
                       json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        self.edit_summary.delete(0, "end")
        self.edit_summary.insert(0, str(payload.get("summary", "")))
        self._rebuild_acknowledgments(group.get("codes", []))

    def _rebuild_acknowledgments(self, codes: list) -> None:
        loc = self.localizer
        for child in self.ack_frame.winfo_children():
            child.destroy()
        self._ack_vars = []
        self._ack_codes = [dict(c) for c in codes if isinstance(c, dict)]
        if not self._ack_codes:
            self.ack_label = ttk.Label(self.ack_frame, text=loc.t("review.ack.none"))
            self.ack_label.pack(anchor="w")
            return
        for code in self._ack_codes:
            var = tk.BooleanVar(value=False)
            self._ack_vars.append(var)
            label = review_code_label(loc, code.get("code"))
            if code.get("path") == "group":
                label = f"{label} ({loc.t('review.code.group_path')})"
            elif code.get("path"):
                label = f"{label} ({loc.t('review.code.other_path')})"
            ttk.Checkbutton(self.ack_frame, text=loc.t("review.code.ack", label=label),
                            variable=var).pack(anchor="w")

    def _acknowledged_selection(self) -> list[dict]:
        return [dict(code) for code, var in zip(self._ack_codes, self._ack_vars) if var.get()]

    def _on_group_tree_select(self, _event=None) -> None:
        selection = self.group_tree.selection()
        if not selection:
            return
        changed = selection[0] != self._current_group_id
        self._current_group_id = selection[0]
        if changed:
            self._selected_item_meta = None
            self._selected_operation_index = None
            self.edit_entity_label.delete(0, "end")
        self._render_review_detail()

    def _on_item_select(self, _event=None) -> None:
        selection = self.item_tree.selection()
        if not selection:
            return
        item = self._item_rows.get(selection[0])
        if not item:
            return
        loc = self.localizer
        self._selected_item_meta = dict(item)
        self._selected_operation_index = item.get("operation_index") if item.get("is_create") else None
        self.feedback_target_combo.set(loc.t(f"target.{item.get('target_kind', 'proposal')}"))
        self.feedback_target_ref.delete(0, "end")
        self.feedback_target_ref.insert(0, str(item.get("target_reference") or ""))
        if item.get("is_create"):
            self.edit_entity_label.delete(0, "end")
            self.edit_entity_label.insert(0, str(item.get("label") or ""))
        self._set_status(loc.t("status.selected.target", target=item.get("target_reference") or ""))

    def _on_reload_json(self) -> None:
        self._review_editor_key = None
        group = self._selected_group()
        if group:
            self._update_review_editor(group)

    def _on_approve(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        if self.controller.approve_group(group["group_id"],
                                         self._acknowledged_selection()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_defer(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        if self.controller.defer_group(group["group_id"],
                                       self._acknowledged_selection()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_reject(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        if not self.review_reason.get().strip():
            self._set_status(self.localizer.t("status.required_reason"), error=True)
            return
        if self.controller.reject_group(group["group_id"], self.review_reason.get()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_reopen(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        if not self.review_reason.get().strip():
            self._set_status(self.localizer.t("status.required_reason"), error=True)
            return
        if self.controller.reopen_group(group["group_id"], self.review_reason.get()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_admit(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        if self.controller.admit_group(group["group_id"]) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_apply_summary_edit(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        new_group = json.loads(json.dumps(group.get("group") or {}))
        new_group["summary"] = self.edit_summary.get()
        if self.controller.edit_group(group["group_id"], new_group) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_apply_label_edit(self) -> None:
        group = self._selected_group()
        if not group or self._selected_operation_index is None:
            self._set_status(self.localizer.t("status.edit_label_required"), error=True)
            return
        label = self.edit_entity_label.get().strip()
        if not label:
            self._set_status(self.localizer.t("status.edit_label_empty"), error=True)
            return
        new_group = json.loads(json.dumps(group.get("group") or {}))
        operations = new_group.get("operations") or []
        index = self._selected_operation_index
        if not isinstance(index, int) or index < 0 or index >= len(operations):
            self._set_status(self.localizer.t("status.edit_label_required"), error=True)
            return
        operation = operations[index]
        if not isinstance(operation, dict) or operation.get("op") != "create_object":
            self._set_status(self.localizer.t("status.edit_label_required"), error=True)
            return
        operation["label"] = label
        if self.controller.edit_group(group["group_id"], new_group) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_apply_json_edit(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status(self.localizer.t("status.select_group"), error=True)
            return
        text = self._get_text(self.group_json_editor)
        try:
            new_group = json.loads(text)
        except Exception:
            self._set_status(self.localizer.t("review.edit.json.invalid"), error=True)
            return
        if not isinstance(new_group, dict):
            self._set_status(self.localizer.t("review.edit.json.not_object"), error=True)
            return
        if self.controller.edit_group(group["group_id"], new_group) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    # -- Explore handlers ---------------------------------------------------------
    def _on_find_candidates(self) -> None:
        type_keys = [x.strip() for x in self.candidate_types.get().split(",") if x.strip()]
        if self.controller.find_candidates(
                self.candidate_mention.get(), type_keys=type_keys or None) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _update_explore(self, snapshot: dict) -> None:
        loc = self.localizer
        search = snapshot.get("candidate_search")
        self._candidate_items = {}
        if isinstance(search, dict):
            self.candidate_coverage.configure(text=library_coverage_text(search, loc))
            for child in self.candidate_tree.get_children():
                self.candidate_tree.delete(child)
            for index, item in enumerate(search.get("items", [])):
                iid = f"cand-{index}"
                self._candidate_items[iid] = item
                self.candidate_tree.insert("", "end", iid=iid, values=(
                    item.get("label"), loc.label("type", item.get("type"), unknown="type.unknown"),
                    loc.label("match", item.get("match_basis"), unknown="match.unknown")))
        record = snapshot.get("selected_record")
        if isinstance(record, dict):
            self.record_id_entry.delete(0, "end")
            self.record_id_entry.insert(0, str(record.get("record_id") or ""))
            revisions = snapshot.get("record_revisions") or []
            for child in self.record_revisions_tree.get_children():
                self.record_revisions_tree.delete(child)
            for rev in revisions:
                if not isinstance(rev, dict):
                    continue
                self.record_revisions_tree.insert(
                    "", "end", iid=f"rev-{rev.get('revision')}",
                    values=(rev.get("revision"),
                            loc.label("revision_kind", rev.get("revision_kind"),
                                      unknown="revision_kind.unknown"),
                            rev.get("label")))
            self._set_text(self.record_detail,
                           record_detail_text(record, revisions, loc, snapshot))
        elif self.record_detail.cget("state") == "disabled":
            self._set_text(self.record_detail, loc.t("library.record.no_selection"))
        relation = snapshot.get("selected_relation")
        if isinstance(relation, dict):
            self.relation_id_entry.delete(0, "end")
            self.relation_id_entry.insert(0, str(relation.get("relation_id") or ""))
            self._set_text(self.relation_detail,
                           relation_detail_text(relation, loc, snapshot))
        elif self.relation_detail.cget("state") == "disabled":
            self._set_text(self.relation_detail, loc.t("library.relation.no_selection"))
        known_records = snapshot.get("known_records") or []
        known_relations = snapshot.get("known_relations") or []
        for child in self.known_items_tree.get_children():
            self.known_items_tree.delete(child)
        self._known_items = {}
        for index, item in enumerate(known_records):
            if not isinstance(item, dict) or not item.get("record_id"):
                continue
            label = item.get("label") or loc.t("library.record.title")
            type_label = loc.label("type", item.get("type"), unknown="type.unknown")
            iid = f"known-rec-{index}"
            self._known_items[iid] = ("record", item["record_id"])
            self.known_items_tree.insert("", "end", iid=iid, values=(
                label, type_label, loc.t("label.admitted")))
        for index, item in enumerate(known_relations):
            if not isinstance(item, dict) or not item.get("relation_id"):
                continue
            relation_label = loc.label("rel", item.get("rel_type"), unknown="rel.unknown")
            subject = item.get("subject_label") or loc.t("review.detail.object_unknown")
            obj = item.get("object_label") or loc.t("review.detail.object_unknown")
            iid = f"known-rel-{index}"
            self._known_items[iid] = ("relation", item["relation_id"])
            self.known_items_tree.insert("", "end", iid=iid, values=(
                f"{relation_label}: {subject} → {obj}", loc.t("library.known.relations"),
                loc.t("label.admitted")))
        if not self._known_items:
            self.known_items_tree.insert("", "end", iid="known-none", values=(
                loc.t("library.known.none"), "", ""))
        if known_records and not self.record_id_entry.get().strip():
            self.record_id_entry.insert(0, str(known_records[0].get("record_id") or ""))
        if known_relations and not self.relation_id_entry.get().strip():
            self.relation_id_entry.insert(0, str(known_relations[0].get("relation_id") or ""))
        existing_known = set(self.known_relations_tree.get_children())
        for rel in known_relations:
            rid = rel.get("relation_id")
            iid = f"known-{rid}"
            if rid and iid not in existing_known:
                label = loc.label("rel", rel.get("rel_type"), unknown="rel.unknown")
                subject = rel.get("subject_label") or loc.t("review.detail.object_unknown")
                obj = rel.get("object_label") or loc.t("review.detail.object_unknown")
                self.known_relations_tree.insert("", "end", iid=iid,
                                                 values=(f"{label}: {subject} → {obj}",
                                                         label))
                existing_known.add(iid)
        current = snapshot.get("current_source")
        if isinstance(current, dict):
            self.explore_source_id_entry.delete(0, "end")
            self.explore_source_id_entry.insert(0, str(current.get("source_id") or ""))
            self.explore_source_rev_entry.delete(0, "end")
            self.explore_source_rev_entry.insert(0, str(current.get("revision") or ""))
            self._set_text(self.explore_source_detail,
                           source_detail_text(current, loc))
        elif self.explore_source_detail.cget("state") == "disabled":
            self._set_text(self.explore_source_detail, loc.t("library.source.no_selection"))
        self._render_explore_advanced(snapshot)

    def _render_explore_advanced(self, snapshot: dict | None = None) -> None:
        if not hasattr(self, "library_advanced_detail"):
            return
        snapshot = snapshot or self._snapshot or {}
        payload = {
            "candidate_search": snapshot.get("candidate_search"),
            "selected_record": snapshot.get("selected_record"),
            "record_revisions": snapshot.get("record_revisions"),
            "selected_relation": snapshot.get("selected_relation"),
            "current_source": snapshot.get("current_source"),
            "known_records": snapshot.get("known_records"),
            "known_relations": snapshot.get("known_relations"),
        }
        self._set_text(self.library_advanced_detail,
                       json.dumps(payload, ensure_ascii=False, indent=2))

    def _on_candidate_select(self, _event=None) -> None:
        selection = self.candidate_tree.selection()
        if not selection:
            return
        item = self._candidate_items.get(selection[0])
        if not item:
            return
        self.record_id_entry.delete(0, "end")
        self.record_id_entry.insert(0, str(item.get("object_id") or ""))
        if self.controller.open_record(str(item.get("object_id") or "")) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_known_item_select(self, _event=None) -> None:
        selection = self.known_items_tree.selection()
        if not selection:
            return
        target = self._known_items.get(selection[0])
        if not target:
            return
        kind, identifier = target
        if kind == "record":
            self.record_id_entry.delete(0, "end")
            self.record_id_entry.insert(0, identifier)
            if self.controller.open_record(identifier) is None:
                self._set_status(self.localizer.t("status.task_running"), error=True)
        else:
            self.relation_id_entry.delete(0, "end")
            self.relation_id_entry.insert(0, identifier)
            if self.controller.open_relation(identifier) is None:
                self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_open_record(self) -> None:
        if self.controller.open_record(self.record_id_entry.get().strip()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_record_revision_select(self, _event=None) -> None:
        selection = self.record_revisions_tree.selection()
        if not selection:
            return
        try:
            revision = int(self.record_revisions_tree.item(selection[0], "values")[0])
        except Exception:
            return
        if self.controller.open_record(self.record_id_entry.get().strip(),
                                       revision=revision) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _on_known_relation_select(self, _event=None) -> None:
        selection = self.known_relations_tree.selection()
        if not selection:
            return
        relation_id = self.known_relations_tree.item(selection[0], "values")[0]
        self.relation_id_entry.delete(0, "end")
        self.relation_id_entry.insert(0, relation_id)

    def _on_open_relation(self) -> None:
        if self.controller.open_relation(self.relation_id_entry.get().strip()) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    def _populate_source_from_evidence(self, evidence: dict) -> None:
        for path, entry in sorted(evidence.items()):
            if not isinstance(entry, dict):
                continue
            source = entry.get("source")
            if isinstance(source, dict) and source.get("source_id"):
                self.explore_source_id_entry.delete(0, "end")
                self.explore_source_id_entry.insert(0, str(source.get("source_id")))
                self.explore_source_rev_entry.delete(0, "end")
                self.explore_source_rev_entry.insert(0, str(source.get("revision") or ""))
                self._set_status(self.localizer.t("status.source.populated"))
                return

    def _on_open_explore_source(self) -> None:
        source_id = self.explore_source_id_entry.get().strip()
        rev_text = self.explore_source_rev_entry.get().strip()
        revision = int(rev_text) if rev_text.isdigit() else None
        if self.controller.open_source(source_id, revision) is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    # -- Feedback handlers --------------------------------------------------------
    def _update_feedback(self, snapshot: dict) -> None:
        loc = self.localizer
        feedback = snapshot.get("feedback") or {}
        comments = feedback.get("comments") or []
        lines = []
        for index, comment in enumerate(comments, start=1):
            target_kind = comment.get("target_kind") or "proposal"
            target = loc.t(f"target.{target_kind}", default=comment.get("target_label", ""))
            ref = comment.get("target_reference") or "-"
            lines.append(f"#{index} [{target}] {ref}\n{comment.get('text', '')}")
        self._set_text(self.feedback_comments, "\n\n".join(lines))
        responses = feedback.get("responses") or []
        rlines = []
        for response in responses:
            title_key = response.get("title_key")
            text_key = response.get("text_key")
            context = response.get("context") or {}
            title = loc.t(title_key, default=response.get("title", "")) if title_key \
                else response.get("title", "")
            if text_key:
                text = loc.t(
                    text_key,
                    kind=loc.t(f"target.{context.get('target_kind', 'proposal')}"),
                    ref=context.get("ref", ""), count=context.get("count", 0))
            else:
                text = response.get("text", "")
            rlines.append(f"{title}\n{text}\n{loc.t('feedback.disclosure')}")
        self._set_text(self.feedback_transcript, "\n\n".join(rlines))

    def _feedback_target_kind(self) -> str:
        label = self.feedback_target_combo.get()
        for kind in TARGET_KINDS:
            if self.localizer.t(f"target.{kind}") == label:
                return kind
        return "proposal"

    def _on_add_comment(self) -> None:
        text = self._get_text(self.feedback_text)
        token = self.controller.add_feedback(
            self._feedback_target_kind(), self.feedback_target_ref.get(), text)
        if token is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)
        else:
            self._last_feedback_submitted = text

    def _on_simulate_feedback(self) -> None:
        feedback = ((self._snapshot or {}).get("feedback") or {})
        if not feedback.get("comments"):
            self._set_status(self.localizer.t("status.feedback.simulate_requires"), error=True)
            return
        if self.controller.simulate_feedback() is None:
            self._set_status(self.localizer.t("status.task_running"), error=True)

    # -- lifecycle ----------------------------------------------------------------
    def run(self, *, auto_close_ms: int | None = None) -> None:
        if auto_close_ms is not None:
            self.root.after(auto_close_ms, self.close)
        self.root.mainloop()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.controller.close()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
