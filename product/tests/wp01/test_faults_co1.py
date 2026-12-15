"""CO-1: client draft journal and fault injection (interruption, second process, disk full).

Contract sources (the tests assert these, not merely the current implementation):

- DS-12 §18 CO-1: durable capture operation identity across restart; kill after
  commit and before acknowledgement; restart; replay returns the same
  source/revision; a changed payload conflicts.
- R1 engineering acceptance CO-1: the client capture operation id and the
  necessary draft state are persisted in a non-authoritative draft journal
  *before* submission; a crash after commit but before acknowledgement replays
  the same operation instead of duplicating the source.
- DS-09 §3.3 (same id + same payload -> same ack, no second source; same id +
  different payload -> ``CAP_OPERATION_CONFLICT``; identical text under a
  different id -> a distinct source) and §3.5 (store unavailable / disk full ->
  ``CAP_NOT_DURABLE`` with ``durability: "pending"``; crash between commit and
  acknowledgement -> look the operation up).
- DS-12 §8.1/§8.2 (single-transaction capture: a rollback leaves nothing; a
  retry finds no operation and executes normally; ``recorded_seq`` order and
  the ``suspect`` clock rule).
- ``prims.service.capture.DraftJournal`` docstring (binding mismatch is never
  auto-submitted; no credentials; never inside a source repository; a torn
  final line is ignored, never repaired).

Synthetic data only. Every store, journal, child script and SQLite sidecar
lives in a case directory under the external lab root (``PRIMS_LAB_ROOT``).
Disk-full is simulated with ``PRAGMA max_page_count`` on the store
connection; only processes started by these tests are killed.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.service import capture as capture_mod
from prims.service.capture import DraftJournal
from prims.service.facade import PrimsFacade
from prims.store import lifecycle
from tests.support.storekit import session
from tests.support import PRODUCT_ROOT, lab_root, new_case_dir, remove_case_dir, owner_of
from tests.support.storekit import SYNTHETIC_TEXT, FakeClock, synthetic_store

# ---------------------------------------------------------------------------
# Synthetic constants and helpers

SYN_ACTOR = "actor_syn_owner"
SYN_DOMAIN = "dom_syn_personal"
SYN_BINDING = {"store_id": "store_syn_a", "store_instance_id": "inst_syn_a", "lineage_id": "lin_syn_a",
               "domain_id": SYN_DOMAIN, "actor": SYN_ACTOR}
BINDING_KEYS = {"store_id", "store_instance_id", "lineage_id", "domain_id", "actor"}
CREDENTIAL_FRAGMENTS = ("token", "password", "passwd", "secret", "credential", "cookie", "api_key", "apikey",
                        "bearer", "private_key")
LARGE_TEXT = "界" * 20000  # exactly at the capture text limit (20000 scalars, 60000 UTF-8 bytes)


def syn_request(op_id: str, text: str = SYNTHETIC_TEXT, **overrides: Any) -> dict:
    req = {"capture_operation_id": op_id, "actor": SYN_ACTOR, "domain_id": SYN_DOMAIN, "channel": "quick_note",
           "captured_at": "2026-12-11T09:30:00+09:00",
           "original": {"encoding": "UTF-8", "language": "zh-Hans+en", "normalization": "none", "text": text}}
    req.update(overrides)
    return req


def binding_for(kit) -> dict:
    """The CO-1 binding a client derives from the open store (same shape as the developer CLI)."""
    st = kit.facade.status(actor=owner_of(kit.facade))
    return {"store_id": st["store_id"], "store_instance_id": st["store_instance_id"], "lineage_id": st["lineage_id"],
            "domain_id": kit.domain, "actor": kit.actor}


def scalar(kit, sql: str, *args: Any) -> Any:
    """Read-only inspection through the open store connection."""
    return session(kit.facade.store).conn.execute(sql, args).fetchone()[0]


def source_count(kit) -> int:
    return scalar(kit, "SELECT count(*) FROM source_capture")


def capture_op_count(kit, op_id: str) -> int:
    return scalar(kit, "SELECT count(*) FROM operation WHERE operation_kind = 'capture' AND operation_id = ?", op_id)


def canon(value: Any) -> str:
    return canonical.canonical_text(value)


def get_op(kit, op_id: str) -> dict:
    return kit.facade.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture", operation_id=op_id)


def journal_lines(path: Path) -> list[bytes]:
    return [line for line in path.read_bytes().split(b"\n") if line]


def all_keys_and_strings(value: Any, keys: list, strings: list) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            keys.append(k)
            all_keys_and_strings(v, keys, strings)
    elif isinstance(value, list):
        for v in value:
            all_keys_and_strings(v, keys, strings)
    elif isinstance(value, str):
        strings.append(value)


def host_path_forms(*paths: Path) -> list[str]:
    out = set()
    for p in (*paths, PRODUCT_ROOT, lab_root(), Path.home()):
        s = str(p)
        out.update({s, s.replace("\\", "/")})
    return sorted(out, key=len, reverse=True)


def scrub(data: bytes, *paths: Path) -> str:
    """Child output for failure messages, with host paths replaced (no host path leaves a message)."""
    text = data.decode("utf-8", "replace")
    for form in host_path_forms(*paths):
        text = text.replace(form, "<path>")
    return text[-1500:]


def reopen_after_child(kit, timeout: float = 10.0) -> PrimsFacade:
    """Open the store after a child process ended; the OS may release the child's lock with a short delay."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            kit.facade = PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
            return kit.facade
        except PrimsError as exc:
            if exc.code != "STORE_LOCKED" or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


# ---------------------------------------------------------------------------
# Child process (written into the lab case directory; never into the repository)

CHILD_SOURCE = r'''
"""Synthetic CO-1 fault-injection child process (generated by test_faults_co1)."""
import json
import os
import sys
import time
from datetime import datetime


def _binding(facade, request):
    st = facade.store.identity  # as the CLI does: kernel identity, not the Owner-only status
    return {"store_id": st.store_id, "store_instance_id": st.store_instance_id,
            "lineage_id": st.lineage_id, "domain_id": request["domain_id"], "actor": request["actor"]}


def main():
    with open(sys.argv[1], encoding="utf-8") as fh:
        cfg = json.load(fh)
    from prims.core.errors import PrimsError
    from prims.service import capture as cap
    from prims.service.facade import PrimsFacade

    fixed = datetime.fromisoformat(cfg["clock"])
    mode = cfg["mode"]

    def open_store():
        return PrimsFacade.open(cfg["store_dir"], dev_root=cfg["dev_root"], clock=lambda: fixed)

    if mode == "race":
        deadline = time.monotonic() + 30
        while not os.path.exists(cfg["go"]):
            if time.monotonic() > deadline:
                return 4
            time.sleep(0.01)
        locked = 0
        while True:
            try:
                facade = open_store()
            except PrimsError as exc:
                if exc.code != "STORE_LOCKED" or time.monotonic() > deadline:
                    print(json.dumps({"error": exc.code}))
                    return 3
                locked += 1
                time.sleep(0.02)
                continue
            try:
                result = facade.capture_source(cfg["request"])
                time.sleep(cfg.get("hold_seconds", 0.3))
            finally:
                facade.close()
            print(json.dumps({"result": result, "locked_attempts": locked}, sort_keys=True))
            return 0

    facade = open_store()
    if mode == "hold":
        sys.stdout.write("READY\n")
        sys.stdout.flush()
        time.sleep(cfg.get("hold_seconds", 120))
        facade.close()
        return 0

    request = cfg["request"]
    binding = _binding(facade, request)
    journal = cap.DraftJournal(cfg["journal"])
    draft_id = journal.stage(request, binding)

    if mode == "intent_then_die":
        def submit(req):
            os._exit(19)  # no Store call yet
    elif mode == "commit_then_die":
        def submit(req):
            facade.capture_source(req)   # COMMIT has returned
            os._exit(17)                 # crash before the ack is returned, recorded or printed
    elif mode == "die_before_commit":
        from tests.support.storekit import session
        # small page cache: uncommitted pages may spill into the WAL before the crash
        session(facade.store).conn.execute("PRAGMA cache_size=1")
        original = cap._insert_source

        def dying_insert(ctx, *args, **kwargs):
            original(ctx, *args, **kwargs)  # operation, commit_log, source and marker rows exist in the open txn
            os._exit(23 if session(facade.store).conn.in_transaction else 24)

        cap._insert_source = dying_insert

        def submit(req):
            return facade.capture_source(req)["receipt"]
    else:
        return 5
    journal.submit(draft_id, submit, binding)
    print("UNREACHABLE")
    return 99


if __name__ == "__main__":
    sys.exit(main())
'''


class _Child:
    """Writes the child script and per-run configs into a case directory."""

    def __init__(self, kit) -> None:
        self.kit = kit
        self.script = kit.case / "co1_child.py"
        self.script.write_text(CHILD_SOURCE, encoding="utf-8")
        self.n = 0

    @staticmethod
    def env() -> dict:
        return dict(os.environ, PYTHONPATH=str(PRODUCT_ROOT), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")

    def config(self, mode: str, **extra: Any) -> Path:
        self.n += 1
        cfg = {"mode": mode, "store_dir": str(self.kit.store_dir), "dev_root": str(self.kit.dev_root),
               "clock": FakeClock().value.isoformat(), **extra}
        path = self.kit.case / f"child-{mode}-{self.n}.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        return path

    def argv(self, cfg: Path) -> list:
        return [sys.executable, "-X", "utf8", str(self.script), str(cfg)]

    def run(self, mode: str, timeout: float = 60, **extra: Any) -> subprocess.CompletedProcess:
        return subprocess.run(self.argv(self.config(mode, **extra)), cwd=str(PRODUCT_ROOT), env=self.env(),
                              capture_output=True, timeout=timeout)

    def popen(self, mode: str, **extra: Any) -> subprocess.Popen:
        return subprocess.Popen(self.argv(self.config(mode, **extra)), cwd=str(PRODUCT_ROOT), env=self.env(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _readline_with_timeout(stream, timeout: float) -> bytes | None:
    box: list = []
    reader = threading.Thread(target=lambda: box.append(stream.readline()), daemon=True)
    reader.start()
    reader.join(timeout)
    return box[0] if box else None


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.kill()
    try:
        proc.communicate(timeout=30)
    except (subprocess.TimeoutExpired, ValueError):
        pass


# ---------------------------------------------------------------------------
# Journal file format: torn lines, damaged lines, placement, content


class JournalFileCO1(unittest.TestCase):
    """Journal-only cases (no store): the journal is non-authoritative and never repaired."""

    def setUp(self) -> None:
        self.case = new_case_dir("co1-journal")
        self.addCleanup(remove_case_dir, self.case)

    def _two_drafts(self, name: str):
        path = self.case / f"{name}.jsonl"
        journal = DraftJournal(path)
        first = journal.stage(syn_request("co1-torn-a", text="synthetic first draft"), SYN_BINDING)
        size_first = path.stat().st_size
        second = journal.stage(syn_request("co1-torn-b", text=SYNTHETIC_TEXT), SYN_BINDING)
        return path, journal, first, second, size_first

    def test_torn_final_line_is_ignored_and_never_repaired(self) -> None:
        for cut in ("one_byte", "half", "inside_multibyte_char", "before_closing_brace"):
            with self.subTest(cut=cut):
                path, journal, first, second, size_first = self._two_drafts(f"torn-{cut}")
                full = path.read_bytes()
                second_line = full[size_first:]
                if cut == "one_byte":
                    keep = 1
                elif cut == "half":
                    keep = len(second_line) // 2
                elif cut == "inside_multibyte_char":
                    keep = second_line.index(SYNTHETIC_TEXT[0].encode("utf-8")) + 1
                else:
                    keep = len(second_line) - 2  # drops the closing brace and the newline
                with open(path, "r+b") as fh:
                    fh.truncate(size_first + keep)
                torn = path.read_bytes()
                self.assertFalse(torn.endswith(b"\n"))
                state = DraftJournal(path).state()
                self.assertEqual(sorted(state), [first])
                self.assertEqual(state[first]["state"], "pending")
                self.assertEqual(state[first]["request"]["capture_operation_id"], "co1-torn-a")
                self.assertEqual(sorted(journal.pending()), [first])
                self.assertEqual(len(journal.entries()), 1)
                self.assertEqual(path.read_bytes(), torn, "reading must never repair or truncate the journal")

    def test_draft_staged_after_torn_tail_is_readable(self) -> None:
        # Crash mid-append leaves a torn final line; the client restarts and stages a new draft.
        # The new draft must be durable and readable; the torn bytes stay (no repair).
        path, journal, first, second, size_first = self._two_drafts("torn-then-stage")
        with open(path, "r+b") as fh:
            fh.truncate(size_first + (path.stat().st_size - size_first) // 2)
        torn = path.read_bytes()
        restarted = DraftJournal(path)
        third = restarted.stage(syn_request("co1-torn-c", text="synthetic draft after restart"), SYN_BINDING)
        after = path.read_bytes()
        self.assertTrue(after.startswith(torn), "the torn fragment must be kept, not rewritten")
        state = DraftJournal(path).state()
        self.assertIn(third, state, "a draft staged after a torn tail must be readable")
        self.assertEqual(state[third]["request"]["capture_operation_id"], "co1-torn-c")
        self.assertEqual(sorted(DraftJournal(path).pending()), sorted([first, third]))

    def test_damaged_and_garbage_lines_are_ignored_and_never_repaired(self) -> None:
        path = self.case / "damaged.jsonl"
        journal = DraftJournal(path)
        ids = [journal.stage(syn_request(f"co1-dmg-{i}", text=f"synthetic note {i} alpha"), SYN_BINDING)
               for i in range(4)]
        lines = journal_lines(path)
        self.assertEqual(len(lines), 4)
        # line 1: one hex digit of the checksum flipped
        marker = b'"check":"sha256:'
        at = lines[1].index(marker) + len(marker)
        flipped = b"0" if lines[1][at:at + 1] != b"0" else b"1"
        lines[1] = lines[1][:at] + flipped + lines[1][at + 1:]
        # line 2: body changed, checksum kept
        self.assertIn(b"alpha", lines[2])
        lines[2] = lines[2].replace(b"alpha", b"omega")
        good_empty_body = canon({"body": {}, "check": canonical.text_sha256(canon({}))}).encode("utf-8")
        garbage = [b"not json at all", b"\xff\xfe\xfd", b"[1,2,3]", b'"just a string"', b'{"body":{"type":"draft"}}',
                   b'{"check":"sha256:00"}', good_empty_body, b"{", b"\x00\x00\x00"]
        damaged = b"\n".join(lines[:2] + garbage + lines[2:]) + b"\n"
        path.write_bytes(damaged)
        reader = DraftJournal(path)
        state = reader.state()
        self.assertEqual(sorted(state), sorted([ids[0], ids[3]]))
        self.assertEqual(sorted(reader.pending()), sorted([ids[0], ids[3]]))
        self.assertEqual(state[ids[3]]["request"]["original"]["text"], "synthetic note 3 alpha")
        self.assertEqual(path.read_bytes(), damaged, "damaged lines are ignored, never repaired or removed")
        # an append after damaged (newline-terminated) lines stays readable; nothing earlier is rewritten
        later = reader.stage(syn_request("co1-dmg-later"), SYN_BINDING)
        self.assertTrue(path.read_bytes().startswith(damaged))
        self.assertIn(later, DraftJournal(path).state())

    def test_journal_inside_repository_tree_is_refused(self) -> None:
        repo = self.case / "repo"
        (repo / ".git").mkdir(parents=True)
        gitfile_tree = self.case / "worktree"
        gitfile_tree.mkdir()
        (gitfile_tree / ".git").write_text("gitdir: ../elsewhere\n", encoding="utf-8")  # worktree-style gitfile
        targets = {
            "repo_root": repo / "drafts.jsonl",
            "nested_missing_dirs": repo / "client" / "drafts" / "drafts.jsonl",
            "gitfile_tree": gitfile_tree / "sub" / "drafts.jsonl",
        }
        for name, target in targets.items():
            with self.subTest(target=name):
                with self.assertRaises(PrimsError) as cm:
                    DraftJournal(target)
                self.assertEqual(cm.exception.code, "STORE_INSIDE_REPOSITORY")
                self.assertEqual(cm.exception.outcome, "unsupported")
                self.assertFalse(target.exists())
        outside = self.case / "outside"
        outside.mkdir()
        journal = DraftJournal(outside / "drafts.jsonl")
        draft = journal.stage(syn_request("co1-outside"), SYN_BINDING)
        self.assertIn(draft, journal.pending())

    def test_request_with_credential_field_is_refused_before_anything_is_written(self) -> None:
        path = self.case / "cred-request.jsonl"
        journal = DraftJournal(path)
        bad = dict(syn_request("co1-cred-01"), access_token="syn-not-a-real-token-0001")
        with self.assertRaises(PrimsError) as cm:
            journal.stage(bad, SYN_BINDING)
        self.assertEqual(cm.exception.code, "VAL_INVALID")
        self.assertFalse(path.exists(), "an invalid request must not be journaled")
        invalid = syn_request("co1-cred-02", channel="telepathy")
        with self.assertRaises(PrimsError):
            journal.stage(invalid, SYN_BINDING)
        self.assertFalse(path.exists())

    def test_binding_with_credential_is_not_persisted(self) -> None:
        # The journal "holds no credentials": a credential smuggled in through the binding must be
        # refused (or at least never written); the binding is store/instance/lineage/domain/actor only.
        path = self.case / "cred-binding.jsonl"
        journal = DraftJournal(path)
        binding = dict(SYN_BINDING, access_token="syn-not-a-real-token-0002")
        try:
            journal.stage(syn_request("co1-cred-03"), binding)
        except PrimsError:
            pass
        data = path.read_bytes() if path.exists() else b""
        self.assertNotIn(b"syn-not-a-real-token-0002", data, "a credential reached the draft journal")
        for line in (journal_lines(path) if path.exists() else []):
            body = json.loads(line)["body"]
            if body.get("type") == "draft":
                self.assertEqual(set(body["binding"]), BINDING_KEYS)

    def test_every_accepted_capture_request_round_trips_through_the_journal(self) -> None:
        # A request the capture path accepts (dict and JSON-bytes transports) must be journaled readably;
        # otherwise stage() reports a draft that can never be read back or replayed.
        deep: Any = "leaf"
        for _ in range(10):
            deep = {"k": deep}
        deep_req = syn_request("co1-deep-01", declared_context=deep)  # 11 nested containers <= 12
        base = syn_request("co1-size-01", text="\U0001D400" * 20000, declared_context={"note": ""})
        budget = capture_mod.CAPTURE_LIMITS.max_bytes - 16 - len(canonical.canonical_bytes(base))
        quad, rest = divmod(budget, 4)
        size_req = syn_request("co1-size-01", text="\U0001D400" * 20000,
                               declared_context={"note": "\U0001D400" * quad + "x" * rest})
        for name, req in (("depth", deep_req), ("size_at_limit", size_req)):
            with self.subTest(case=name):
                capture_mod.parse_capture_request(req)                                     # dict path accepts
                capture_mod.capture_request_from_bytes(canonical.canonical_bytes(req))     # bytes path accepts
                path = self.case / f"limits-{name}.jsonl"
                draft = DraftJournal(path).stage(req, SYN_BINDING)
                state = DraftJournal(path).state()
                self.assertIn(draft, state, "stage() returned a draft id that cannot be read back")
                self.assertEqual(canon(state[draft]["request"]), canon(req))


# ---------------------------------------------------------------------------
# Journal against a real synthetic store (in-process)


class JournalStoreCO1(unittest.TestCase):

    def test_stage_is_durable_and_readable_before_submission(self) -> None:
        with synthetic_store("co1-stage") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            req = kit.capture_request("co1-stage-01")
            events: list[str] = []
            seen: dict = {}
            real_fsync = os.fsync

            def spy_fsync(fd):
                events.append("fsync")
                return real_fsync(fd)

            def submit(r):
                events.append("submit")
                fresh = DraftJournal(path).state()  # an independent reader of the on-disk journal
                seen["fresh"] = fresh
                seen["op_before"] = get_op(kit, "co1-stage-01")
                return kit.facade.capture_source(r)

            with mock.patch.object(os, "fsync", side_effect=spy_fsync):
                draft = journal.stage(req, binding)
                self.assertEqual(events, ["fsync"], "the draft must be fsynced by stage()")
                self.assertEqual(DraftJournal(path).pending()[draft]["request"], req)
                self.assertEqual(get_op(kit, "co1-stage-01"), {"state": "not_found"})
                result = journal.submit(draft, submit, binding)
            self.assertEqual(events, ["fsync", "fsync", "submit", "fsync"], "draft, intent, submission, ack")
            self.assertIn(draft, seen["fresh"])
            self.assertEqual(seen["fresh"][draft]["state"], "reconciliation_required")
            self.assertEqual(seen["fresh"][draft]["request"], req)
            self.assertEqual(seen["op_before"], {"state": "not_found"})
            self.assertEqual(result["state"], "acknowledged")
            self.assertFalse(result["ack"]["replayed"])
            self.assertEqual(result["ack"]["receipt"]["durability"], "committed")
            self.assertEqual(DraftJournal(path).pending(), {})
            self.assertEqual(DraftJournal(path).state()[draft]["state"], "acknowledged")

    def test_exact_text_survives_journal_and_replay(self) -> None:
        text = "line1\r\nline2\rline3 para µ vs μ x́ 𝐀² end"
        with synthetic_store("co1-exact") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            draft = journal.stage(kit.capture_request("co1-exact-01", text=text), binding)
            self.assertEqual(DraftJournal(path).state()[draft]["request"]["original"]["text"], text)
            [res] = journal.replay(lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(res["state"], "acknowledged")
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                         source_id=res["ack"]["receipt"]["source_id"])
            self.assertEqual(view["text"], text)
            self.assertEqual(view["text_sha256"], canonical.text_sha256(text))

    def test_lost_ack_replay_returns_replayed_receipt_and_one_source(self) -> None:
        with synthetic_store("co1-lostack") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            draft = journal.stage(kit.capture_request("co1-lostack-01"), binding)
            # submission succeeds, but the acknowledgement never reaches the journal
            def interrupted(req):
                nonlocal first
                first = kit.facade.capture_source(req)
                raise InterruptedError()

            first = None
            result = journal.submit(draft, interrupted, binding)
            self.assertEqual(result["state"], "reconciliation_required")
            self.assertFalse(first["replayed"])
            self.assertNotIn(draft, journal.pending())
            self.assertEqual(journal.replay(self.fail, binding), [])
            result = journal.reconcile(draft, kit.facade, binding)
            self.assertEqual(result["draft_id"], draft)
            self.assertEqual(result["state"], "acknowledged")
            self.assertEqual(canon(result["ack"]), canon(first["receipt"]))
            self.assertTrue(kit.facade.capture_source(kit.capture_request("co1-lostack-01"))["replayed"])
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(capture_op_count(kit, "co1-lostack-01"), 1)
            self.assertEqual(journal.pending(), {})
            self.assertEqual(journal.replay(lambda r: kit.facade.capture_source(r), binding), [])
            self.assertEqual(source_count(kit), 1)
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_changed_payload_under_same_operation_id_conflicts_without_write(self) -> None:
        with synthetic_store("co1-conflict") as kit:
            journal = DraftJournal(kit.case / "drafts.jsonl")
            binding = binding_for(kit)
            first = journal.stage(kit.capture_request("co1-conflict-01"), binding)
            changed = journal.stage(kit.capture_request("co1-conflict-01", text=SYNTHETIC_TEXT + "（修订）"), binding)
            ok = journal.submit(first, lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(ok["state"], "acknowledged")
            seq = scalar(kit, "SELECT max(seq) FROM commit_log")
            res = journal.submit(changed, lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(res["state"], "attention")
            self.assertEqual(res["code"], "CAP_OPERATION_CONFLICT")
            self.assertNotIn(changed, journal.pending(), "a conflict needs the user, it is not auto-retried")
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(scalar(kit, "SELECT max(seq) FROM commit_log"), seq)
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                         source_id=ok["ack"]["receipt"]["source_id"])
            self.assertEqual(view["text"], SYNTHETIC_TEXT)

    def test_identical_text_in_two_drafts_yields_two_sources(self) -> None:
        with synthetic_store("co1-twins") as kit:
            journal = DraftJournal(kit.case / "drafts.jsonl")
            binding = binding_for(kit)
            a = journal.stage(kit.capture_request("co1-twin-a"), binding)
            b = journal.stage(kit.capture_request("co1-twin-b"), binding)
            # the same request staged twice (same operation id) is one operation
            a_again = journal.stage(kit.capture_request("co1-twin-a"), binding)
            self.assertEqual(len({a, b, a_again}), 3)
            results = {r["draft_id"]: r for r in journal.replay(lambda r: kit.facade.capture_source(r), binding)}
            self.assertEqual({r["state"] for r in results.values()}, {"acknowledged"})
            src_a = results[a]["ack"]["receipt"]["source_id"]
            src_b = results[b]["ack"]["receipt"]["source_id"]
            self.assertNotEqual(src_a, src_b, "text equality is never identity")
            self.assertEqual(results[a_again]["ack"]["receipt"]["source_id"], src_a)
            self.assertEqual(sorted([results[a]["ack"]["replayed"], results[a_again]["ack"]["replayed"]]),
                             [False, True])
            self.assertFalse(results[b]["ack"]["replayed"])
            self.assertEqual(source_count(kit), 2)
            views = [kit.facade.get_source(actor=kit.actor, domain_id=kit.domain, source_id=s) for s in (src_a, src_b)]
            self.assertEqual(views[0]["text_sha256"], views[1]["text_sha256"])

    def test_binding_mismatch_needs_attention_and_is_not_submitted(self) -> None:
        with synthetic_store("co1-binding") as kit:
            journal = DraftJournal(kit.case / "drafts.jsonl")
            good = binding_for(kit)
            calls: list = []

            def spy(r):
                calls.append(r)
                return kit.facade.capture_source(r)

            others = {"store_id": "store_syn_other", "store_instance_id": "inst_syn_other",
                      "lineage_id": "lin_syn_other", "domain_id": "dom_syn_other", "actor": "actor_syn_other"}
            for field, value in others.items():
                with self.subTest(field=field):
                    op = f"co1-bind-{field.replace('_', '-')}"
                    draft = journal.stage(kit.capture_request(op), good)
                    res = journal.submit(draft, spy, dict(good, **{field: value}))
                    self.assertEqual(res["state"], "attention")
                    self.assertEqual(res["code"], "BINDING_MISMATCH")
                    self.assertEqual(journal.state()[draft]["state"], "attention")
                    self.assertNotIn(draft, journal.pending())
                    self.assertEqual(get_op(kit, op), {"state": "not_found"})
            draft = journal.stage(kit.capture_request("co1-bind-replay"), good)
            results = journal.replay(spy, dict(good, lineage_id="lin_syn_other"))
            self.assertEqual([(r["draft_id"], r["state"]) for r in results], [(draft, "attention")])
            self.assertEqual(calls, [], "a binding mismatch is never auto-submitted")
            self.assertEqual(source_count(kit), 0)

    def test_draft_for_one_store_is_not_submitted_to_another_store(self) -> None:
        with synthetic_store("co1-store-a") as kit_a, synthetic_store("co1-store-b") as kit_b:
            journal = DraftJournal(kit_a.case / "drafts.jsonl")
            draft = journal.stage(kit_a.capture_request("co1-cross-01"), binding_for(kit_a))
            results = journal.replay(lambda r: kit_b.facade.capture_source(r), binding_for(kit_b))
            self.assertEqual(results, [{"draft_id": draft, "state": "attention", "code": "BINDING_MISMATCH"}])
            self.assertEqual(source_count(kit_b), 0)
            self.assertEqual(source_count(kit_a), 0)
            self.assertEqual(scalar(kit_b, "SELECT count(*) FROM operation WHERE operation_kind = 'capture'"), 0)

    def test_store_locked_by_another_handle_is_retry_then_replay_commits(self) -> None:
        with synthetic_store("co1-locked") as kit:
            journal = DraftJournal(kit.case / "drafts.jsonl")
            binding = binding_for(kit)

            def submit_via_open(r):
                with PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock) as f:
                    return f.capture_source(r)

            draft = journal.stage(kit.capture_request("co1-locked-01"), binding)
            res = journal.submit(draft, submit_via_open, binding)   # kit.facade still holds the store
            self.assertEqual(res, {"draft_id": draft, "state": "retry", "code": "STORE_LOCKED"})
            self.assertEqual(journal.pending()[draft]["state"], "retry")
            self.assertEqual(get_op(kit, "co1-locked-01"), {"state": "not_found"})
            kit.facade.close()
            [res] = journal.replay(submit_via_open, binding)
            self.assertEqual(res["state"], "acknowledged")
            self.assertFalse(res["ack"]["replayed"])
            kit.reopen()
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(journal.pending(), {})
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_busy_sqlite_writer_is_store_locked_retry_then_replay_commits(self) -> None:
        # A second writer that bypasses the lock file holds the SQLite write lock (fault simulation).
        with synthetic_store("co1-busy") as kit:
            journal = DraftJournal(kit.case / "drafts.jsonl")
            binding = binding_for(kit)
            seq = scalar(kit, "SELECT max(seq) FROM commit_log")
            draft = journal.stage(kit.capture_request("co1-busy-01"), binding)
            other = sqlite3.connect(str(kit.store_dir / lifecycle.DB_NAME), isolation_level=None, timeout=0)
            try:
                other.execute("BEGIN IMMEDIATE")
                res = journal.submit(draft, lambda r: kit.facade.capture_source(r), binding)
                with self.assertRaises(PrimsError) as cm:
                    kit.facade.capture_source(kit.capture_request("co1-busy-01"))
            finally:
                if other.in_transaction:
                    other.execute("ROLLBACK")
                other.close()
            self.assertEqual(res, {"draft_id": draft, "state": "retry", "code": "STORE_LOCKED"})
            self.assertEqual(cm.exception.outcome, "locked")
            self.assertTrue(cm.exception.retryable)
            self.assertFalse(session(kit.facade.store).conn.in_transaction)
            self.assertEqual(scalar(kit, "SELECT max(seq) FROM commit_log"), seq)
            self.assertEqual(source_count(kit), 0)
            [res] = journal.replay(lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(res["state"], "acknowledged")
            self.assertFalse(res["ack"]["replayed"])
            self.assertEqual(source_count(kit), 1)

    def test_disk_full_is_not_durable_pending_then_resubmit_commits_once(self) -> None:
        with synthetic_store("co1-diskfull") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            conn = session(kit.facade.store).conn
            before = {t: scalar(kit, f"SELECT count(*) FROM {t}")
                      for t in ("commit_log", "operation", "receipt", "source_capture", "projection_marker")}
            pages = conn.execute("PRAGMA page_count").fetchone()[0]
            self.assertEqual(conn.execute(f"PRAGMA max_page_count={pages}").fetchone()[0], pages)
            op = "co1-diskfull-01"
            req = kit.capture_request(op, text=LARGE_TEXT)
            draft = journal.stage(req, binding)   # the journal lives outside the full store
            res = journal.submit(draft, lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(res, {"draft_id": draft, "state": "retry", "code": "CAP_NOT_DURABLE"})
            self.assertIn(draft, journal.pending(), "an unsaved draft stays visibly pending")
            with self.assertRaises(PrimsError) as cm:
                kit.facade.capture_source(req)
            err = cm.exception.as_dict()
            self.assertEqual(err["code"], "CAP_NOT_DURABLE")
            self.assertEqual(err["outcome"], "failed")
            self.assertTrue(err["retryable"])
            self.assertEqual(err["detail"]["durability"], "pending")
            self.assertNotIn("committed", json.dumps(err))
            self.assertFalse(conn.in_transaction)
            after = {t: scalar(kit, f"SELECT count(*) FROM {t}") for t in before}
            self.assertEqual(after, before, "no partial rows after a failed capture")
            self.assertEqual(get_op(kit, op), {"state": "not_found"})
            report = kit.facade.verify(actor=owner_of(kit.facade))
            self.assertTrue(report["ok"], report)
            self.assertEqual(kit.facade.status(actor=owner_of(kit.facade))["mode"], "writable")
            # lift the simulated limit (it is per connection) and resubmit the same operation id
            kit.reopen()
            self.assertGreater(session(kit.facade.store).conn.execute("PRAGMA max_page_count").fetchone()[0], pages)
            [res] = journal.replay(lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(res["state"], "acknowledged")
            self.assertFalse(res["ack"]["replayed"])
            self.assertEqual(res["ack"]["receipt"]["durability"], "committed")
            again = kit.facade.capture_source(req)
            self.assertTrue(again["replayed"])
            self.assertEqual(canon(again["receipt"]), canon(res["ack"]["receipt"]))
            self.assertEqual(source_count(kit), before["source_capture"] + 1)
            self.assertEqual(capture_op_count(kit, op), 1)
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                         source_id=res["ack"]["receipt"]["source_id"])
            self.assertEqual(view["text"], LARGE_TEXT)
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_damaged_ack_line_leaves_draft_pending_and_replay_is_idempotent(self) -> None:
        with synthetic_store("co1-dmgack") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            draft = journal.stage(kit.capture_request("co1-dmgack-01"), binding)
            first = journal.submit(draft, lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(first["state"], "acknowledged")
            lines = journal_lines(path)
            self.assertEqual(len(lines), 3)
            lines[-1] = lines[-1].replace(b'"acknowledged"', b'"acknowledgeD"')
            path.write_bytes(b"\n".join(lines) + b"\n")
            self.assertNotIn(draft, journal.pending(), "the journal is not authoritative; the store decides")
            self.assertEqual(journal.replay(self.fail, binding), [])
            res = journal.reconcile(draft, kit.facade, binding)
            self.assertEqual(res["state"], "acknowledged")
            self.assertEqual(canon(res["ack"]), canon(first["ack"]["receipt"]))
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(journal.pending(), {})

    def test_torn_ack_line_then_replay_converges(self) -> None:
        # Crash while appending the acknowledgement: the final line is torn. After restart, replay looks
        # the operation up (replayed receipt) and records the ack; the draft must then stop being pending.
        with synthetic_store("co1-tornack") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            draft = journal.stage(kit.capture_request("co1-tornack-01"), binding)
            calls: list = []

            def submit(r):
                calls.append(r)
                return kit.facade.capture_source(r)

            ack = journal.submit(draft, submit, binding)["ack"]
            lines = path.read_bytes().splitlines(keepends=True)
            path.write_bytes(b"".join(lines[:-1]) + lines[-1][:len(lines[-1]) // 2])
            self.assertNotIn(draft, DraftJournal(path).pending())
            self.assertEqual(DraftJournal(path).replay(submit, binding), [])
            res = DraftJournal(path).reconcile(draft, kit.facade, binding)
            self.assertEqual(res["state"], "acknowledged")
            self.assertEqual(res["ack"], ack["receipt"])
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(DraftJournal(path).pending(), {}, "the recorded ack must be readable after a torn tail")
            self.assertEqual(DraftJournal(path).replay(submit, binding), [])
            self.assertEqual(len(calls), 1, "an acknowledged draft must not be resubmitted on every replay")

    def test_replay_submits_pending_drafts_in_staging_order(self) -> None:
        # Drafts staged in capture order, none submitted (crash). Replay must keep that order: recorded_seq
        # orders the stream, and an out-of-order replay marks correct device-clock captures 'suspect'.
        with synthetic_store("co1-order") as kit:
            journal = DraftJournal(kit.case / "drafts.jsonl")
            binding = binding_for(kit)
            draft_hex = iter(["f" * 16, "c" * 16, "9" * 16, "3" * 16])  # deterministic, descending ids
            staged = []
            with mock.patch.object(capture_mod.secrets, "token_hex", side_effect=lambda *a: next(draft_hex)):
                for i in range(4):
                    req = kit.capture_request(f"co1-order-{i:02d}", text=f"synthetic ordered note {i}",
                                              captured_at=f"2026-12-10T10:0{i}:00+09:00")
                    staged.append(journal.stage(req, binding))
            results = journal.replay(lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual([r["state"] for r in results], ["acknowledged"] * 4)
            by_draft = {r["draft_id"]: r["ack"]["receipt"]["source_id"] for r in results}
            items = kit.facade.list_stream(actor=kit.actor, domain_id=kit.domain)["items"]
            self.assertEqual([it["clock_status"] for it in items], ["device_clock"] * 4,
                             "replay order turned correct device-clock captures into 'suspect'")
            self.assertEqual([it["source_id"] for it in items], [by_draft[d] for d in staged])

    def test_journal_holds_only_request_binding_and_receipt_fields(self) -> None:
        with synthetic_store("co1-content") as kit:
            path = kit.case / "drafts.jsonl"
            journal = DraftJournal(path)
            binding = binding_for(kit)
            req = kit.capture_request("co1-content-01", declared_context={"project": "syn-project-1"})
            draft = journal.stage(req, binding)
            res = journal.submit(draft, lambda r: kit.facade.capture_source(r)["receipt"], binding)
            self.assertEqual(res["state"], "acknowledged")
            raw = path.read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            bodies = []
            for line in journal_lines(path):
                outer = canonical.strict_loads(line, capture_mod.CAPTURE_LIMITS)
                self.assertEqual(set(outer), {"body", "check"})
                bodies.append(outer["body"])
            self.assertEqual(len(bodies), 3)
            staged, intent, acked = bodies
            self.assertEqual(intent, {"format": journal.FORMAT, "type": "intent", "draft_id": draft})
            self.assertEqual(set(staged), {"format", "type", "draft_id", "binding", "request"})
            self.assertEqual(staged["type"], "draft")
            self.assertEqual(staged["request"], req)
            self.assertLessEqual(set(staged["request"]), set(capture_mod.REQUIRED + capture_mod.OPTIONAL))
            self.assertEqual(staged["binding"], binding)
            self.assertEqual(set(acked), {"format", "type", "draft_id", "ack"})
            self.assertEqual(acked["type"], "acknowledged")
            self.assertEqual(set(acked["ack"]), {"outcome", "capture_operation_id", "source_id", "revision",
                                                 "durability", "payload_digest", "committed_at"})
            keys: list = []
            strings: list = []
            all_keys_and_strings(bodies, keys, strings)
            for key in keys:
                for fragment in CREDENTIAL_FRAGMENTS:
                    self.assertNotIn(fragment, key.lower())
            for form in host_path_forms(kit.case, kit.store_dir, kit.dev_root):
                for value in strings:
                    self.assertNotIn(form, value, "no host path in the journal")
            # a request carrying a credential field is refused before the journal is touched
            with self.assertRaises(PrimsError) as cm:
                journal.stage(dict(req, capture_operation_id="co1-content-02", session_token="syn-tok-3"), binding)
            self.assertEqual(cm.exception.code, "VAL_INVALID")
            self.assertEqual(path.read_bytes(), raw)


# ---------------------------------------------------------------------------
# Subprocess fault injection


class ProcessFaultsCO1(unittest.TestCase):

    def _assert_clean_open(self, kit) -> None:
        st = kit.facade.status(actor=owner_of(kit.facade))
        self.assertEqual(st["mode"], "writable")
        self.assertEqual(st["held_reasons"], [])

    def test_child_killed_after_commit_before_ack_replay_returns_same_receipt(self) -> None:
        with synthetic_store("co1-proc-commit") as kit:
            child = _Child(kit)
            jpath = kit.case / "drafts.jsonl"
            op = "co1-proc-commit-01"
            req = kit.capture_request(op)
            kit.facade.close()
            proc = child.run("commit_then_die", journal=str(jpath), request=req)
            self.assertEqual(proc.returncode, 17, scrub(proc.stderr, kit.case))
            self.assertEqual(proc.stdout, b"", "the child died before printing any acknowledgement")
            journal = DraftJournal(jpath)
            self.assertEqual(journal.pending(), {})
            [(draft, entry)] = journal.state().items()
            self.assertEqual(entry["state"], "reconciliation_required")
            self.assertEqual(entry["request"], req)
            self.assertNotIn("ack", entry)
            reopen_after_child(kit)
            self._assert_clean_open(kit)
            looked_up = get_op(kit, op)
            self.assertEqual(looked_up["state"], "completed")
            self.assertEqual(looked_up["receipt"]["capture_operation_id"], op)
            self.assertEqual(looked_up["receipt"]["durability"], "committed")
            self.assertEqual(looked_up["receipt"]["revision"], 1)
            self.assertEqual(journal.replay(self.fail, binding_for(kit)), [])
            result = journal.reconcile(draft, kit.facade, binding_for(kit))
            self.assertEqual(result["draft_id"], draft)
            self.assertEqual(result["state"], "acknowledged")
            self.assertEqual(canon(result["ack"]), canon(looked_up["receipt"]))
            replay = kit.facade.capture_source(req)
            self.assertTrue(replay["replayed"])
            self.assertEqual(replay["receipt"], result["ack"])
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(capture_op_count(kit, op), 1)
            self.assertEqual(journal.pending(), {})
            with self.assertRaises(PrimsError) as cm:
                kit.facade.capture_source(kit.capture_request(op, text=SYNTHETIC_TEXT + " changed"))
            self.assertEqual(cm.exception.code, "CAP_OPERATION_CONFLICT")
            self.assertEqual(source_count(kit), 1)
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                         source_id=looked_up["receipt"]["source_id"])
            self.assertEqual((view["revision"], view["text"]), (1, SYNTHETIC_TEXT))
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_child_killed_after_commit_cli_journal_replay_acknowledges_without_duplicate(self) -> None:
        with synthetic_store("co1-proc-cli") as kit:
            child = _Child(kit)
            jpath = kit.case / "drafts.jsonl"
            op = "co1-proc-cli-01"
            kit.facade.close()
            proc = child.run("commit_then_die", journal=str(jpath), request=kit.capture_request(op))
            self.assertEqual(proc.returncode, 17, scrub(proc.stderr, kit.case))
            args = ("journal-replay", "--store", str(kit.store_dir), "--actor", kit.actor, "--domain", kit.domain,
                    "--journal", str(jpath))
            cli = kit.run_cli(*args)
            self.assertEqual(cli.returncode, 0, scrub(cli.stdout + cli.stderr, kit.case))
            doc = json.loads(cli.stdout.decode("utf-8"))
            self.assertTrue(doc["ok"])
            self.assertEqual(doc["result"]["results"], [])
            [draft] = DraftJournal(jpath).state()
            checked = kit.run_cli("journal-reconcile", *args[1:], "--draft-id", draft)
            self.assertEqual(checked.returncode, 0, scrub(checked.stdout + checked.stderr, kit.case))
            res = json.loads(checked.stdout)["result"]
            self.assertEqual(res["state"], "acknowledged")
            again = kit.run_cli(*args)
            self.assertEqual(again.returncode, 0, scrub(again.stdout + again.stderr, kit.case))
            self.assertEqual(json.loads(again.stdout.decode("utf-8"))["result"]["results"], [])
            reopen_after_child(kit)
            looked_up = get_op(kit, op)
            self.assertEqual(looked_up["state"], "completed")
            self.assertEqual(canon(res["ack"]), canon(looked_up["receipt"]))
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(DraftJournal(jpath).pending(), {})
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_child_killed_inside_transaction_leaves_no_rows_and_replay_commits(self) -> None:
        with synthetic_store("co1-proc-rollback") as kit:
            child = _Child(kit)
            jpath = kit.case / "drafts.jsonl"
            op = "co1-proc-rollback-01"
            req = kit.capture_request(op, text=LARGE_TEXT)
            tables = ("commit_log", "operation", "receipt", "source_capture", "projection_marker")
            before = {t: scalar(kit, f"SELECT count(*) FROM {t}") for t in tables}
            seq = scalar(kit, "SELECT max(seq) FROM commit_log")
            kit.facade.close()
            proc = child.run("die_before_commit", journal=str(jpath), request=req)
            self.assertEqual(proc.returncode, 23, scrub(proc.stderr, kit.case))
            self.assertEqual(proc.stdout, b"")
            journal = DraftJournal(jpath)
            [(draft, entry)] = journal.state().items()
            self.assertEqual(entry["state"], "reconciliation_required")
            self.assertEqual(entry["request"], req)
            reopen_after_child(kit)   # the lock was released by the dead child
            self._assert_clean_open(kit)
            self.assertEqual(get_op(kit, op), {"state": "not_found"})
            self.assertEqual({t: scalar(kit, f"SELECT count(*) FROM {t}") for t in tables}, before)
            self.assertEqual(scalar(kit, "SELECT max(seq) FROM commit_log"), seq)
            self.assertEqual(capture_op_count(kit, op), 0)
            report = kit.facade.verify(actor=owner_of(kit.facade))
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["unfinished_operations"], 0)
            self.assertEqual(journal.replay(self.fail, binding_for(kit)), [])
            self.assertEqual(journal.reconcile(draft, kit.facade, binding_for(kit))["state"], "retry")
            self.assertEqual(source_count(kit), 0)
            [res] = journal.replay(lambda r: kit.facade.capture_source(r), binding_for(kit))
            self.assertEqual(res["draft_id"], draft)
            self.assertEqual(res["state"], "acknowledged")
            self.assertFalse(res["ack"]["replayed"], "nothing was committed, so the retry executes normally")
            self.assertEqual(source_count(kit), 1)
            again = kit.facade.capture_source(req)
            self.assertTrue(again["replayed"])
            self.assertEqual(canon(again["receipt"]), canon(res["ack"]["receipt"]))
            self.assertEqual(source_count(kit), 1)
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                         source_id=res["ack"]["receipt"]["source_id"])
            self.assertEqual(view["text"], LARGE_TEXT)

    def test_second_process_holding_store_gives_store_locked_until_killed(self) -> None:
        with synthetic_store("co1-proc-hold") as kit:
            child = _Child(kit)
            jpath = kit.case / "drafts.jsonl"
            binding = binding_for(kit)
            req = kit.capture_request("co1-proc-hold-01")
            kit.facade.close()
            proc = child.popen("hold", hold_seconds=120)
            try:
                line = _readline_with_timeout(proc.stdout, 30)
                if line is None or line.strip() != b"READY":
                    _stop(proc)
                    self.fail("holder child did not become ready: " + scrub(proc.stderr.read() or b"", kit.case))
                with self.assertRaises(PrimsError) as cm:
                    PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
                self.assertEqual(cm.exception.code, "STORE_LOCKED")
                self.assertEqual(cm.exception.outcome, "locked")
                self.assertTrue(cm.exception.retryable)
                self.assertEqual(cm.exception.user_action, "retry")
                with self.assertRaises(PrimsError) as cm:
                    PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock, read_only=True)
                self.assertEqual(cm.exception.code, "STORE_LOCKED", "read-only is not a lock-free fallback")
                journal = DraftJournal(jpath)

                def submit_via_open(r):
                    with PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock) as f:
                        return f.capture_source(r)

                draft = journal.stage(req, binding)
                res = journal.submit(draft, submit_via_open, binding)
                self.assertEqual(res, {"draft_id": draft, "state": "retry", "code": "STORE_LOCKED"})
                self.assertIn(draft, journal.pending())
                cli = kit.run_cli("status", "--store", str(kit.store_dir), "--actor", kit.actor)
                self.assertEqual(cli.returncode, 5)
                self.assertEqual(json.loads(cli.stdout.decode("utf-8"))["error"]["code"], "STORE_LOCKED")
                self.assertIsNone(proc.poll(), "the holder must still be alive while the store is refused")
            finally:
                _stop(proc)
            self.assertIsNotNone(proc.returncode)
            reopen_after_child(kit)
            self._assert_clean_open(kit)
            [res] = journal.replay(lambda r: kit.facade.capture_source(r), binding)
            self.assertEqual(res["state"], "acknowledged")
            self.assertFalse(res["ack"]["replayed"])
            self.assertEqual(source_count(kit), 1)
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_two_processes_racing_one_operation_id_create_one_source(self) -> None:
        with synthetic_store("co1-proc-race") as kit:
            child = _Child(kit)
            req = kit.capture_request("co1-proc-race-01")
            go = kit.case / "go.flag"
            kit.facade.close()
            procs = [child.popen("race", request=req, go=str(go)) for _ in range(2)]
            outputs = []
            try:
                go.write_text("go", encoding="utf-8")
                for p in procs:
                    outputs.append(p.communicate(timeout=60))
            finally:
                for p in procs:
                    _stop(p)
            docs = []
            for p, (out, err) in zip(procs, outputs):
                self.assertEqual(p.returncode, 0, scrub(out + err, kit.case))
                docs.append(json.loads(out.decode("utf-8").strip().splitlines()[-1]))
            receipts = [canon(d["result"]["receipt"]) for d in docs]
            self.assertEqual(receipts[0], receipts[1], "both processes see the same acknowledgement")
            self.assertEqual(sorted(d["result"]["replayed"] for d in docs), [False, True])
            reopen_after_child(kit)
            self.assertEqual(source_count(kit), 1)
            self.assertEqual(capture_op_count(kit, "co1-proc-race-01"), 1)
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])


if __name__ == "__main__":
    unittest.main()
