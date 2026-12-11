"""Optional minimal Tk screen over the shared domain service (exploration only).

The UI holds no database handle of its own and runs no SQL: every action is a
service call that commits or fails atomically, so no transaction spans user
review. The proposal button runs the deterministic local fixture, NOT AI.
Work runs synchronously on the Tk thread (acceptable at fixture scale only).
"""

from __future__ import annotations

import json
import logging
import tkinter as tk
import uuid
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from . import diagnostics, fixture_model, recovery, service
from .store import PrimsError, Store


def from_tk(text: str) -> str:
    """Join UTF-16 surrogate pairs some Tk builds return for astral characters.
    Lone surrogates are left unchanged so the service rejects them as a typed outcome."""
    try:
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
    except UnicodeDecodeError:
        return text


def _short(text: str, n: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


class App:
    def __init__(self, root: tk.Misc, store: Store, actor: str, domain_label: str):
        self.root, self.store, self.actor = root, store, actor
        self.domain_label = domain_label
        self.domain_id = service.domain_by_label(store, domain_label)
        self.source_id = None
        self.review = None
        self.op_ids = {}  # (proposal_id, revision, group_key) -> operation id reused on retry
        self.records = {}
        self.last_result = None
        root.report_callback_exception = self.on_callback_exception  # no raw traceback to stderr
        self._build()
        self.refresh_sources()
        self.refresh_system()

    # ------------------------------------------------------------ plumbing
    def call(self, label, fn, *args, **kwargs):
        """Run one service call; show typed outcome. Typed failures never raise into Tk;
        unexpected ones reach on_callback_exception."""
        try:
            with diagnostics.operation("ui", f"ui_{label.lower()}"):
                res = fn(*args, **kwargs)
        except PrimsError as exc:
            self.last_result = exc.as_dict()
            self.set_status(f"{label}: {exc.outcome} ({exc.code}) — {exc.message}", error=True)
            return None
        self.last_result = res
        return res

    def on_callback_exception(self, exc_type, exc, tb):
        """Tk callback failure: sanitized diagnostic event plus an honest status line."""
        ref = getattr(exc, "_prims_diag_corr", None)
        diagnostics.event(logging.ERROR, "ui", "ui.callback_exception", outcome="unknown",
                          code="unexpected_exception", parent=ref, **diagnostics.exception_fields(exc))
        self.last_result = {"outcome": "unknown", "code": "unexpected_exception"}
        self.set_status(f"Unexpected error ({type(exc).__name__}, ref {(ref or 'none')[-8:]}): outcome "
                        "unknown. Check Records/System before retrying.", error=True)

    def set_status(self, msg: str, error: bool = False):
        self.status_var.set(msg)
        self.status.configure(foreground="#a00" if error else "#060")

    @staticmethod
    def _set_text(widget: tk.Text, content: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.configure(state="disabled")

    # ------------------------------------------------------------ layout
    def _build(self):
        ident = self.store.identity()
        self.root.title(f"PRIMS DS-12 prototype — {self.domain_label}")
        role = ident["role"]
        banner = (f"store {ident['store_id'][-8:]} · instance {ident['store_instance_id'][-8:]} · "
                  f"role {role} · domain {self.domain_label} · actor {self.actor}")
        ttk.Label(self.root, text=banner).pack(fill="x", padx=6, pady=(6, 0))
        if not self.store.writable:
            ttk.Label(self.root, foreground="#a00",
                      text="Restore inspection: read-only, not promoted. Capture/review/admission disabled."
                      ).pack(fill="x", padx=6)
        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self._build_stream(nb)
        self._build_review(nb)
        self._build_records(nb)
        self._build_system(nb)
        self.status_var = tk.StringVar(value="ready")
        self.status = ttk.Label(self.root, textvariable=self.status_var, anchor="w")
        self.status.pack(fill="x", padx=6, pady=(0, 6))
        self.write_buttons = [self.save_btn, self.request_btn, self.approve_btn, self.admit_btn,
                              self.reject_btn]
        if not self.store.writable:
            for b in self.write_buttons:
                b.state(["disabled"])

    def _build_stream(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="Stream")
        ttk.Label(f, text="Note (saved as-is before any proposal):").pack(anchor="w")
        self.note_text = tk.Text(f, height=6, wrap="word")
        self.note_text.pack(fill="x")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Captured at (ISO, explicit offset; blank = unknown):").pack(side="left")
        self.captured_var = tk.StringVar(value=datetime.now().astimezone().isoformat(timespec="seconds"))
        ttk.Entry(row, textvariable=self.captured_var, width=28).pack(side="left", padx=4)
        self.save_btn = ttk.Button(row, text="Save note", command=self.save_note)
        self.save_btn.pack(side="left")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=4)
        self.note_search_var = tk.StringVar()
        ttk.Entry(row2, textvariable=self.note_search_var, width=30).pack(side="left")
        ttk.Button(row2, text="Search notes", command=self.refresh_sources).pack(side="left", padx=4)
        self.sources = ttk.Treeview(f, columns=("rev", "captured", "text"), show="headings", height=10)
        for col, w in (("rev", 40), ("captured", 170), ("text", 520)):
            self.sources.heading(col, text=col)
            self.sources.column(col, width=w, stretch=(col == "text"))
        self.sources.pack(fill="both", expand=True)
        self.sources.bind("<<TreeviewSelect>>", lambda e: self._on_source_selected())
        self.source_info = ttk.Label(f, text="", anchor="w", justify="left")
        self.source_info.pack(fill="x")

    def _build_review(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="Review")
        ttk.Label(f, foreground="#a60",
                  text="Proposal source: deterministic local fixture — NOT an AI model.").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Candidate terms (comma separated):").pack(side="left")
        self.terms_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.terms_var, width=40).pack(side="left", padx=4)
        self.request_btn = ttk.Button(row, text="Request fixture proposal", command=self.request_proposal)
        self.request_btn.pack(side="left")
        ttk.Button(row, text="Reload latest proposal", command=self.reload_proposal).pack(side="left", padx=4)
        self.groups = tk.Listbox(f, height=5, exportselection=False)
        self.groups.pack(fill="x")
        self.groups.bind("<<ListboxSelect>>", lambda e: self._show_group())
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=4)
        self.approve_btn = ttk.Button(row2, text="Approve shown group", command=self.approve)
        self.admit_btn = ttk.Button(row2, text="Admit approved group", command=self.admit)
        self.reject_btn = ttk.Button(row2, text="Reject group", command=self.reject)
        for b in (self.approve_btn, self.admit_btn, self.reject_btn):
            b.pack(side="left", padx=2)
        self.group_detail = tk.Text(f, height=16, wrap="word", state="disabled")
        self.group_detail.pack(fill="both", expand=True)

    def _build_records(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="Records")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=4)
        self.query_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.query_var, width=30).pack(side="left")
        ttk.Button(row, text="Query", command=self.run_query).pack(side="left", padx=4)
        self.objects = ttk.Treeview(f, columns=("type", "label", "rev"), show="headings", height=8)
        for col, w in (("type", 160), ("label", 360), ("rev", 50)):
            self.objects.heading(col, text=col)
            self.objects.column(col, width=w)
        self.objects.pack(fill="x")
        self.objects.bind("<<TreeviewSelect>>", lambda e: self._show_record())
        self.record_detail = tk.Text(f, height=14, wrap="word", state="disabled")
        self.record_detail.pack(fill="both", expand=True)

    def _build_system(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="System")
        ttk.Button(f, text="Refresh", command=self.refresh_system).pack(anchor="w")
        self.system_text = tk.Text(f, height=12, wrap="word", state="disabled")
        self.system_text.pack(fill="both", expand=True)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="New backup directory:").pack(side="left")
        self.backup_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.backup_var, width=50).pack(side="left", padx=4)
        ttk.Button(row, text="Back up", command=self.backup).pack(side="left")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=4)
        ttk.Label(row2, text="Restore from:").pack(side="left")
        self.restore_src_var = tk.StringVar()
        ttk.Entry(row2, textvariable=self.restore_src_var, width=30).pack(side="left", padx=4)
        ttk.Label(row2, text="into new:").pack(side="left")
        self.restore_dst_var = tk.StringVar()
        ttk.Entry(row2, textvariable=self.restore_dst_var, width=30).pack(side="left", padx=4)
        ttk.Button(row2, text="Restore for inspection", command=self.restore).pack(side="left")

    # ------------------------------------------------------------ Stream
    def save_note(self):
        text = from_tk(self.note_text.get("1.0", "end-1c"))
        literal = from_tk(self.captured_var.get().strip()) or None
        res = self.call("Save", service.capture_source, self.store, self.actor, self.domain_id, text, literal,
                        "tk")
        if res is None:
            return None  # draft stays in the editor; status says NOT saved
        self.note_text.delete("1.0", "end")
        self.set_status(f"Durably saved {res['source_id']} (offset {res['captured_offset']})")
        self.refresh_sources()
        self.select_source(res["source_id"])
        return res

    def refresh_sources(self):
        term = from_tk(self.note_search_var.get().strip())
        if term:
            res = self.call("Search", service.search_sources, self.store, self.actor, self.domain_id, term)
        else:
            res = self.call("List", service.recent_sources, self.store, self.actor, self.domain_id)
        self.sources.delete(*self.sources.get_children())
        for item in (res or {"items": []})["items"]:
            self.sources.insert("", "end", iid=item["source_id"],
                                values=(item["revision"], item["captured_literal"] or "unknown",
                                        _short(item["text"])))

    def select_source(self, source_id: str):
        if self.sources.exists(source_id):
            self.sources.selection_set(source_id)
        self.source_id = source_id
        self._on_source_selected(source_id)

    def _on_source_selected(self, source_id=None):
        sel = self.sources.selection()
        self.source_id = source_id or (sel[0] if sel else None)
        if not self.source_id:
            return
        st = self.call("Status", service.source_status, self.store, self.actor, self.source_id)
        if st:
            parts = [f"{r['request_id'][-8:]}:{r['status']}"
                     + (f" proposals={len(r['proposals'])}" if r["proposals"] else "")
                     + (f" held={r['held_responses']}" if r["held_responses"] else "")
                     for r in st["requests"]]
            self.source_info.configure(text=f"{self.source_id} rev {st['current_revision']} · "
                                            + ("; ".join(parts) or "raw only, no proposal requested"))

    # ------------------------------------------------------------ Review
    def request_proposal(self):
        if not self.source_id:
            self.set_status("Select a saved note first", error=True)
            return None
        terms = [t.strip() for t in from_tk(self.terms_var.get()).replace("，", ",").split(",") if t.strip()]
        req = self.call("Request", service.request_proposal, self.store, self.actor, self.source_id, terms)
        if req is None:
            return None
        raw = fixture_model.propose(req["context"])
        if raw is None:
            self.set_status("Fixture produced no proposal; note stays raw-only (request remains pending)")
            self._on_source_selected(self.source_id)
            return None
        res = self.call("Proposal", service.ingest_response, self.store, self.actor, req["request_id"], raw)
        self._on_source_selected(self.source_id)
        if res is None or res.get("outcome") != "proposal_ready":
            if res is not None:
                self.set_status(f"Response {res['outcome']} ({res.get('code')}); nothing admitted", error=True)
            return res
        if res.get("review") is None:  # committed, but this actor may not open the review view
            self.set_status(f"Proposal {res['proposal_id']} saved; review needs a 'review' permission")
            return res
        self.show_review(res["review"])
        self.set_status(f"Proposal {res['proposal_id']} ready for review")
        return res

    def reload_proposal(self):
        if not self.source_id:
            return None
        st = self.call("Status", service.source_status, self.store, self.actor, self.source_id)
        props = [p for r in (st or {"requests": []})["requests"] for p in r["proposals"]]
        if not props:
            self.set_status("No proposal for this note")
            return None
        rv = self.call("Review", service.review, self.store, self.actor, props[-1]["proposal_id"])
        if rv:
            self.show_review(rv)
        return rv

    def show_review(self, review: dict):
        self.review = review
        self.groups.delete(0, "end")
        for g in review["groups"]:
            self.groups.insert("end", f"{g['group_key']} · {g['disposition']} · "
                                      f"{'approved' if g['approved'] else 'not approved'} · "
                                      f"{g['digest'][:19]}… · {_short(g['summary'], 40)}")
        if review["groups"]:
            self.groups.selection_set(0)
        self._show_group()

    def selected_group(self):
        if not self.review:
            return None
        sel = self.groups.curselection()
        return self.review["groups"][sel[0]] if sel else None

    def _show_group(self):
        g = self.selected_group()
        if g is None:
            return
        body = {"proposal": f"{self.review['proposal_id']} rev {self.review['revision']}",
                "digest": g["digest"], "operations": g["operations"],
                "unresolved (not linked; needs a decision)": self.review["unresolved"]}
        self._set_text(self.group_detail, json.dumps(body, ensure_ascii=False, indent=1))

    def _refresh_review(self):
        rv = self.call("Review", service.review, self.store, self.actor, self.review["proposal_id"])
        if rv:
            keep = self.groups.curselection()
            self.show_review(rv)
            if keep:
                self.groups.selection_clear(0, "end")
                self.groups.selection_set(keep[0])
                self._show_group()

    def approve(self):
        g = self.selected_group()
        if g is None:
            return None
        res = self.call("Approve", service.approve_group, self.store, self.actor, self.review["proposal_id"],
                        self.review["revision"], g["group_key"], g["digest"])  # exactly what is shown
        if res:
            self.set_status(f"Approved {g['group_key']} at digest {res['digest'][:19]}…")
            self._refresh_review()
        return res

    def admit(self):
        g = self.selected_group()
        if g is None:
            return None
        key = (self.review["proposal_id"], self.review["revision"], g["group_key"])
        op = self.op_ids.setdefault(key, f"op-ui-{uuid.uuid4().hex}")
        res = self.call("Admit", service.admit_group, self.store, self.actor, op, *key, g["digest"])
        if res:
            note = " (existing receipt returned, nothing duplicated)" if res.get("replayed_lookup") else ""
            self.set_status(f"Admitted {len(res['created'])} record(s), {len(res['relations'])} relation(s); "
                            f"commit {res['store']['commit_seq']}{note}")
            self._refresh_review()
            self.refresh_system()
        return res

    def reject(self):
        g = self.selected_group()
        if g is None:
            return None
        res = self.call("Reject", service.reject_group, self.store, self.actor, self.review["proposal_id"],
                        g["group_key"])
        if res:
            self.set_status(f"Rejected {g['group_key']}; source note kept")
            self._refresh_review()
        return res

    # ------------------------------------------------------------ Records
    def run_query(self):
        res = self.call("Query", service.query, self.store, self.actor, self.domain_id,
                        from_tk(self.query_var.get().strip()) or None)
        self.objects.delete(*self.objects.get_children())
        self.records = {}
        for item in (res or {"items": []})["items"]:
            self.records[item["object_id"]] = item
            self.objects.insert("", "end", iid=item["object_id"],
                                values=(item["type"], item["label"], item["revision"]))
        if res and res["coverage"]["more"]:
            self.set_status("More results exist; refine the query (page limit reached)")
        return res

    def _show_record(self):
        sel = self.objects.selection()
        if sel:
            self._set_text(self.record_detail,
                           json.dumps(self.records[sel[0]], ensure_ascii=False, indent=1))

    # ------------------------------------------------------------ System
    def refresh_system(self):
        body = {"identity": self.store.identity(), "counts": service.counts(self.store),
                "diagnostics": diagnostics.status()}
        self._set_text(self.system_text, json.dumps(body, ensure_ascii=False, indent=1))

    def backup(self):
        dest = self.backup_var.get().strip()
        if not dest:
            self.set_status("Enter a new backup directory", error=True)
            return None
        res = self.call("Backup", recovery.backup, self.store, self.actor, Path(dest))
        if res:
            self.set_status(f"Backup {res['outcome']}: cutoff {res['cutoff']['commit_seq']}; "
                            f"{res['external_references_not_backed_up']} native reference(s) NOT copied")
        return res

    def restore(self):
        src, dst = self.restore_src_var.get().strip(), self.restore_dst_var.get().strip()
        if not src or not dst:
            self.set_status("Enter backup and new restore directories", error=True)
            return None
        res = self.call("Restore", recovery.restore_inspect, Path(src), Path(dst))
        if res:
            self.set_status(f"Restore {res['outcome']}; not promoted; open it separately to inspect")
        return res

    def close(self):
        try:
            self.store.close()
        finally:
            self.root.destroy()


def run(store_path: Path, actor: str, domain_label: str, close_after_ms: int | None = None) -> dict:
    store = Store.open(store_path)
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        store.close()
        raise PrimsError("unavailable", "no_display", f"Tk cannot start: {exc}")
    try:
        app = App(root, store, actor, domain_label)
    except BaseException:
        root.destroy()
        store.close()
        raise
    root.protocol("WM_DELETE_WINDOW", app.close)
    if close_after_ms:
        root.after(close_after_ms, app.close)
    diagnostics.event(logging.INFO, "ui", "ui.started", role=store.meta.get("role"))
    root.mainloop()
    diagnostics.event(logging.INFO, "ui", "ui.closed")
    return {"outcome": "ui_closed"}
