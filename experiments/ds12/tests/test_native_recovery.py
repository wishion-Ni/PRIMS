"""Native non-copying reference, path envelope, writer exclusion, restart,
consistent backup, isolated restore and late fixture responses after restore."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from support import FIXTURE, OWNER, PKG_ROOT, SliceTest
from prims_ds12 import fixture_model, native, recovery, service
from prims_ds12.store import PrimsError, Store


def snapshot_tree(root: Path) -> dict:
    out = {}
    for p in sorted(root.rglob("*")):
        st = p.stat()
        out[p.relative_to(root).as_posix()] = (
            p.is_dir(), st.st_size, st.st_mtime_ns, None if p.is_dir() else p.read_bytes())
    return out


class NativeReferenceTests(SliceTest):
    def setUp(self):
        super().setUp()
        self.native_root = self.run_dir / "native"
        self.native_root.mkdir()
        for f in FIXTURE["native_files"]:
            p = self.native_root / Path(f["rel"])
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "x", encoding="utf-8", newline="") as fh:
                fh.write(f["text"])
        self.root_id = native.bind_root(self.store, OWNER, self.dom, str(self.native_root))["root_id"]

    def test_reference_does_not_copy_or_modify_native_bytes(self):
        before = snapshot_tree(self.native_root)
        store_files_before = sorted(p.name for p in self.store_dir.iterdir())
        refs = [native.reference_file(self.store, OWNER, self.root_id, f["rel"], self.ids["film"])
                for f in FIXTURE["native_files"]]
        for r in refs:
            self.assertFalse(r["copied"])
            self.assertEqual(native.verify_reference(self.store, OWNER, r["ref_id"])["content"], "verified")
        self.assertEqual(snapshot_tree(self.native_root), before)
        self.assertEqual(sorted(p.name for p in self.store_dir.iterdir()), store_files_before)
        q = service.query(self.store, OWNER, self.dom, term="氧化镓")
        self.assertEqual(len(q["items"][0]["native_refs"]), 2)
        self.assertEqual(refs[1]["original_name"], "样品 scan 002.csv")

    def test_unsupported_relative_paths_held(self):
        for rel in ("../outside.csv", "raw/../../x", "C:/abs.csv", "/abs.csv", "\\\\server\\share\\a",
                    "raw/scan_001.csv:stream", "raw/CON.txt", "raw/nul", "raw/trailing. ", "", "raw//x"):
            with self.assertRaises(PrimsError, msg=rel) as ctx:
                native.reference_file(self.store, OWNER, self.root_id, rel)
            self.assertIn(ctx.exception.outcome, ("unsupported", "unavailable"), rel)
        self.assertEqual(self.counts()["native_ref"], 0)

    def test_unsupported_roots_held(self):
        for path in ("\\\\server\\share", "//server/share", "\\\\?\\C:\\x", "relative\\root",
                     "C:\\" + "a" * 300):
            with self.assertRaises(PrimsError, msg=path) as ctx:
                native.bind_root(self.store, OWNER, self.dom, path)
            self.assertIn(ctx.exception.outcome, ("unsupported", "unavailable"), path)

    def test_long_relative_path_held(self):
        with self.assertRaises(PrimsError) as ctx:
            native.reference_file(self.store, OWNER, self.root_id, "d/" * 140 + "f.csv")
        self.assertOutcome(ctx, "unsupported", "long_path")

    def test_reparse_point_held(self):
        link = self.native_root / "linked"
        target = self.run_dir / "elsewhere"
        target.mkdir()
        (target / "x.csv").write_text("a,b\n", encoding="utf-8")
        try:
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
            else:
                os.symlink(target, link)
        except (OSError, AttributeError, NotImplementedError) as exc:
            self.skipTest(f"cannot create link/junction here: {exc}")
        with self.assertRaises(PrimsError) as ctx:
            native.reference_file(self.store, OWNER, self.root_id, "linked/x.csv")
        self.assertOutcome(ctx, "unsupported", "reparse_point")

    def test_missing_and_changed_reference_reported(self):
        r = native.reference_file(self.store, OWNER, self.root_id, "raw/scan_001.csv")
        with self.assertRaises(PrimsError) as ctx:
            native.reference_file(self.store, OWNER, self.root_id, "raw/absent.csv")
        self.assertOutcome(ctx, "unavailable", "missing")
        # Synthetic external edit by "another application"; the store itself never writes here.
        with open(self.native_root / "raw" / "scan_001.csv", "a", encoding="utf-8") as fh:
            fh.write("420,0.2\n")
        self.assertEqual(native.verify_reference(self.store, OWNER, r["ref_id"])["content"], "mismatch")
        os.rename(self.native_root / "raw" / "scan_001.csv", self.native_root / "raw" / "moved.csv")
        v = native.verify_reference(self.store, OWNER, r["ref_id"])
        self.assertEqual((v["availability"], v["code"]), ("unavailable", "missing"))


class WriterRestartTests(SliceTest):
    def test_second_writer_is_refused(self):
        with self.assertRaises(PrimsError) as ctx:
            Store.open(self.store_dir)
        self.assertOutcome(ctx, "locked", "writer_active")

    def test_store_inside_git_checkout_refused(self):
        with self.assertRaises(PrimsError) as ctx:
            Store.genesis(PKG_ROOT / "never-created-store", OWNER, "x")
        self.assertOutcome(ctx, "unsupported", "inside_repository")
        self.assertFalse((PKG_ROOT / "never-created-store").exists())

    def test_genesis_never_reuses_existing_target(self):
        with self.assertRaises(PrimsError) as ctx:
            Store.genesis(self.store_dir, OWNER, "x")
        self.assertOutcome(ctx, "conflict", "target_exists")

    def test_restart_preserves_source_record_receipt(self):
        src, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        r = service.admit_group(self.store, OWNER, "op-r", ready["proposal_id"], 1, "g1", g["digest"])
        before = self.counts()
        self.reopen()
        self.assertEqual(self.counts(), before)
        self.assertEqual(service.source_view(self.store, OWNER, src["source_id"])["revisions"][0]["text"],
                         FIXTURE["notes"]["main"])
        again = service.admit_group(self.store, OWNER, "op-r", ready["proposal_id"], 1, "g1", g["digest"])
        self.assertEqual(again["created"], r["created"])

    def test_descriptor_mismatch_holds_open(self):
        self.store.close()
        desc = self.store_dir / "store-descriptor.json"
        d = json.loads(desc.read_text(encoding="utf-8"))
        d["lineage_id"] = "lin_forged"
        desc.write_text(json.dumps(d), encoding="utf-8")
        with self.assertRaises(PrimsError) as ctx:
            Store.open(self.store_dir)
        self.assertOutcome(ctx, "held", "descriptor_mismatch")
        self.store = Store.genesis(self.run_dir / "store2", OWNER, "x")  # for cleanup


class BackupRestoreTests(SliceTest):
    def setUp(self):
        super().setUp()
        src, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        self.receipt = service.admit_group(self.store, OWNER, "op-b", ready["proposal_id"], 1, "g1",
                                           g["digest"])
        # A request still in flight when the backup is taken (delayed response later).
        self.src2 = self.capture()
        self.inflight = self.request(self.src2["source_id"], ["光谱仪A"])
        self.inflight_raw = fixture_model.propose(self.inflight["context"])
        self.backup_dir = self.run_dir / "backup-1"
        self.bk = recovery.backup(self.store, OWNER, self.backup_dir)

    def restore(self, name="restore-1"):
        return recovery.restore_inspect(self.backup_dir, self.run_dir / name)

    def test_backup_complete_and_verified(self):
        self.assertEqual(self.bk["outcome"], "complete")
        manifest = recovery.verify_backup(self.backup_dir)
        self.assertEqual(manifest["cutoff"]["commit_seq"], self.store.last_seq())
        self.assertTrue((self.backup_dir / recovery.MARKER).is_file())
        self.assertFalse(any(p.name.startswith("staging-") for p in self.backup_dir.iterdir()))

    def test_backup_never_overwrites_destination(self):
        with self.assertRaises(PrimsError) as ctx:
            recovery.backup(self.store, OWNER, self.backup_dir)
        self.assertOutcome(ctx, "conflict", "target_exists")

    def test_backup_requires_authority(self):
        with self.assertRaises(PrimsError) as ctx:
            recovery.backup(self.store, "intruder", self.run_dir / "backup-x")
        self.assertOutcome(ctx, "denied")
        self.assertFalse((self.run_dir / "backup-x").exists())

    def test_restore_is_isolated_with_new_instance_and_lineage(self):
        res = self.restore()
        self.assertEqual(res["outcome"], "inspection_ready", res)
        self.assertFalse(res["promoted"])
        self.assertTrue(res["semantic_match"])
        ident, orig = res["identity"], self.store.identity()
        self.assertEqual(ident["store_id"], orig["store_id"])
        self.assertNotEqual(ident["store_instance_id"], orig["store_instance_id"])
        self.assertNotEqual(ident["lineage_id"], orig["lineage_id"])
        self.assertEqual(ident["parent_lineage_id"], orig["lineage_id"])
        self.assertEqual(ident["parent_cutoff_seq"], str(self.bk["cutoff"]["commit_seq"]))
        self.assertEqual(ident["role"], "restore_inspection")
        self.assertEqual(res["suspended"], {"requests": 1, "approvals": 1})  # all historical approvals
        with Store.open(self.run_dir / "restore-1") as r:
            q = service.query(r, OWNER, self.dom, term="measurement")
            self.assertEqual(q["items"][0]["object_id"], self.receipt["created"][0]["object_id"])
            with self.assertRaises(PrimsError) as ctx:
                service.capture_source(r, OWNER, self.dom, "new note")
            self.assertOutcome(ctx, "held", "not_primary")

    def test_restore_never_overwrites_target(self):
        self.restore()
        with self.assertRaises(PrimsError) as ctx:
            self.restore()
        self.assertOutcome(ctx, "conflict", "target_exists")

    def test_tampered_or_incomplete_backup_held(self):
        db = self.backup_dir / recovery.PAYLOAD_DIR / "store.sqlite"
        data = bytearray(db.read_bytes())
        data[-1] ^= 0xFF
        db.write_bytes(bytes(data))  # synthetic corruption of our own backup copy
        with self.assertRaises(PrimsError) as ctx:
            self.restore("restore-t")
        self.assertOutcome(ctx, "held", "member_mismatch")
        (self.backup_dir / recovery.MARKER).rename(self.backup_dir / "marker.removed")
        with self.assertRaises(PrimsError) as ctx:
            self.restore("restore-u")
        self.assertOutcome(ctx, "held", "no_completion_marker")

    def test_delayed_response_after_restore_never_admitted_or_replayed(self):
        self.restore()
        with Store.open(self.run_dir / "restore-1") as r:
            before = service.counts(r)
            res = service.ingest_response(r, OWNER, self.inflight["request_id"], self.inflight_raw)
            self.assertEqual((res["outcome"], res["code"], res["admitted"]),
                             ("held", "request_not_current_instance", False))
            self.assertFalse(res["persisted"])
            self.assertEqual(service.counts(r), before)
            statuses = {row[0] for row in r.conn.execute("SELECT status FROM proposal_request")}
            self.assertNotIn("pending", statuses)  # nothing left to auto-resend
            with self.assertRaises(PrimsError) as ctx:
                service.request_proposal(r, OWNER, self.src2["source_id"], ["光谱仪A"])
            self.assertOutcome(ctx, "held", "not_primary")

    def test_request_after_cutoff_unknown_in_restore_held(self):
        late_req = self.request(self.src2["source_id"], ["光谱仪A"])  # after backup cutoff
        raw = fixture_model.propose(late_req["context"])
        self.restore()
        with Store.open(self.run_dir / "restore-1") as r:
            before = service.counts(r)
            res = service.ingest_response(r, OWNER, late_req["request_id"], raw)
            self.assertEqual((res["outcome"], res["code"]), ("held", "unmatched_request"))
            self.assertEqual(service.counts(r), before)

    def test_old_approval_not_reusable_in_restore(self):
        src, _, ready = self.ready_proposal()
        g = self.approve_first(ready)
        bdir = self.run_dir / "backup-2"
        recovery.backup(self.store, OWNER, bdir)
        res = recovery.restore_inspect(bdir, self.run_dir / "restore-2")
        self.assertEqual(res["suspended"]["approvals"], 2)  # consumed + unconsumed
        with Store.open(self.run_dir / "restore-2") as r:
            with self.assertRaises(PrimsError) as ctx:
                service.admit_group(r, OWNER, "op-z", ready["proposal_id"], 1, "g1", g["digest"])
            self.assertOutcome(ctx, "held", "not_primary")

    def test_primary_remains_usable_after_inspection(self):
        self.restore()
        late = service.ingest_response(self.store, OWNER, self.inflight["request_id"], self.inflight_raw)
        self.assertEqual(late["outcome"], "proposal_ready")  # original instance, original request
        self.assertEqual(service.capture_source(self.store, OWNER, self.dom, "after restore")["outcome"],
                         "saved")


class CLITests(unittest.TestCase):
    def test_cli_demo_and_error_exit(self):
        from support import runtime_root
        env = dict(os.environ)
        cmd = [sys.executable, "-X", "utf8", "-B", "-m", "prims_ds12", "demo", "--runtime", str(runtime_root())]
        proc = subprocess.run(cmd, cwd=PKG_ROOT, capture_output=True, env=env, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        out = json.loads(proc.stdout.decode("utf-8"))
        steps = out["steps"]
        self.assertTrue(steps["distinct_capture_ids"])
        self.assertTrue(steps["retry_returns_same_receipt"])
        self.assertTrue(steps["restart_counts_equal"])
        self.assertEqual(steps["restore"]["outcome"], "inspection_ready")
        self.assertEqual(steps["late_response_after_restore"]["outcome"], "held")
        bad = subprocess.run([sys.executable, "-X", "utf8", "-B", "-m", "prims_ds12", "status",
                              str(runtime_root() / "no-such-store")], cwd=PKG_ROOT, capture_output=True,
                             timeout=60)
        self.assertEqual(bad.returncode, 3)
        self.assertEqual(json.loads(bad.stdout.decode("utf-8"))["code"], "no_store")


if __name__ == "__main__":
    unittest.main()
