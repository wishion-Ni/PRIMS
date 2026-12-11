"""Operational diagnostics: schema, correlation, outcomes, sink failure, rotation,
redaction canaries, CLI stdout compatibility and separation from the
authoritative commit_log / receipts (DS-12 observability supplement)."""

import contextlib
import io
import json
import logging
import subprocess
import sys
import unittest
import uuid
from unittest import mock

from support import FIXTURE, OWNER, PKG_ROOT, SliceTest
from prims_ds12 import diagnostics, fixture_model, native, service
from prims_ds12.store import PrimsError, Store

ENVELOPE = {"schema", "ts", "level", "run"}
CANARIES = [
    "CANARY-NOTE-秘密-7f3a",
    "sk-ant-api03-CANARYTOKEN0000",
    "CANARY-QUERY-term",
    "CANARY-PROVIDER-PAYLOAD",
    "CANARY-EXC-MESSAGE",
    "canary-secret-dir",
    "password=CANARYPW",
]


class InjectedFault(Exception):
    pass


class FailingStream:
    def write(self, *_):
        raise OSError("disk full CANARY-EXC-MESSAGE")

    def flush(self):
        raise OSError("flush failed")

    def tell(self):
        raise OSError("tell failed")

    def seek(self, *_):
        raise OSError("seek failed")

    def close(self):
        pass


class DiagTest(SliceTest):
    level = "DEBUG"

    def setUp(self):
        super().setUp()
        self.log_dir = self.run_dir / "logs"
        self.stderr = io.StringIO()
        with contextlib.redirect_stderr(self.stderr):
            self.diag = diagnostics.configure("cli", self.log_dir, self.level)
        self.addCleanup(self._diag_off)

    def _diag_off(self):
        with contextlib.redirect_stderr(self.stderr):
            diagnostics.shutdown(emit=False)
        logging.getLogger(diagnostics.LOGGER_NAME).setLevel(logging.INFO)

    def raw_log(self) -> str:
        diagnostics.shutdown(emit=False)  # flush and close before reading
        if not self.log_dir.exists():
            return ""
        return "".join(p.read_bytes().decode("utf-8", errors="strict")
                       for p in sorted(self.log_dir.iterdir()))

    def events(self):
        return [json.loads(line) for line in self.raw_log().splitlines() if line]

    @staticmethod
    def by(events, **match):
        return [e for e in events if all(e.get(k) == v for k, v in match.items())]


class SchemaAndOutcomeTests(DiagTest):
    def test_schema_envelope_allowlist_and_strict_utf8(self):
        _, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        service.admit_group(self.store, OWNER, "op-1", ready["proposal_id"], 1, g["group_key"], g["digest"])
        evs = self.events()
        self.assertGreater(len(evs), 10)
        for e in evs:
            self.assertEqual(e["schema"], diagnostics.EVENT_SCHEMA)
            self.assertTrue(e["ts"].endswith("Z"))
            self.assertIn(e["level"], {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
            self.assertEqual(e["run"], self.diag["run"])
            self.assertIn(e["component"], diagnostics.COMPONENTS)
            self.assertLessEqual(set(e) - ENVELOPE, set(diagnostics.FIELDS))
            self.assertNotIn("redacted", e)
            if "outcome" in e:
                self.assertIn(e["outcome"], diagnostics.OUTCOMES)
        starts = self.by(evs, event="admission.start")
        self.assertEqual(len(starts), 1)  # DEBUG stage detail present when enabled
        self.assertEqual({e["stage"] for e in self.by(evs, event="stage")},
                         {"after_objects", "after_relations", "before_receipt"})

    def test_unicode_and_unsafe_values_redacted_not_crashing(self):
        diagnostics.event(logging.WARNING, "service", "probe", code="光谱仪A", result="x\ud800",
                          op="😀", command="C:\\Users\\canary-secret-dir", outcome="free text",
                          count_items=True, corr="op-not-an-id", frames=["/abs/path.py:f:1"],
                          note_text=CANARIES[0])
        (e,) = self.by(self.events(), event="probe")
        for key in ("code", "result", "op", "command", "outcome", "count_items", "corr", "frames"):
            self.assertEqual(e[key], diagnostics.REDACTED, key)
        self.assertEqual(e["redacted"], 8)
        self.assertEqual(e["dropped_fields"], 1)
        self.assertNotIn("note_text", e)

    def test_info_default_excludes_debug(self):
        diagnostics.configure("cli", self.log_dir, "INFO")
        self.capture()
        evs = self.events()
        self.assertTrue(self.by(evs, event="capture.finish", level="INFO"))
        self.assertFalse(self.by(evs, level="DEBUG"))

    def test_expected_rejection_is_warning_with_counts_not_error(self):
        src = self.capture()
        req = self.request(src["source_id"])
        payload = self.fixture_payload(req)
        payload["groups"][0]["group_key"] = ["unhashable"]
        with self.assertRaises(PrimsError):
            self.ingest(req, payload)
        evs = self.events()
        (fin,) = self.by(evs, event="ingest_response.finish")
        self.assertEqual((fin["level"], fin["outcome"], fin["code"]), ("WARNING", "rejected", "invalid_proposal"))
        self.assertGreaterEqual(fin["count_rejected"], 1)
        self.assertEqual(fin["txn"], "committed")  # the inert held row was committed
        (val,) = self.by(evs, event="proposal.validated")
        self.assertEqual(val["outcome"], "rejected")
        self.assertFalse(self.by(evs, level="ERROR"))

    def test_held_response_outcome(self):
        service.ingest_response(self.store, OWNER, "req_unknown", b"{}")
        (fin,) = self.by(self.events(), event="ingest_response.finish")
        self.assertEqual((fin["outcome"], fin["code"], fin["level"]), ("held", "unmatched_request", "WARNING"))

    def test_rollback_reported_never_committed(self):
        _, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        seq_before = self.store.last_seq()

        def hook(stage):
            if stage == "before_receipt":
                raise InjectedFault("CANARY-EXC-MESSAGE")
        self.store.fault_hook = hook
        with self.assertRaises(InjectedFault):
            service.admit_group(self.store, OWNER, "op-rb", ready["proposal_id"], 1, g["group_key"], g["digest"])
        self.store.fault_hook = None
        self.assertEqual(self.store.last_seq(), seq_before)  # authoritative: nothing committed
        evs = self.events()
        (fin,) = self.by(evs, event="admission.finish")
        self.assertEqual((fin["level"], fin["outcome"], fin["txn"], fin["exc_class"]),
                         ("ERROR", "rolled_back", "rolled_back", "InjectedFault"))
        self.assertTrue(fin["frames"])
        self.assertTrue(all(f.startswith("prims_ds12/") for f in fin["frames"]))
        self.assertFalse(self.by(evs, event="store.txn.committed", corr=fin["corr"]))
        self.assertTrue(self.by(evs, event="store.txn.rolled_back", corr=fin["corr"]))

    def test_idempotent_replay_distinguished(self):
        _, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        args = (self.store, OWNER, "op-replay", ready["proposal_id"], 1, g["group_key"], g["digest"])
        first = service.admit_group(*args)
        again = service.admit_group(*args)
        self.assertEqual(first["store"]["commit_seq"], again["store"]["commit_seq"])
        fins = self.by(self.events(), event="admission.finish")
        self.assertEqual([f["outcome"] for f in fins], ["committed", "replayed"])
        self.assertIn("commit_seq", fins[0])
        self.assertNotIn("commits", fins[1])

    def test_cross_module_correlation_and_commit_seq_reconciles(self):
        _, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        with diagnostics.operation("cli", "cli_command", command="admit") as outer:
            service.admit_group(self.store, OWNER, "op-corr", ready["proposal_id"], 1, g["group_key"], g["digest"])
        evs = self.events()
        (adm,) = self.by(evs, event="admission.finish")
        (cli,) = self.by(evs, event="cli_command.finish")
        self.assertEqual(adm["parent"], outer.corr)
        self.assertEqual(cli["corr"], outer.corr)
        self.assertEqual(cli["outcome"], "committed")
        (txn,) = self.by(evs, event="store.txn.committed", corr=adm["corr"])
        row = self.store.conn.execute("SELECT kind FROM commit_log WHERE seq=?", (txn["commit_seq"],)).fetchone()
        self.assertEqual(row["kind"], "admission")  # diagnostic seq reconciles with authority

    def test_native_and_recovery_instrumented(self):
        data = self.run_dir / "data"
        data.mkdir()
        (data / "a.csv").write_bytes(b"1,2\n")
        root = native.bind_root(self.store, OWNER, self.dom, str(data))
        ref = native.reference_file(self.store, OWNER, root["root_id"], "a.csv")
        (data / "a.csv").write_bytes(b"changed\n")
        native.verify_reference(self.store, OWNER, ref["ref_id"])
        from prims_ds12 import recovery
        recovery.backup(self.store, OWNER, self.run_dir / "bk")
        recovery.restore_inspect(self.run_dir / "bk", self.run_dir / "rs")
        evs = self.events()
        (ver,) = self.by(evs, event="verify_reference.finish")
        self.assertEqual((ver["outcome"], ver["content"], ver["level"]), ("held", "mismatch", "WARNING"))
        (rs,) = self.by(evs, event="restore_inspect.finish")
        self.assertEqual((rs["result"], rs["semantic_match"]), ("inspection_ready", True))
        self.assertTrue(self.by(evs, event="backup.finish", result="complete"))


class SinkTests(DiagTest):
    level = "INFO"

    def test_no_duplicate_handlers_and_no_propagation(self):
        for _ in range(3):
            st = diagnostics.configure("cli", self.log_dir, "INFO")
        lg = logging.getLogger(diagnostics.LOGGER_NAME)
        self.assertFalse(lg.propagate)
        self.assertEqual(st["handlers"], 1)
        self.assertEqual(sum(not isinstance(h, logging.NullHandler) for h in lg.handlers), 1)
        diagnostics.event(logging.INFO, "service", "probe.once")
        self.assertEqual(len(self.by(self.events(), event="probe.once")), 1)

    def test_rotation_bounded_per_run(self):
        st = diagnostics.configure("cli", self.log_dir, "DEBUG", max_bytes=4096, backups=2)
        for _ in range(600):
            diagnostics.event(logging.DEBUG, "service", "probe.rotate", count_items=1)
        diagnostics.shutdown(emit=False)
        mine = sorted(p for p in self.log_dir.iterdir() if p.name.startswith(st["path"].split("\\")[-1].split("/")[-1]))
        self.assertEqual(len(mine), 3)  # base + 2 rotated; older rotations discarded
        for p in mine:
            self.assertLessEqual(p.stat().st_size, 4096 + 400)
            for line in p.read_text(encoding="utf-8").splitlines():
                json.loads(line)

    def test_unavailable_destination_degrades_without_affecting_operation(self):
        missing = self.run_dir / "no-such-parent" / "logs"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            st = diagnostics.configure("cli", missing, "INFO")
        self.assertEqual((st["sink"], st["degraded"], st["path"]), ("unavailable", True, None))
        self.assertFalse(missing.exists())
        before = self.store.last_seq()
        self.capture()
        self.assertEqual(self.store.last_seq(), before + 1)
        self.assertIn("degraded", err.getvalue())
        self.assertNotIn(str(self.run_dir), err.getvalue())

    def test_log_dir_inside_repository_refused(self):
        inside = PKG_ROOT / f"logs-refused-{uuid.uuid4().hex[:8]}"
        with contextlib.redirect_stderr(io.StringIO()):
            st = diagnostics.configure("cli", inside, "INFO")
        self.assertEqual(st["sink"], "refused")
        self.assertFalse(inside.exists())

    def test_sink_failure_mid_run_keeps_commit_single_and_reports_once(self):
        lg = logging.getLogger(diagnostics.LOGGER_NAME)
        handler = next(h for h in lg.handlers if not isinstance(h, logging.NullHandler))
        handler.stream.close()
        handler.stream = FailingStream()
        before = self.store.last_seq()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            res = self.capture()
            self.capture("plain")
        self.assertEqual(res["outcome"], "saved")
        self.assertEqual(self.store.last_seq(), before + 2)  # no retry, no rollback of the commit
        self.assertEqual(service.source_view(self.store, OWNER, res["source_id"])["revisions"][0]["revision"], 1)
        st = diagnostics.status()
        self.assertTrue(st["degraded"])
        self.assertGreater(st["dropped_events"], 1)
        self.assertEqual(err.getvalue().count("degraded"), 1)
        self.assertNotIn("CANARY", err.getvalue())
        handler.stream = None  # let shutdown close cleanly

    def test_logs_separate_from_authoritative_history(self):
        _, _, ready = self.ready_proposal()
        evs = self.events()
        self.assertTrue(evs)
        self.assertFalse(list(self.store_dir.glob("*.jsonl")))
        kinds = {r[0] for r in self.store.conn.execute("SELECT DISTINCT kind FROM commit_log")}
        self.assertFalse({k for k in kinds if "diag" in k or "log" in k})
        tables = {r[0] for r in self.store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertFalse({t for t in tables if "diag" in t})


class RedactionCanaryTests(DiagTest):
    def test_no_sensitive_values_in_logs_or_stderr(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            diagnostics.configure("cli", self.log_dir, "DEBUG", stderr=True)
            note = f"{CANARIES[0]} token {CANARIES[1]} {CANARIES[6]} measured 光谱仪A 3 times"
            src = service.capture_source(self.store, OWNER, self.dom, note, FIXTURE["captured_at"])
            for fn in (service.query, service.list_candidates, service.search_sources):
                try:
                    fn(self.store, OWNER, self.dom, CANARIES[2])
                except PrimsError:
                    pass
            req = self.request(src["source_id"])
            provider_like = json.dumps({"role": "assistant", "content": CANARIES[3], "api_key": CANARIES[1]})
            with self.assertRaises(PrimsError):
                service.ingest_response(self.store, OWNER, req["request_id"], provider_like)
            secret_dir = self.run_dir / CANARIES[5]
            secret_dir.mkdir()
            root = native.bind_root(self.store, OWNER, self.dom, str(secret_dir))
            with contextlib.suppress(PrimsError):
                native.reference_file(self.store, OWNER, root["root_id"], "missing-" + CANARIES[2] + ".csv")
            with mock.patch.object(service, "_like_escape", side_effect=RuntimeError(CANARIES[4])):
                with self.assertRaises(RuntimeError):
                    service.list_candidates(self.store, OWNER, self.dom, "x")
        blob = self.raw_log() + err.getvalue()
        self.assertIn("unexpected_exception", blob)
        for c in CANARIES + [str(self.run_dir), OWNER, self.dom, src["source_id"], req["request_id"],
                             FIXTURE["domain"]]:
            self.assertNotIn(c, blob, c)


class CLIDiagnosticsTests(SliceTest):
    def cli(self, *args, log=True, level="DEBUG"):
        extra = ["--log-dir", str(self.run_dir / "cli-logs"), "--log-level", level, "--log-stderr"] if log else []
        return subprocess.run([sys.executable, "-X", "utf8", "-B", "-m", "prims_ds12", *extra, *args],
                              cwd=PKG_ROOT, capture_output=True, timeout=120)

    def cli_logs(self):
        d = self.run_dir / "cli-logs"
        return "".join(p.read_text(encoding="utf-8") for p in sorted(d.iterdir())) if d.exists() else ""

    def test_stdout_stays_single_json_document(self):
        self.store.close()
        plain = self.cli("status", str(self.store_dir), log=False)
        logged = self.cli("status", str(self.store_dir))
        self.assertEqual((plain.returncode, logged.returncode), (0, 0))
        a, b = json.loads(plain.stdout.decode("utf-8")), json.loads(logged.stdout.decode("utf-8"))
        self.assertEqual(set(a), set(b))
        self.assertEqual(a["counts"], b["counts"])
        self.assertEqual(b["diagnostics"]["sink"], "file")
        q = self.cli("query", str(self.store_dir), "--actor", "stranger", "--domain", FIXTURE["domain"],
                     "--term", CANARIES[2])
        self.assertEqual(q.returncode, 3)
        self.assertEqual(json.loads(q.stdout.decode("utf-8"))["outcome"], "denied")
        for line in q.stderr.decode("utf-8").splitlines():  # stderr mirror: JSON events only
            self.assertEqual(json.loads(line)["schema"], diagnostics.EVENT_SCHEMA)
        self.assertNotIn(CANARIES[2], self.cli_logs() + q.stderr.decode("utf-8"))
        self.store = Store.open(self.store_dir)

    def test_unexpected_cli_exception_is_sanitized(self):
        self.store.close()
        missing = self.run_dir / f"{CANARIES[5]}" / "note.txt"
        r = self.cli("capture", str(self.store_dir), "--actor", OWNER, "--domain", FIXTURE["domain"],
                     "--text-file", str(missing))
        self.assertEqual(r.returncode, 4)
        out = json.loads(r.stdout.decode("utf-8"))
        self.assertEqual((out["outcome"], out["code"], out["exc_class"]),
                         ("unknown", "unexpected_exception", "FileNotFoundError"))
        self.assertRegex(out["diagnostic_corr"], r"^op-[0-9a-f]{32}$")
        stderr, logs = r.stderr.decode("utf-8"), self.cli_logs()
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn(CANARIES[5], stderr + logs)
        fin = [json.loads(line) for line in logs.splitlines() if '"cli_command.finish"' in line][-1]
        self.assertEqual((fin["level"], fin["outcome"], fin["code"], fin["corr"]),
                         ("ERROR", "unknown", "unexpected_exception", out["diagnostic_corr"]))
        self.assertTrue(any(f.startswith("prims_ds12/cli.py:") for f in fin["frames"]))
        self.assertIn('"exit_code":4', logs)
        self.store = Store.open(self.store_dir)


if __name__ == "__main__":
    unittest.main()
