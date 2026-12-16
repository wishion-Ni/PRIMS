"""Bounded Tk/ttk developer-validation workspace (WP06, R1-U1-A01).

This is intentionally a validation interface, not a polished production GUI.
All stateful service operations go through WorkspaceController; this module
never imports a store, SQLite, a service/request module or a test package.
"""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

from prims.ui.common.feedback import TARGET_KINDS

_TARGET_LABELS = {
    "proposal": "entire proposal",
    "group": "proposal group",
    "entity_or_operation": "entity or operation",
    "attribute_or_field": "attribute or field",
    "relation": "relation",
    "source_evidence": "source evidence",
}


class TkWorkspaceApp:
    def __init__(self, controller: Any, *, root: tk.Tk | None = None,
                 title: str = "PRIMS Synthetic Research Workspace — WP06") -> None:
        self.controller = controller
        self._owns_root = root is None
        self.root = root if root is not None else tk.Tk()
        self.root.title(title)
        if self._owns_root:
            self.root.geometry("1320x900")
            self.root.minsize(1100, 700)
        self._buttons: list[ttk.Button] = []
        self._scenario_ids: list[str] = []
        self._scenario_display: dict[str, str] = {}
        self._source_items: dict[str, dict] = {}
        self._candidate_items: dict[str, dict] = {}
        self._current_group_id: str | None = None
        self._review_editor_key: tuple | None = None
        self._last_source_key: tuple | None = None
        self._ack_vars: list[tk.BooleanVar] = []
        self._ack_codes: list[dict] = []
        self._feedback_target_map: dict[str, str] = {}
        self._snapshot: dict | None = None
        self._closed = False
        self._last_feedback_submitted: str | None = None
        self._pump_scheduled = False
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
        top = ttk.Frame(self.root, padding=(8, 6))
        top.pack(fill="x")
        self.mode_label = tk.Label(
            top, text="SYNTHETIC DEV WORKSPACE — no real research data, no provider, no real AI",
            font=("Segoe UI", 11, "bold"), fg="#7a1f1f")
        self.mode_label.pack(anchor="w")
        self.store_label = tk.Label(top, text="Opening workspace…", anchor="w", justify="left")
        self.store_label.pack(fill="x")
        self.limitations_label = tk.Label(
            top, text=("Tk validation only • fixture proposals are synthetic • blocking diagnostics are not "
                       "fully exposed by open_review • feedback is session-only and simulated • unsaved editor "
                       "drafts are session-only"),
            anchor="w", justify="left", wraplength=1280, fg="#555555")
        self.limitations_label.pack(fill="x")
        busy_row = ttk.Frame(top)
        busy_row.pack(fill="x", pady=(2, 0))
        self.busy_label = ttk.Label(busy_row, text="Idle")
        self.busy_label.pack(side="left")
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self._build_stream_tab()
        self._build_review_tab()
        self._build_explore_tab()
        status_frame = ttk.Frame(self.root, padding=(8, 4))
        status_frame.pack(fill="x")
        self.status_label = tk.Label(status_frame, text="", anchor="w", justify="left",
                                     wraplength=1280, fg="#333333")
        self.status_label.pack(fill="x")

    # -- Stream -------------------------------------------------------------------
    def _build_stream_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="Stream")
        editor_frame = ttk.LabelFrame(tab, text="Research note (multiline; synthetic only)")
        editor_frame.pack(fill="x", pady=(0, 6))
        self.note_text = self._scroll_text(editor_frame, height=10)
        self.note_text._frame.pack(fill="both", expand=True, padx=4, pady=4)
        row = ttk.Frame(editor_frame)
        row.pack(fill="x", padx=4, pady=(0, 4))
        self.save_note_button = self._button(row, "Save note (capture)", self._on_save_note)
        self.save_note_button.pack(side="left")
        self.capture_status_var = tk.StringVar(value="No capture in this session yet.")
        ttk.Label(row, textvariable=self.capture_status_var).pack(side="left", padx=(10, 0))

        source_frame = ttk.LabelFrame(tab, text="Saved synthetic notes / source captures")
        source_frame.pack(fill="both", expand=True)
        search_row = ttk.Frame(source_frame)
        search_row.pack(fill="x", padx=4, pady=4)
        ttk.Label(search_row, text="Search saved notes (text):").pack(side="left")
        self.source_query = ttk.Entry(search_row, width=40)
        self.source_query.pack(side="left", padx=4)
        self.search_button = self._button(search_row, "Search", self._on_search_sources)
        self.search_button.pack(side="left")
        self.refresh_notes_button = self._button(search_row, "Refresh list", self._on_refresh_sources)
        self.refresh_notes_button.pack(side="left", padx=4)
        self.load_more_button = self._button(search_row, "Load more", self._on_load_more_sources)
        self.load_more_button.pack(side="left")
        self.search_info = tk.Label(source_frame, text="", anchor="w", justify="left", wraplength=1280)
        self.search_info.pack(fill="x", padx=4)

        paned = ttk.PanedWindow(source_frame, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=4, pady=4)
        tree_frame = ttk.Frame(paned)
        self.source_tree = ttk.Treeview(
            tree_frame, columns=("source", "rev", "preview"), show="headings", height=8)
        for col, label, width in (("source", "source_id", 250), ("rev", "rev", 50),
                                  ("preview", "preview", 330)):
            self.source_tree.heading(col, text=label)
            self.source_tree.column(col, width=width, anchor="w")
        source_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.source_tree.yview)
        self.source_tree.configure(yscrollcommand=source_scroll.set)
        self.source_tree.pack(side="left", fill="both", expand=True)
        source_scroll.pack(side="right", fill="y")
        self.source_tree.bind("<<TreeviewSelect>>", self._on_source_tree_select)
        paned.add(tree_frame, weight=1)

        detail_frame = ttk.Frame(paned)
        ref_row = ttk.Frame(detail_frame)
        ref_row.pack(fill="x")
        ttk.Label(ref_row, text="source_id:").pack(side="left")
        self.source_id_entry = ttk.Entry(ref_row, width=34)
        self.source_id_entry.pack(side="left", padx=(2, 6))
        ttk.Label(ref_row, text="revision:").pack(side="left")
        self.source_rev_entry = ttk.Entry(ref_row, width=6)
        self.source_rev_entry.pack(side="left", padx=(2, 6))
        self.open_source_button = self._button(ref_row, "Open exact source", self._on_open_source)
        self.open_source_button.pack(side="left")
        self.source_detail = self._scroll_text(detail_frame, height=10, readonly=True)
        self.source_detail._frame.pack(fill="both", expand=True, pady=(4, 0))
        paned.add(detail_frame, weight=2)

    # -- Review -------------------------------------------------------------------
    def _build_review_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="Review")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Request ID (known/recent):").pack(side="left")
        self.request_id_entry = ttk.Entry(top, width=38)
        self.request_id_entry.pack(side="left", padx=4)
        self.open_review_button = self._button(top, "Open review", self._on_open_review)
        self.open_review_button.pack(side="left")
        self.refresh_review_button = self._button(top, "Refresh review", self._on_refresh_review)
        self.refresh_review_button.pack(side="left", padx=4)
        self.proposal_info_label = tk.Label(tab, text="No review loaded.", anchor="w",
                                            justify="left", wraplength=1280)
        self.proposal_info_label.pack(fill="x", pady=(3, 2))

        scenario = ttk.LabelFrame(tab, text="Synthetic fixture scenario (DEV only; explicit supported note text)")
        scenario.pack(fill="x", pady=(0, 4))
        srow = ttk.Frame(scenario)
        srow.pack(fill="x", padx=4, pady=3)
        ttk.Label(srow, text="Scenario:").pack(side="left")
        self.scenario_combo = ttk.Combobox(srow, state="readonly", width=60)
        self.scenario_combo.pack(side="left", padx=4)
        self.scenario_combo.bind("<<ComboboxSelected>>", lambda _e: self._render_scenario_description())
        self.capture_scenario_button = self._button(
            srow, "Capture scenario note", self._on_capture_scenario)
        self.capture_scenario_button.pack(side="left", padx=4)
        self.request_fixture_button = self._button(
            srow, "Request synthetic fixture proposal", self._on_request_fixture)
        self.request_fixture_button.pack(side="left")
        self.scenario_desc_label = tk.Label(scenario, text="", anchor="w", justify="left",
                                            wraplength=1280)
        self.scenario_desc_label.pack(fill="x", padx=4, pady=(0, 3))

        self.review_inner = ttk.Notebook(tab)
        self.review_inner.pack(fill="both", expand=True)
        details = ttk.Frame(self.review_inner, padding=4)
        self.review_inner.add(details, text="Review details and explicit actions")
        self._build_review_details(details)
        feedback = ttk.Frame(self.review_inner, padding=4)
        self.review_inner.add(feedback, text="Collaborative feedback (SIMULATED, SESSION-ONLY)")
        self._build_feedback(feedback)

    def _build_review_details(self, parent) -> None:
        paned = ttk.PanedWindow(parent, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned)
        self.group_tree = ttk.Treeview(
            left, columns=("key", "state", "codes"), show="headings", height=15)
        for col, label, width in (("key", "group", 70), ("state", "state", 120),
                                  ("codes", "review codes", 120)):
            self.group_tree.heading(col, text=label)
            self.group_tree.column(col, width=width, anchor="w")
        self.group_tree.pack(fill="both", expand=True)
        self.group_tree.bind("<<TreeviewSelect>>", self._on_group_tree_select)
        paned.add(left, weight=1)

        right = ttk.Frame(paned)
        self.review_detail = self._scroll_text(right, height=14, readonly=True)
        self.review_detail._frame.pack(fill="both", expand=True)
        ack_frame = ttk.LabelFrame(right, text="Review acknowledgments (required for approval; choose exact codes)")
        ack_frame.pack(fill="x", pady=(4, 2))
        self.ack_frame = ttk.Frame(ack_frame)
        self.ack_frame.pack(fill="x", padx=4, pady=2)
        self.ack_label = ttk.Label(self.ack_frame, text="(no review acknowledgments for this group)")
        self.ack_label.pack(anchor="w")
        action_row = ttk.Frame(right)
        action_row.pack(fill="x", pady=2)
        self.approve_button = self._button(action_row, "Approve", self._on_approve)
        self.approve_button.pack(side="left")
        self.defer_button = self._button(action_row, "Defer", self._on_defer)
        self.defer_button.pack(side="left", padx=4)
        self.reject_button = self._button(action_row, "Reject", self._on_reject)
        self.reject_button.pack(side="left")
        self.reopen_button = self._button(action_row, "Reopen", self._on_reopen)
        self.reopen_button.pack(side="left", padx=4)
        self.admit_button = self._button(action_row, "Admit (explicit)", self._on_admit)
        self.admit_button.pack(side="left")
        ttk.Label(action_row, text="Reject/reopen reason:").pack(side="left", padx=(8, 2))
        self.review_reason = ttk.Entry(action_row, width=36)
        self.review_reason.pack(side="left")

        edit = ttk.LabelFrame(right, text="Direct structured edit (prefilled from selected group; no auto-approval)")
        edit.pack(fill="x", pady=(2, 0))
        summary_row = ttk.Frame(edit)
        summary_row.pack(fill="x", padx=4, pady=2)
        ttk.Label(summary_row, text="Summary:").pack(side="left")
        self.edit_summary = ttk.Entry(summary_row, width=70)
        self.edit_summary.pack(side="left", padx=4)
        self.apply_summary_button = self._button(
            summary_row, "Apply summary edit", self._on_apply_summary_edit)
        self.apply_summary_button.pack(side="left")
        self.group_json_editor = self._scroll_text(edit, height=9)
        self.group_json_editor._frame.pack(fill="both", expand=True, padx=4, pady=2)
        json_row = ttk.Frame(edit)
        json_row.pack(fill="x", padx=4, pady=(0, 3))
        self.apply_json_button = self._button(
            json_row, "Apply structured JSON edit", self._on_apply_json_edit)
        self.apply_json_button.pack(side="left")
        self.reload_json_button = self._button(
            json_row, "Reload selected group JSON", self._on_reload_json)
        self.reload_json_button.pack(side="left", padx=4)
        paned.add(right, weight=2)

    def _build_feedback(self, parent) -> None:
        note = tk.Label(
            parent,
            text=("Session-only feedback demonstration. Responses are deterministic synthetic templates, "
                  "not AI understanding; no scientific writes, no authoritative feedback store and no "
                  "provider calls occur. Suggestions are never applied automatically."),
            anchor="w", justify="left", wraplength=1280, fg="#7a1f1f")
        note.pack(fill="x")
        target_row = ttk.Frame(parent)
        target_row.pack(fill="x", pady=3)
        ttk.Label(target_row, text="Target:").pack(side="left")
        self.feedback_target_combo = ttk.Combobox(
            target_row, state="readonly", width=28,
            values=[_TARGET_LABELS[k] for k in TARGET_KINDS])
        self.feedback_target_combo.current(0)
        self.feedback_target_combo.pack(side="left", padx=4)
        ttk.Label(target_row, text="Reference (group key, op/field path, relation/source id):").pack(side="left")
        self.feedback_target_ref = ttk.Entry(target_row, width=44)
        self.feedback_target_ref.pack(side="left", padx=4)
        comment_frame = ttk.Frame(parent)
        comment_frame.pack(fill="x", pady=3)
        self.feedback_text = self._scroll_text(comment_frame, height=3)
        self.feedback_text._frame.pack(side="left", fill="both", expand=True)
        buttons = ttk.Frame(comment_frame)
        buttons.pack(side="left", padx=(4, 0), fill="y")
        self.add_comment_button = self._button(buttons, "Add comment", self._on_add_comment)
        self.add_comment_button.pack(fill="x")
        self.simulate_feedback_button = self._button(
            buttons, "Simulate batch response", self._on_simulate_feedback)
        self.simulate_feedback_button.pack(fill="x", pady=(4, 0))
        lists = ttk.PanedWindow(parent, orient="horizontal")
        lists.pack(fill="both", expand=True, pady=(3, 0))
        comments_frame = ttk.LabelFrame(lists, text="Session comments")
        self.feedback_comments = self._scroll_text(comments_frame, height=10, readonly=True)
        self.feedback_comments._frame.pack(fill="both", expand=True)
        lists.add(comments_frame, weight=1)
        responses_frame = ttk.LabelFrame(lists, text="Simulated batch responses (not AI; not applied)")
        self.feedback_transcript = self._scroll_text(responses_frame, height=10, readonly=True)
        self.feedback_transcript._frame.pack(fill="both", expand=True)
        lists.add(responses_frame, weight=2)

    # -- Explore ------------------------------------------------------------------
    def _build_explore_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="Explore")
        candidate = ttk.LabelFrame(tab, text="Actual candidate search (bounded; coverage is shown)")
        candidate.pack(fill="x", pady=(0, 4))
        c_row = ttk.Frame(candidate)
        c_row.pack(fill="x", padx=4, pady=3)
        ttk.Label(c_row, text="Mention / label:").pack(side="left")
        self.candidate_mention = ttk.Entry(c_row, width=30)
        self.candidate_mention.pack(side="left", padx=4)
        ttk.Label(c_row, text="Type keys (optional, comma-separated):").pack(side="left")
        self.candidate_types = ttk.Entry(c_row, width=24)
        self.candidate_types.pack(side="left", padx=4)
        self.find_candidates_button = self._button(c_row, "Search candidates", self._on_find_candidates)
        self.find_candidates_button.pack(side="left")
        self.candidate_coverage = tk.Label(candidate, text="", anchor="w", justify="left",
                                           wraplength=1280)
        self.candidate_coverage.pack(fill="x", padx=4)
        self.candidate_tree = ttk.Treeview(
            candidate, columns=("label", "type", "basis", "object"), show="headings", height=5)
        for col, label, width in (("label", "label", 260), ("type", "type", 140),
                                  ("basis", "match", 160), ("object", "object_id", 280)):
            self.candidate_tree.heading(col, text=label)
            self.candidate_tree.column(col, width=width, anchor="w")
        self.candidate_tree.pack(fill="x", padx=4, pady=(0, 4))
        self.candidate_tree.bind("<<TreeviewSelect>>", self._on_candidate_select)

        paned = ttk.PanedWindow(tab, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned)
        record_row = ttk.Frame(left)
        record_row.pack(fill="x")
        ttk.Label(record_row, text="record_id:").pack(side="left")
        self.record_id_entry = ttk.Entry(record_row, width=36)
        self.record_id_entry.pack(side="left", padx=4)
        self.open_record_button = self._button(record_row, "Open record", self._on_open_record)
        self.open_record_button.pack(side="left")
        self.record_revisions_tree = ttk.Treeview(
            left, columns=("rev", "kind", "label"), show="headings", height=4)
        for col, label, width in (("rev", "rev", 45), ("kind", "kind", 150),
                                  ("label", "label", 260)):
            self.record_revisions_tree.heading(col, text=label)
            self.record_revisions_tree.column(col, width=width, anchor="w")
        self.record_revisions_tree.pack(fill="x", pady=(3, 2))
        self.record_revisions_tree.bind("<<TreeviewSelect>>", self._on_record_revision_select)
        self.record_detail = self._scroll_text(left, height=11, readonly=True)
        self.record_detail._frame.pack(fill="both", expand=True, pady=(2, 4))

        relation_row = ttk.Frame(left)
        relation_row.pack(fill="x")
        ttk.Label(relation_row, text="relation_id:").pack(side="left")
        self.relation_id_entry = ttk.Entry(relation_row, width=36)
        self.relation_id_entry.pack(side="left", padx=4)
        self.open_relation_button = self._button(relation_row, "Open relation", self._on_open_relation)
        self.open_relation_button.pack(side="left")
        self.known_relations_tree = ttk.Treeview(
            left, columns=("relation", "rel_type"), show="headings", height=4)
        for col, label, width in (("relation", "relation_id", 320), ("rel_type", "rel_type", 180)):
            self.known_relations_tree.heading(col, text=label)
            self.known_relations_tree.column(col, width=width, anchor="w")
        self.known_relations_tree.pack(fill="x", pady=(3, 2))
        self.known_relations_tree.bind("<<TreeviewSelect>>", self._on_known_relation_select)
        self.relation_detail = self._scroll_text(left, height=8, readonly=True)
        self.relation_detail._frame.pack(fill="both", expand=True, pady=(2, 4))
        paned.add(left, weight=1)

        right = ttk.Frame(paned)
        srow = ttk.Frame(right)
        srow.pack(fill="x")
        ttk.Label(srow, text="source_id:").pack(side="left")
        self.explore_source_id_entry = ttk.Entry(srow, width=32)
        self.explore_source_id_entry.pack(side="left", padx=4)
        ttk.Label(srow, text="revision:").pack(side="left")
        self.explore_source_rev_entry = ttk.Entry(srow, width=6)
        self.explore_source_rev_entry.pack(side="left", padx=4)
        self.open_explore_source_button = self._button(
            srow, "Open source reference", self._on_open_explore_source)
        self.open_explore_source_button.pack(side="left")
        self.explore_source_detail = self._scroll_text(right, height=16, readonly=True)
        self.explore_source_detail._frame.pack(fill="both", expand=True, pady=(3, 0))
        paned.add(right, weight=1)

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
                self._set_status("Ignored an outdated/stale response.", error=True)
                continue
            if result.error is not None:
                self._set_status(f"{result.error.code}: {result.error.message}"
                                 + (f" ({result.error.path})" if result.error.path else ""),
                                 error=True)
            elif result.label:
                self._set_status(f"{result.label}: completed.")
            if result.snapshot:
                self._snapshot = result.snapshot
                self._apply_snapshot(result.snapshot)
                if result.ok and result.channel == "review":
                    self._set_review_action_status(result.snapshot)
            if result.ok and result.channel == "capture":
                capture = (result.snapshot or {}).get("last_capture") or {}
                receipt = capture.get("receipt") or {}
                if receipt:
                    self.capture_status_var.set(
                        f"Receipt-backed capture: {receipt.get('source_id')} rev {receipt.get('revision')}"
                        + (" (replayed/recovered)" if capture.get("replayed") else ""))
            if result.ok and result.channel == "feedback" and result.label == "Add feedback comment":
                if self._last_feedback_submitted is not None and \
                        self._get_text(self.feedback_text) == self._last_feedback_submitted:
                    self.feedback_text.delete("1.0", "end")
                self._last_feedback_submitted = None
            if result.ok and result.channel == "record":
                self._populate_source_from_record()
            if result.ok and result.channel == "relation":
                self._populate_source_from_relation()
        self._refresh_busy()
        if not self._closed:
            self.root.after(40, self._pump)

    def _refresh_busy(self) -> None:
        try:
            busy = self.controller.is_busy()
        except Exception:
            busy = False
        self.busy_label.configure(text="Working… (service worker)" if busy else "Idle")
        for button in self._buttons:
            try:
                button.configure(state="disabled" if busy else "normal")
            except tk.TclError:
                pass

    def _set_status(self, message: str, *, error: bool = False) -> None:
        self.status_label.configure(text=message, fg="#9a1b1b" if error else "#333333")

    def _set_review_action_status(self, snapshot: dict) -> None:
        action = snapshot.get("last_action") or {}
        kind = action.get("kind")
        result = action.get("result") or {}
        if kind == "approve":
            approval = result.get("approval") or {}
            self._set_status(
                f"Approved group {action.get('group_id')} (state {result.get('group_state')}); "
                f"approval_id {approval.get('approval_id')}. Admission is still a separate explicit action.")
        elif kind == "defer":
            self._set_status(f"Deferred group {action.get('group_id')} (state {result.get('group_state')}).")
        elif kind == "reject":
            self._set_status(f"Rejected group {action.get('group_id')} (state {result.get('group_state')}); "
                             "the rejected group is locked until reopened.")
        elif kind == "reopen":
            self._set_status(f"Reopened group {action.get('group_id')} (generation "
                             f"{result.get('review_generation')}, state {result.get('group_state')}).")
        elif kind == "edit":
            self._set_status(
                f"Edit committed: new proposal revision {result.get('proposal_revision')}; "
                f"invalidated approvals: {result.get('invalidated_approvals')}.")
        elif kind == "admit":
            if result.get("receipt"):
                self._set_status(
                    f"Admission committed explicitly: receipt {result.get('receipt', {}).get('receipt_id')}.")
            else:
                self._set_status(f"Admission conflict: {result.get('code', 'unknown')}; no new receipt.",
                                 error=True)

    # -- snapshot application -----------------------------------------------------
    def _apply_snapshot(self, snapshot: dict) -> None:
        workspace = snapshot.get("workspace_label") or "PRIMS Synthetic Workspace"
        store = snapshot.get("store") or {}
        self.store_label.configure(
            text=f"{workspace} | store {store.get('store_id')} | interface {store.get('interface_revision')} | "
                 f"schema {store.get('schema_digest')}")
        limitations = snapshot.get("limitations") or []
        if limitations:
            self.limitations_label.configure(text="Limitations: " + " • ".join(limitations))
        self._update_scenarios(snapshot.get("scenarios") or [])
        self._update_source_tree(snapshot)
        self._update_review(snapshot)
        self._update_explore(snapshot)
        self._update_feedback(snapshot)

    def _update_scenarios(self, scenarios: list[dict]) -> None:
        ids = [s.get("scenario_id") for s in scenarios]
        if ids != self._scenario_ids:
            self._scenario_ids = ids
            self._scenario_display = {
                s.get("scenario_id"): f"{s.get('title')} ({s.get('scenario_id')})" for s in scenarios}
            self.scenario_combo.configure(values=[self._scenario_display[i] for i in ids])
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
                    desc = (f"{scenario.get('description', '')}\nExact supported note text:\n"
                            f"{scenario.get('note_text', '')}")
                    break
        self.scenario_desc_label.configure(text=desc)

    def _update_source_tree(self, snapshot: dict) -> None:
        search = snapshot.get("source_search")
        items = search.get("items", []) if isinstance(search, dict) else snapshot.get("sources", [])
        self._source_items = {}
        for child in self.source_tree.get_children():
            self.source_tree.delete(child)
        for index, item in enumerate(items):
            iid = f"src-{index}"
            self._source_items[iid] = item
            preview = item.get("preview")
            if preview is None:
                preview = (item.get("text") or "")[:200]
            self.source_tree.insert("", "end", iid=iid, values=(
                item.get("source_id"), item.get("revision"), str(preview).replace("\n", " ")))
        if isinstance(search, dict):
            coverage = search.get("coverage") or {}
            self.search_info.configure(
                text=f"Search mode={search.get('mode')} truncated={search.get('truncated')} "
                     f"projection_lag={search.get('projection_lag')} coverage={json.dumps(coverage, ensure_ascii=False)}")
        else:
            next_seq = snapshot.get("source_next_after_seq")
            self.search_info.configure(
                text=("Saved note list (ordered by recorded_seq); load more is "
                      + ("available." if next_seq is not None else "not needed.")))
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

    def _render_source_detail(self, view: dict) -> None:
        self._set_text(self.source_detail, self._source_detail_text(view))

    @staticmethod
    def _source_detail_text(view: dict) -> str:
        lines = [
            f"source_id: {view.get('source_id')}",
            f"revision: {view.get('revision')} (latest: {view.get('is_latest')}, "
            f"latest_revision: {view.get('latest_revision')})",
            f"language: {view.get('language')} | channel: {view.get('channel')} | "
            f"clock_status: {view.get('clock_status')} | captured_at: {view.get('captured_at')}",
            f"text_sha256: {view.get('text_sha256')}",
            "--- EXACT SOURCE TEXT ---",
            view.get("text", ""),
        ]
        return "\n".join(lines)

    # -- Stream handlers ----------------------------------------------------------
    def _on_save_note(self) -> None:
        text = self._get_text(self.note_text)
        token = self.controller.save_note(text)
        if token is None:
            self._set_status("A capture is already running; the note was preserved.", error=True)
        else:
            self._set_status("Saving note through the capture service…")

    def _on_refresh_sources(self) -> None:
        if self.controller.refresh_sources() is None:
            self._set_status("A task is already running.", error=True)

    def _on_load_more_sources(self) -> None:
        if self.controller.load_more_sources() is None:
            self._set_status("A task is already running.", error=True)

    def _on_search_sources(self) -> None:
        query = self.source_query.get()
        if self.controller.search_sources(query) is None:
            self._set_status("A task is already running.", error=True)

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

    def _on_open_source(self) -> None:
        source_id = self.source_id_entry.get().strip()
        rev_text = self.source_rev_entry.get().strip()
        revision = int(rev_text) if rev_text.isdigit() else None
        if self.controller.open_source(source_id, revision) is None:
            self._set_status("A task is already running.", error=True)

    # -- Review handlers ----------------------------------------------------------
    def _on_open_review(self) -> None:
        request_id = self.request_id_entry.get().strip()
        if self.controller.open_review(request_id) is None:
            self._set_status("A task is already running.", error=True)

    def _on_refresh_review(self) -> None:
        if self.controller.refresh_review() is None:
            self._set_status("A task is already running.", error=True)

    def _on_capture_scenario(self) -> None:
        sid = self._selected_scenario_id()
        snapshot = self._snapshot or {}
        scenario = next((s for s in snapshot.get("scenarios", [])
                         if s.get("scenario_id") == sid), None)
        if scenario is None:
            self._set_status("Choose a supported synthetic scenario first.", error=True)
            return
        token = self.controller.save_note(scenario.get("note_text", ""))
        if token is None:
            self._set_status("A capture is already running.", error=True)
        else:
            self._set_status("Capturing the exact supported synthetic scenario note…")

    def _on_request_fixture(self) -> None:
        sid = self._selected_scenario_id()
        if not sid:
            self._set_status("Choose a supported synthetic scenario first.", error=True)
            return
        if self.controller.request_fixture_proposal(sid) is None:
            self._set_status("A task is already running.", error=True)

    def _selected_group(self) -> dict | None:
        if not self._snapshot:
            return None
        review = self._snapshot.get("review") or {}
        batch = review.get("batch") or {}
        gid = self._current_group_id
        for group in batch.get("groups", []):
            if group.get("group_id") == gid:
                return group
        return None

    def _update_review(self, snapshot: dict) -> None:
        review = snapshot.get("review")
        if not isinstance(review, dict):
            self.proposal_info_label.configure(text="No review loaded.")
            for child in self.group_tree.get_children():
                self.group_tree.delete(child)
            return
        batch = review.get("batch") or {}
        source = review.get("source") or {}
        if batch.get("request_id") and not self.request_id_entry.get().strip():
            self.request_id_entry.insert(0, str(batch.get("request_id")))
        self.proposal_info_label.configure(
            text=(f"{review.get('label', 'SYNTHETIC FIXTURE PROPOSAL')} | request {batch.get('request_id')} | "
                  f"proposal {batch.get('proposal_id')} | revision {batch.get('proposal_revision')} | "
                  f"source {source.get('source_id')} revision {source.get('revision')}"))
        groups = batch.get("groups", [])
        ids = [g.get("group_id") for g in groups]
        if self._current_group_id not in ids:
            self._current_group_id = (
                snapshot.get("selected_group_id") if snapshot.get("selected_group_id") in ids
                else (ids[0] if ids else None))
        for child in self.group_tree.get_children():
            self.group_tree.delete(child)
        for group in groups:
            self.group_tree.insert("", "end", iid=group.get("group_id"), values=(
                group.get("group_key"), group.get("group_state"),
                f"{len(group.get('codes', []))} review code(s)"))
        if self._current_group_id in ids:
            self.group_tree.selection_set(self._current_group_id)
            self.group_tree.focus(self._current_group_id)
        self._render_review_detail()

    def _render_review_detail(self) -> None:
        snapshot = self._snapshot or {}
        review = snapshot.get("review")
        if not isinstance(review, dict):
            self._set_text(self.review_detail, "No review loaded.")
            return
        batch = review.get("batch") or {}
        source = review.get("source") or {}
        group = self._selected_group()
        lines = [
            review.get("label", "SYNTHETIC FIXTURE PROPOSAL — DEV ONLY"),
            f"request_id: {batch.get('request_id')}",
            f"proposal_id: {batch.get('proposal_id')} | proposal_revision: {batch.get('proposal_revision')}",
            f"source_id: {source.get('source_id')} | exact source revision: {source.get('revision')}",
            "--- ORIGINAL SOURCE TEXT (exact revision) ---",
            source.get("text", ""),
            "--- UNRESOLVED MENTIONS ---",
            json.dumps(batch.get("unresolved", []), ensure_ascii=False, indent=2),
        ]
        if group:
            gid = group.get("group_id")
            approval = (snapshot.get("approval_ids") or {}).get(gid)
            lines += [
                "--- SELECTED GROUP ---",
                f"group_id: {gid} | group_key: {group.get('group_key')} | "
                f"group_state: {group.get('group_state')} | generation: {group.get('review_generation')}",
                f"group_digest: {group.get('group_digest')}",
                f"in-session approval_id: {approval or '(none in this session)'}",
                "review acknowledgments: " + json.dumps(group.get("codes", []), ensure_ascii=False),
                "base: " + json.dumps(group.get("base", {}), ensure_ascii=False, indent=2),
                "pins: " + json.dumps(group.get("pins", []), ensure_ascii=False, indent=2),
                "group structure, operations, anchors and field evidence:",
                json.dumps(group.get("group", {}), ensure_ascii=False, indent=2),
            ]
            if group.get("group_state") == "blocked":
                lines.append(
                    "BLOCKED: ReviewBatch exposes the blocked state but not every persisted "
                    "blocking diagnostic. The interface does not fabricate a reason; inspect the "
                    "selected group and use the service diagnostics through the integration tests "
                    "or a future interface when available.")
        else:
            lines.append("No group selected.")
        self._set_text(self.review_detail, "\n".join(lines))
        self._update_review_editor(group)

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
        for child in self.ack_frame.winfo_children():
            child.destroy()
        self._ack_vars = []
        self._ack_codes = [dict(c) for c in codes if isinstance(c, dict)]
        if not self._ack_codes:
            ttk.Label(self.ack_frame, text="(no review acknowledgments for this group)").pack(anchor="w")
            return
        for code in self._ack_codes:
            var = tk.BooleanVar(value=False)
            self._ack_vars.append(var)
            label = f"{code.get('code')} @ {code.get('path')}"
            ttk.Checkbutton(self.ack_frame, text=label, variable=var).pack(anchor="w")

    def _acknowledged_selection(self) -> list[dict]:
        return [dict(code) for code, var in zip(self._ack_codes, self._ack_vars) if var.get()]

    def _on_group_tree_select(self, _event=None) -> None:
        selection = self.group_tree.selection()
        if not selection:
            return
        self._current_group_id = selection[0]
        self._render_review_detail()

    def _on_reload_json(self) -> None:
        self._review_editor_key = None
        group = self._selected_group()
        if group:
            self._update_review_editor(group)

    def _on_approve(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        if self.controller.approve_group(group["group_id"], self._acknowledged_selection()) is None:
            self._set_status("A task is already running.", error=True)

    def _on_defer(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        if self.controller.defer_group(group["group_id"], self._acknowledged_selection()) is None:
            self._set_status("A task is already running.", error=True)

    def _on_reject(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        if self.controller.reject_group(group["group_id"], self.review_reason.get()) is None:
            self._set_status("A task is already running.", error=True)

    def _on_reopen(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        if self.controller.reopen_group(group["group_id"], self.review_reason.get()) is None:
            self._set_status("A task is already running.", error=True)

    def _on_admit(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        if self.controller.admit_group(group["group_id"]) is None:
            self._set_status("A task is already running.", error=True)

    def _on_apply_summary_edit(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        new_group = json.loads(json.dumps(group.get("group") or {}))
        new_group["summary"] = self.edit_summary.get()
        if self.controller.edit_group(group["group_id"], new_group) is None:
            self._set_status("A task is already running.", error=True)

    def _on_apply_json_edit(self) -> None:
        group = self._selected_group()
        if not group:
            self._set_status("Select a group first.", error=True)
            return
        text = self._get_text(self.group_json_editor)
        try:
            new_group = json.loads(text)
        except Exception:
            self._set_status("The structured editor does not contain valid JSON; your text is preserved.",
                             error=True)
            return
        if not isinstance(new_group, dict):
            self._set_status("The structured editor must contain a JSON object; your text is preserved.",
                             error=True)
            return
        if self.controller.edit_group(group["group_id"], new_group) is None:
            self._set_status("A task is already running.", error=True)

    # -- Explore handlers ---------------------------------------------------------
    def _on_find_candidates(self) -> None:
        type_keys = [x.strip() for x in self.candidate_types.get().split(",") if x.strip()]
        if self.controller.find_candidates(
                self.candidate_mention.get(), type_keys=type_keys or None) is None:
            self._set_status("A task is already running.", error=True)

    def _update_explore(self, snapshot: dict) -> None:
        search = snapshot.get("candidate_search")
        if isinstance(search, dict):
            self.candidate_coverage.configure(
                text=(f"Candidate search mode={search.get('mode')} truncated={search.get('truncated')} "
                      f"scan_capped={search.get('scan_capped')} coverage="
                      f"{json.dumps(search.get('coverage', {}), ensure_ascii=False)}"))
            self._candidate_items = {}
            for child in self.candidate_tree.get_children():
                self.candidate_tree.delete(child)
            for index, item in enumerate(search.get("items", [])):
                iid = f"cand-{index}"
                self._candidate_items[iid] = item
                self.candidate_tree.insert("", "end", iid=iid, values=(
                    item.get("label"), item.get("type"), item.get("match_basis"),
                    item.get("object_id")))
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
                    values=(rev.get("revision"), rev.get("revision_kind"), rev.get("label")))
            self._set_text(self.record_detail, json.dumps(record, ensure_ascii=False, indent=2))
        relation = snapshot.get("selected_relation")
        if isinstance(relation, dict):
            self.relation_id_entry.delete(0, "end")
            self.relation_id_entry.insert(0, str(relation.get("relation_id") or ""))
            self._set_text(self.relation_detail, json.dumps(relation, ensure_ascii=False, indent=2))
        known = snapshot.get("known_relations") or []
        known_records = snapshot.get("known_records") or []
        if known_records and not self.record_id_entry.get().strip():
            self.record_id_entry.insert(0, str(known_records[0].get("record_id") or ""))
        if known and not self.relation_id_entry.get().strip():
            self.relation_id_entry.insert(0, str(known[0].get("relation_id") or ""))
        existing_known = {self.known_relations_tree.item(i, "values")[0]
                          for i in self.known_relations_tree.get_children()}
        for rel in known:
            rid = rel.get("relation_id")
            if rid and rid not in existing_known:
                self.known_relations_tree.insert("", "end", iid=f"known-{rid}",
                                                 values=(rid, rel.get("rel_type")))
                existing_known.add(rid)
        current = snapshot.get("current_source")
        if isinstance(current, dict):
            self.explore_source_id_entry.delete(0, "end")
            self.explore_source_id_entry.insert(0, str(current.get("source_id") or ""))
            self.explore_source_rev_entry.delete(0, "end")
            self.explore_source_rev_entry.insert(0, str(current.get("revision") or ""))
            self._set_text(self.explore_source_detail, self._source_detail_text(current))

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
            self._set_status("A task is already running.", error=True)

    def _on_open_record(self) -> None:
        if self.controller.open_record(self.record_id_entry.get().strip()) is None:
            self._set_status("A task is already running.", error=True)

    def _on_record_revision_select(self, _event=None) -> None:
        selection = self.record_revisions_tree.selection()
        if not selection:
            return
        try:
            revision = int(self.record_revisions_tree.item(selection[0], "values")[0])
        except Exception:
            return
        if self.controller.open_record(self.record_id_entry.get().strip(), revision=revision) is None:
            self._set_status("A task is already running.", error=True)

    def _on_known_relation_select(self, _event=None) -> None:
        selection = self.known_relations_tree.selection()
        if not selection:
            return
        relation_id = self.known_relations_tree.item(selection[0], "values")[0]
        self.relation_id_entry.delete(0, "end")
        self.relation_id_entry.insert(0, relation_id)

    def _on_open_relation(self) -> None:
        if self.controller.open_relation(self.relation_id_entry.get().strip()) is None:
            self._set_status("A task is already running.", error=True)

    def _populate_source_from_record(self) -> None:
        record = (self._snapshot or {}).get("selected_record") or {}
        self._populate_source_from_evidence(record.get("evidence") or {}, "record")

    def _populate_source_from_relation(self) -> None:
        relation = (self._snapshot or {}).get("selected_relation") or {}
        self._populate_source_from_evidence(relation.get("evidence") or {}, "relation")

    def _populate_source_from_evidence(self, evidence: dict, target: str) -> None:
        for path, entry in sorted(evidence.items()):
            if not isinstance(entry, dict):
                continue
            source = entry.get("source")
            if isinstance(source, dict) and source.get("source_id"):
                self.explore_source_id_entry.delete(0, "end")
                self.explore_source_id_entry.insert(0, str(source.get("source_id")))
                self.explore_source_rev_entry.delete(0, "end")
                self.explore_source_rev_entry.insert(0, str(source.get("revision") or ""))
                self._set_status(f"Source reference populated from {target} evidence path {path}.")
                return

    def _on_open_explore_source(self) -> None:
        source_id = self.explore_source_id_entry.get().strip()
        rev_text = self.explore_source_rev_entry.get().strip()
        revision = int(rev_text) if rev_text.isdigit() else None
        if self.controller.open_source(source_id, revision) is None:
            self._set_status("A task is already running.", error=True)

    # -- Feedback handlers --------------------------------------------------------
    def _update_feedback(self, snapshot: dict) -> None:
        feedback = snapshot.get("feedback") or {}
        comments = feedback.get("comments") or []
        lines = []
        for comment in comments:
            lines.append(
                f"[{comment.get('comment_id')}] target={comment.get('target_label')} "
                f"ref={comment.get('target_reference') or '(none)'}\n{comment.get('text')}")
        self._set_text(self.feedback_comments, "\n\n".join(lines))
        responses = feedback.get("responses") or []
        rlines = []
        for response in responses:
            rlines.append(
                f"[{response.get('kind')}] {response.get('title')}\n{response.get('text')}\n"
                f"{response.get('disclosure')}")
        self._set_text(self.feedback_transcript, "\n\n".join(rlines))

    def _feedback_target_kind(self) -> str:
        label = self.feedback_target_combo.get()
        for kind in TARGET_KINDS:
            if _TARGET_LABELS[kind] == label:
                return kind
        return "proposal"

    def _on_add_comment(self) -> None:
        text = self._get_text(self.feedback_text)
        token = self.controller.add_feedback(
            self._feedback_target_kind(), self.feedback_target_ref.get(), text)
        if token is None:
            self._set_status("A task is already running.", error=True)
        else:
            self._last_feedback_submitted = text

    def _on_simulate_feedback(self) -> None:
        if self.controller.simulate_feedback() is None:
            self._set_status("A task is already running.", error=True)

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
