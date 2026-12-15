"""Regressions for defects confirmed by the internal adversarial review (R1-I01-A01).

Each test names the finding it pins (REL-*, AUT-*, TRA-*, CAN-*, INT-*). Schema
findings are exercised with raw SQL (``RawDB``) because the structural rules
must hold against direct writers, not only against the service layer.
Synthetic data only; stores live under the external lab root.
"""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import unittest
from datetime import timedelta
from unittest import mock

from prims.cli import main as cli
from prims.core import canonical, diagnostics, timeutil
from prims.core.errors import PrimsError
from prims.service import capture as capture_mod
from prims.service.facade import PrimsFacade
from prims.store import connection, integrity, schema
from tests.support.storekit import session
from tests.support import load_fixture, new_case_dir, remove_case_dir, owner_of
from tests.support.rawdb import T0, RawDB
from tests.support.storekit import synthetic_store


def _cat(db: RawDB) -> None:
    db.load_catalog(load_fixture("ds10/catalog.json"))


class RawSchemaRegressions(unittest.TestCase):
    def setUp(self) -> None:
        self.db = RawDB()
        _cat(self.db)

    def refused(self, rule: str, fn) -> None:
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            fn()
        self.assertIn(rule, str(cm.exception))

    # REL-01 -----------------------------------------------------------------
    def test_rel01_insert_or_replace_cannot_resurrect_or_rewrite(self) -> None:
        db = self.db
        gid, = db.conn.execute("SELECT grant_id FROM grant_ WHERE capability = 'admit'").fetchone()
        with db.txn("grant_revoke", "grant_revoke") as t:
            db.x("UPDATE grant_ SET grant_status = 'revoked', status_seq = ? WHERE grant_id = ?", t.seq, gid)
        row = db.conn.execute("SELECT * FROM grant_ WHERE grant_id = ?", (gid,)).fetchone()

        def replace_grant():
            with db.txn("grant_issue", "grant_issue") as t:
                vals = list(row)
                cols = [r[1] for r in db.x("PRAGMA table_info(grant_)")]
                vals[cols.index("grant_status")] = "active"
                vals[cols.index("status_seq")] = t.seq
                vals[cols.index("created_seq")] = t.seq
                vals[cols.index("operation_pk")] = t.op
                db.x(f"INSERT OR REPLACE INTO grant_ VALUES ({','.join('?' * len(vals))})", *vals)
        self.refused("NO_DELETE", replace_grant)
        self.assertEqual(db.one("SELECT grant_status FROM grant_ WHERE grant_id = ?", gid), "revoked")

        actor_row = db.conn.execute("SELECT * FROM actor WHERE actor_id = ?", (db.actor,)).fetchone()

        def replace_actor():
            with db.txn("actor_create", "actor_create") as t:
                db.x("REPLACE INTO actor VALUES (?, 'software', 'rewritten', ?)", actor_row[0], t.seq)
        self.refused("NO_DELETE", replace_actor)

    def test_rel01_connection_enables_recursive_triggers(self) -> None:
        case = new_case_dir("rel01")
        try:
            conn = connection.connect(case / "x.sqlite3", create=True)
            try:
                self.assertEqual(conn.execute("PRAGMA recursive_triggers").fetchone()[0], 1)
                self.assertEqual(connection.pragma_report(conn)["recursive_triggers"], 1)
            finally:
                conn.close()
        finally:
            remove_case_dir(case)

    # REL-02 -----------------------------------------------------------------
    def test_rel02_operation_kind_must_equal_commit_kind(self) -> None:
        db = self.db
        with db.txn("retire", "retire") as t:
            db.x("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ?", t.seq)

        def smuggle():
            db.conn.execute("BEGIN IMMEDIATE")
            try:
                op = db.nid("op")
                db.x("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                     "committed_utc) VALUES (?,?,?,?,?,?)", db.lin, "retire", op, db.actor, 1, T0)
                db.insert_operation(op, "manual_create", db.max_seq(), domain=db.d1, issuer="cli", actor=db.actor,
                                    op_id=op)
            finally:
                db.conn.execute("ROLLBACK")
        self.refused("OPERATION_TXN_KIND", smuggle)

    # REL-03 -----------------------------------------------------------------
    def test_rel03_rows_cannot_join_a_committed_transaction(self) -> None:
        db = self.db
        rec = db.create_record(db.d1)
        seq, op = db.conn.execute("SELECT seq, operation_pk FROM commit_log ORDER BY seq DESC LIMIT 1").fetchone()

        def piggyback_revision():
            db.conn.execute("BEGIN IMMEDIATE")
            try:
                db._insert_revision(rec, 2, db.d1, "specimen", {"label": "late"}, type("T", (), {"seq": seq, "op": op}),
                                    1)
            finally:
                db.conn.execute("ROLLBACK")
        # Two independent guards refuse it (sealed seq; completed operation); either may fire first.
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            piggyback_revision()
        self.assertTrue({"COMMIT_SEALED", "OPERATION_SETTLED"} & set(str(cm.exception).split(":")))

        def piggyback_actor():
            db.conn.execute("BEGIN IMMEDIATE")
            try:
                db.x("INSERT INTO actor VALUES (?, 'person', 'late actor', ?)", db.nid("actor"), seq)
            finally:
                db.conn.execute("ROLLBACK")
        self.refused("COMMIT_SEALED", piggyback_actor)

    def test_rel03_commit_without_seal_is_refused(self) -> None:
        db = self.db
        db.conn.execute("BEGIN IMMEDIATE")
        db.x("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, committed_utc) "
             "VALUES (?,?,?,?,?,?)", db.lin, "incident", None, db.actor, 1, T0)
        with self.assertRaises(sqlite3.IntegrityError):
            db.conn.execute("COMMIT")
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK")

    def test_rel03_operation_must_be_settled_before_seal(self) -> None:
        db = self.db
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with db.txn("manual_create", "manual_create", receipt=False):
                pass
        self.assertIn("COMMIT_OPERATION_OPEN", str(cm.exception))

    # REL-04 -----------------------------------------------------------------
    def _approved(self):
        db = self.db
        a = db.create_record(db.d1)
        s1 = db.capture(db.d1)
        req = db.request(db.d1, s1, [(a, 1)])
        p = db.proposal(req)
        g = db.group(p, "g1", [(a, 1)])
        return p, g, db.approve(g)

    def test_rel04_rejection_requires_invalidating_active_approval(self) -> None:
        db = self.db
        _, g, ap = self._approved()

        def reject():
            with db.txn("review_reject", "review_reject") as t:
                db.x("INSERT INTO group_decision VALUES (?,?,1,'rejected','synthetic',?,?,?)", db.nid("dec"), g,
                     db.actor, t.op, t.seq)
        self.refused("DECISION_ACTIVE_APPROVAL", reject)
        with db.txn("review_reject", "review_reject") as t:
            db.x("UPDATE approval SET approval_status = 'invalidated', status_seq = ? WHERE approval_id = ?", t.seq, ap)
            db.x("INSERT INTO group_decision VALUES (?,?,1,'rejected','synthetic',?,?,?)", db.nid("dec"), g,
                 db.actor, t.op, t.seq)
        self.assertEqual(db.one("SELECT approval_status FROM approval WHERE approval_id = ?", ap), "invalidated")

    def test_rel04_edit_requires_invalidating_active_approval(self) -> None:
        db = self.db
        p, _, ap = self._approved()

        def edit():
            with db.txn("review_edit", "review_edit") as t:
                payload = {"edited": True}
                db.x("INSERT INTO proposal_revision VALUES (?,2,?,?,'review_edit',?,1,?,?)", p,
                     canonical.canonical_text(payload), canonical.digest("prims.proposal.payload/1", payload),
                     db.actor, t.op, t.seq)
        self.refused("REVISION_ACTIVE_APPROVAL", edit)

    def test_rel04_admission_requires_current_revision_and_generation(self) -> None:
        # Defence in depth behind the forced invalidation: drop the forcing rule so a stale-but-active approval can
        # exist (as it could for any writer that skipped it), then show the admission itself is refused.
        db = self.db
        _, g, ap = self._approved()
        db.conn.execute("DROP TRIGGER group_decision_insert")
        with db.txn("review_reject", "review_reject") as t:
            db.x("INSERT INTO group_decision VALUES (?,?,1,'rejected','synthetic',?,?,?)", db.nid("dec"), g,
                 db.actor, t.op, t.seq)
        self.assertEqual(db.one("SELECT approval_status FROM approval WHERE approval_id = ?", ap), "active")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            db.admit(ap)
        self.assertIn("ADMISSION_NOT_CURRENT", str(cm.exception))
        self.assertEqual(db.count("group_admission"), 0)

    # REL-05 -----------------------------------------------------------------
    def test_rel05_context_candidates_must_equal_stored_set(self) -> None:
        db = self.db
        a = db.create_record(db.d1)
        b = db.create_record(db.d1, label="other")
        s1 = db.capture(db.d1)
        route = db.route()

        def forged():
            req = db.nid("req")
            ctx = {"request_id": req, "domain_id": db.d1, "catalog_version": db.catalog_version,
                   "source": {"source_id": s1, "revision": 1},
                   "candidates": [{"object_id": a, "revision": 1}, {"object_id": a, "revision": 1}]}
            dig = canonical.digest("prims.request.context/1", ctx)
            with db.txn("request") as t:
                sha = db.one("SELECT text_sha256 FROM source_capture WHERE source_id = ?", s1)
                db.x("INSERT INTO proposal_request VALUES (?,?,?,1,?,?,?,?,?,?,?,?,?,?,NULL,'1','tmpl/1',"
                     "'[\"source_text\"]',?)", req, db.d1, s1, route[0], route[1], db.catalog_version, db.actor, sha,
                     db.catalog_digest, dig, canonical.digest("prims.request.authority/1", {"r": req}), db.inst,
                     db.lin, t.seq)
                for o in (a, b):
                    db.x("INSERT INTO request_candidate VALUES (?,?,1,?,'exact_alias',?)", req, o, db.d1, t.seq)
                db.x("INSERT INTO request_context VALUES (?,?,?,?)", req, canonical.canonical_text(ctx), dig, t.seq)
        self.refused("REQUEST_CONTEXT_CANDIDATES", forged)

    # REL-06 -----------------------------------------------------------------
    def test_rel06_review_rows_bind_operation_domain_and_kind(self) -> None:
        db = self.db
        d2 = db.add_domain()
        a = db.create_record(db.d1)
        s1 = db.capture(db.d1)
        p = db.proposal(db.request(db.d1, s1, [(a, 1)]))
        g = db.group(p, "g1", [(a, 1)])

        def foreign_reject():
            with db.txn("review_reject", "review_reject", domain=d2) as t:
                db.x("INSERT INTO group_decision VALUES (?,?,1,'rejected','synthetic',?,?,?)", db.nid("dec"), g,
                     db.actor, t.op, t.seq)
        self.refused("DECISION_OPERATION", foreign_reject)

        def wrong_kind_defer():
            with db.txn("review_reject", "review_reject") as t:
                db.x("INSERT INTO group_decision VALUES (?,?,1,'deferred','synthetic',?,?,?)", db.nid("dec"), g,
                     db.actor, t.op, t.seq)
        self.refused("DECISION_OPERATION", wrong_kind_defer)

        def capture_kind_approval():
            g2 = db.group(p, "g2", [(a, 1)])
            orig = db.txn

            def as_capture(*args, **kw):
                return orig("capture", "capture", domain=d2, issuer=None)
            with mock.patch.object(db, "txn", as_capture):
                db.approve(g2)
        self.refused("APPROVAL_OPERATION", capture_kind_approval)

    # REL-07 -----------------------------------------------------------------
    def test_rel07_identifier_claim_evidence_must_be_same_record(self) -> None:
        db = self.db
        d2 = db.add_domain()
        a = db.create_record(db.d1)
        x = db.create_record(d2)
        s2 = db.capture(d2)
        with db.txn("manual_revise", "manual_revise", domain=d2) as t:
            db._insert_revision(x, 2, d2, "specimen", {"material": "Ga2O3"}, t, 1)
            ev = db.nid("ev")
            db.x("INSERT INTO field_evidence(evidence_id, domain_id, target_kind, record_id, record_revision, path, "
                 "evidence_origin, source_id, source_revision, certainty, epistemic_status, operation_pk, created_seq) "
                 "VALUES (?,?,'record',?,2,'attributes.material','proposal',?,1,'explicit_statement','reported',?,?)",
                 ev, d2, x, s2, t.op, t.seq) if False else None
        ev = db.one("SELECT evidence_id FROM field_evidence LIMIT 1")
        if ev is None:
            # Build a manual-entry evidence row on the d2 record through raw SQL.
            with db.txn("manual_revise", "manual_revise", domain=d2) as t:
                db._insert_revision(x, 3, d2, "specimen", {"material": "Ga2O3"}, t, 2)
                ms = db.nid("src")
                db.insert_source(ms, 1, d2, "{}", t, channel="manual_entry", mode="manual_structured")
                ev = db.nid("ev")
                db.x("INSERT INTO field_evidence(evidence_id, domain_id, target_kind, record_id, record_revision, "
                     "path, evidence_origin, source_id, source_revision, certainty, epistemic_status, operation_pk, "
                     "created_seq) VALUES (?,?,'record',?,3,'attributes.material','manual_entry',?,1,"
                     "'explicit_statement','reported',?,?)", ev, d2, x, ms, t.op, t.seq)

        def cross_domain_claim():
            with db.txn("identifier_claim_add", "identifier_claim_add") as t:
                db.x("INSERT INTO identifier_claim VALUES (?,?,?,'lab','','','S-1','S-1','unverified','active',?,?,?,?)",
                     db.nid("claim"), db.d1, a, ev, t.op, t.seq, t.seq)
        self.refused("CLAIM_EVIDENCE", cross_domain_claim)

    # REL-08 -----------------------------------------------------------------
    def test_rel08_failed_no_effect_cannot_keep_effects(self) -> None:
        db = self.db
        kind = db.one("SELECT kind FROM type_def WHERE type_key = 'specimen'")

        def fail_with_effect():
            with db.txn("manual_create", "manual_create", receipt=False) as t:
                rec = db.nid("rec")
                db.x("INSERT INTO record VALUES (?,?,?,?,1,?)", rec, db.d1, kind, "specimen", t.seq)
                db._insert_revision(rec, 1, db.d1, "specimen", {}, t, None)
                db.x("INSERT INTO operation_outcome VALUES (?, 'MAN_SYNTHETIC_FAIL', '{}', ?)", t.op, t.seq)
                db.x("UPDATE operation SET operation_state = 'failed_no_effect', state_seq = ? WHERE operation_pk = ?",
                     t.seq, t.op)
        self.refused("OPERATION_EFFECTS_EXIST", fail_with_effect)
        self.assertEqual(db.count("record"), 0)

        with db.txn("manual_create", "manual_create", receipt=False) as t:   # no effects: honest failure
            db.x("INSERT INTO operation_outcome VALUES (?, 'MAN_SYNTHETIC_FAIL', '{}', ?)", t.op, t.seq)
            db.x("UPDATE operation SET operation_state = 'failed_no_effect', state_seq = ? WHERE operation_pk = ?",
                 t.seq, t.op)

    # REL-09 -----------------------------------------------------------------
    def test_rel09_policy_insert_advances_domain_pointer(self) -> None:
        db = self.db
        with db.txn("policy_revise", "policy_revise") as t:
            db.x("INSERT INTO domain_policy VALUES (?,2,'owner_local',NULL,'durable_local',?,NULL,?)", db.d1, T0, t.seq)
        self.assertEqual(db.one("SELECT current_policy_revision FROM domain WHERE domain_id = ?", db.d1), 2)
        self.assertEqual(integrity.pointer_mismatches(db.conn), {})

    # REL-10 -----------------------------------------------------------------
    def test_rel10_no_receipt_for_unknown_or_held_operation(self) -> None:
        db = self.db
        with db.txn("checkpoint", "checkpoint", receipt=False) as t:
            db.x("INSERT INTO operation_outcome VALUES (?, 'OP_UNKNOWN_OUTCOME', '{}', ?)", t.op, t.seq)
            db.x("UPDATE operation SET operation_state = 'unknown', state_seq = ? WHERE operation_pk = ?", t.seq, t.op)
            op = t.op

        def late_receipt():
            # A later commit that names the unknown operation (a reconciliation-shaped commit) and receipts it.
            db.conn.execute("BEGIN IMMEDIATE")
            try:
                db.x("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                     "committed_utc) VALUES (?,?,?,?,1,?)", db.lin, "checkpoint", op, db.actor, T0)
                db.insert_receipt(op, db.max_seq())
            finally:
                db.conn.execute("ROLLBACK")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            late_receipt()
        self.assertTrue({"RECEIPT_OPERATION_STATE", "OPERATION_SETTLED"} & set(str(cm.exception).split(":")))
        self.assertEqual(db.one("SELECT operation_state FROM operation WHERE operation_pk = ?", op), "unknown")

    # REL-11 / AUT-06 --------------------------------------------------------------
    def test_rel11_extra_fts_objects_are_detected(self) -> None:
        db = self.db
        db.conn.execute(schema.fts_table_ddl(1))
        self.assertTrue(integrity.schema_matches(db.conn))
        self.assertTrue(integrity.fts_tables_match(db.conn))
        db.conn.execute("CREATE TABLE fts_dstash(x TEXT)")
        db.conn.execute("CREATE TRIGGER fts_d1_tamper AFTER INSERT ON fts_d1_content BEGIN "
                        "INSERT INTO fts_dstash VALUES (NEW.c0); END")
        self.assertFalse(integrity.schema_matches(db.conn) and integrity.fts_tables_match(db.conn))


class ServiceRegressions(unittest.TestCase):
    # AUT-04 / INT-01 / TRA-01 ------------------------------------------------------
    def test_refresh_projection_refuses_read_only_store(self) -> None:
        with synthetic_store("rr-proj") as kit:
            kit.facade.capture_source(kit.capture_request("rr-proj-1"))
            kit.reopen(read_only=True)
            with self.assertRaises(PrimsError) as cm:
                kit.facade.refresh_projection(actor=owner_of(kit.facade))
            self.assertEqual(cm.exception.code, "STORE_NOT_WRITABLE")
            self.assertEqual(session(kit.facade.store).conn.execute("SELECT projected_through FROM projection_state"
                                                           ).fetchone()[0], 0)

    # AUT-01 ---------------------------------------------------------------------------
    def test_hardlinked_database_alias_is_refused(self) -> None:
        with synthetic_store("rr-link", keep_open=False) as kit:
            with PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock):
                pass  # opens normally before any alias exists
            alias = kit.dev_root / "alias"
            alias.mkdir()
            (alias / "store-descriptor.json").write_bytes((kit.store_dir / "store-descriptor.json").read_bytes())
            try:
                os.link(kit.store_dir / "prims-store.sqlite3", alias / "prims-store.sqlite3")
            except OSError:
                self.skipTest("NOT_RUN: hard links unsupported on this volume")
            for target in (kit.store_dir, alias):
                with self.subTest(target=target.name):
                    with self.assertRaises(PrimsError) as cm:
                        PrimsFacade.open(target, dev_root=kit.dev_root, clock=kit.clock)
                    self.assertEqual(cm.exception.code, "STORE_PROFILE_MISMATCH")

    # AUT-02 / TRA-06 -----------------------------------------------------------------
    def test_bounded_grant_holds_but_unbounded_authority_survives_clock_rollback(self) -> None:
        with synthetic_store("rr-clock") as kit:
            f = kit.facade
            f.capture_source(kit.capture_request("rr-clock-1"))
            kit.clock.advance(days=-3)
            self.assertEqual(len(f.list_stream(actor=kit.actor, domain_id=kit.domain)["items"]), 1)
            self.assertFalse(f.capture_source(kit.capture_request("rr-clock-2", text="second"))["replayed"])
            kit.clock.advance(days=3)
            bob = f.create_actor({"operation_id": "rr-bob", "actor": kit.actor, "domain_id": kit.domain,
                                  "actor_kind": "person", "display_label": "Synthetic Bob"})["receipt"]["actor_id"]
            f.issue_grant({"operation_id": "rr-g", "actor": kit.actor, "domain_id": kit.domain, "grantee": bob,
                           "capability": "read", "valid_to": "2027-01-01T00:00:00Z"})
            kit.clock.advance(days=-3)
            with self.assertRaises(PrimsError) as cm:
                f.list_stream(actor=bob, domain_id=kit.domain)
            self.assertEqual((cm.exception.code, cm.exception.detail), ("OP_HELD", {"stage": "clock"}))

    # AUT-03 ---------------------------------------------------------------------------
    def test_policy_revision_carries_unstated_status_and_expiry(self) -> None:
        with synthetic_store("rr-pol") as kit:
            f = kit.facade
            base = {"actor": kit.actor, "domain_id": kit.domain}
            f.revise_policy(dict(base, operation_id="p1", offline_rule="durable_local", valid_to="2027-06-01T00:00:00Z"))
            f.revise_policy(dict(base, operation_id="p2", offline_rule="durable_local"))
            conn = session(f.store).conn
            self.assertEqual(conn.execute("SELECT valid_to_utc FROM domain_policy WHERE domain_id = ? ORDER BY "
                                          "policy_revision DESC LIMIT 1", (kit.domain,)).fetchone()[0],
                             "2027-06-01T00:00:00Z")
            d2 = f.create_domain(dict(base, operation_id="d2", label="Second"))["receipt"]["created_domain_id"]
            base2 = {"actor": kit.actor, "domain_id": d2}
            f.revise_policy(dict(base2, operation_id="p3", offline_rule="durable_local", domain_status="restricted"))
            f.revise_policy(dict(base2, operation_id="p4", offline_rule="durable_local"))
            self.assertEqual(conn.execute("SELECT domain_status FROM domain WHERE domain_id = ?", (d2,)).fetchone()[0],
                             "restricted")

    # TRA-03 / TRA-04 ---------------------------------------------------------------------
    def test_post_commit_genesis_failure_is_typed_and_reconcilable(self) -> None:
        case = new_case_dir("rr-gen")
        try:
            from prims.store import lifecycle
            root = lifecycle.prepare_dev_root(case / "devroot")
            with mock.patch.object(lifecycle, "_write_atomic", side_effect=OSError("synthetic")):
                with self.assertRaises(PrimsError) as cm:
                    PrimsFacade.create_store(root / "s", owner_label="O", domain_label="D", dev_root=root)
            setup_id = cm.exception.detail.get("setup_id")
            self.assertTrue(setup_id)
            self.assertTrue(cm.exception.detail.get("reconciliation_required"))
            with self.assertRaises(PrimsError) as cm2:
                PrimsFacade.create_store(root / "s", owner_label="Other", domain_label="D", dev_root=root,
                                         setup_id=setup_id)
            self.assertEqual(cm2.exception.code, "STORE_TARGET_EXISTS")
            info = PrimsFacade.create_store(root / "s", owner_label="O", domain_label="D", dev_root=root,
                                            setup_id=setup_id)
            self.assertTrue(info["reconciled"])
        finally:
            remove_case_dir(case)

    # TRA-07 / INT-09 --------------------------------------------------------------------
    def test_untyped_values_and_huge_integers_raise_typed_errors(self) -> None:
        with synthetic_store("rr-types") as kit:
            f = kit.facade
            for bad in ({"grantee": {"a": "b"}, "capability": "read"}, {"grantee": kit.actor, "capability": ["read"]}):
                with self.assertRaises(PrimsError):
                    f.revoke_grant(dict(bad, operation_id="rv", actor=kit.actor, domain_id=kit.domain))
            for call in (lambda: f.list_stream(actor=kit.actor, domain_id=kit.domain, after_seq=2 ** 70),
                         lambda: f.get_source(actor=kit.actor, domain_id=kit.domain, source_id="src_x", revision=2 ** 70)):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertIn(cm.exception.code, ("QRY_INVALID", "AUTH_NOT_FOUND_OR_DENIED"))

    # CAN-02 / CAN-04 / CAN-07 / CAN-08 -----------------------------------------------------
    def test_capture_validation_regressions(self) -> None:
        with synthetic_store("rr-cap") as kit:
            f = kit.facade
            # A well-formed expression whose anchor quotes text that is not there (only the anchor is wrong).
            good_anchor = {"kind": "relative", "literal": "昨天", "relative_anchor": {"start": 0, "end": 2, "quote": "昨天"},
                           "timezone": "+09:00", "precision": "day"}
            self.assertFalse(f.capture_source(kit.capture_request("cv-0", event_time_expression=good_anchor))["replayed"])
            bad_anchor = dict(good_anchor, literal="前天", relative_anchor={"start": 0, "end": 2, "quote": "前天"})
            cases = [
                ("fabricated_anchor", kit.capture_request("cv-1", event_time_expression=bad_anchor), "VAL_INVALID"),
                ("import_channel", kit.capture_request("cv-2", channel="import"), "VAL_INVALID"),
                ("nul_language", kit.capture_request("cv-3", original={"encoding": "UTF-8", "language": "en\x00zz",
                                                                       "normalization": "none", "text": "x"}),
                 "VAL_INVALID"),
                ("huge_context", kit.capture_request("cv-4", declared_context={"n": "\x01" * 70000}),
                 "CAP_PAYLOAD_TOO_LARGE"),
            ]
            for name, req, code in cases:
                with self.subTest(case=name):
                    with self.assertRaises(PrimsError) as cm:
                        f.capture_source(req)
                    self.assertEqual(cm.exception.code, code)
            self.assertFalse(timeutil.is_offset("+٠٨:٠٠"))

    # SC §12 candidate coverage (found while preparing the M-01 baseline) -----------------------------
    def test_candidates_beyond_the_scan_cap_are_found(self) -> None:
        with synthetic_store("rr-cand", catalog=True) as kit:
            f = kit.facade
            cat = load_fixture("ds10/catalog.json")["version"]
            ids = []
            for i in range(560):
                ids.append(f.create_record({"operation_id": f"rr-cand-{i}", "actor": kit.actor,
                                            "domain_id": kit.domain, "catalog_version": cat, "type": "specimen",
                                            "label": f"Synthetic specimen {i:04d}",
                                            "attributes": {"material": "Ga2O3"}})["receipt"]["record_id"])
            last = max(range(len(ids)), key=lambda i: ids[i])  # sorts last by id: outside any id-ordered window
            newest = len(ids) - 1

            def classes(mention):
                res = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention=mention)
                return res, [(i["object_id"], i["match_class"]) for i in res["items"]]
            for refreshed in (False, True):  # pending projection, then the projected index
                with self.subTest(refreshed=refreshed):
                    if refreshed:
                        while f.refresh_projection(actor=owner_of(f))["indexed"]:
                            pass
                    _, exact = classes(f"Synthetic specimen {last:04d}")  # equality is complete
                    self.assertEqual(exact, [(ids[last], "exact_alias")])
                    probe = last if refreshed else newest  # unprojected: the 500 newest pending are examined
                    res, sub = classes(f"specimen {probe:04d}")
                    self.assertEqual(sub, [(ids[probe], "substring")])
                    self.assertEqual((res["mode"], res["scan_capped"]), ("fts_trigram", not refreshed))
            folded = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention=f"SPECIMEN {last:04d}")
            self.assertEqual(folded["items"], [])  # index folds case; classes need exact containment
            short = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="05")
            self.assertEqual((short["mode"], short["scan_capped"], short["truncated"]), ("bounded_scan", True, True))

    # CAN-05 --------------------------------------------------------------------------------
    def test_catalog_with_unhashable_items_is_invalid(self) -> None:
        with synthetic_store("rr-catalog") as kit:
            cat = load_fixture("ds10/catalog.json")
            cat = json.loads(json.dumps(cat))
            cat["catalog_version"] = "prims.catalog/syn-bad"
            first = next(iter(cat["object_types"]))
            cat["object_types"][first]["attributes"]["bogus"] = {"enum": [{"a": 1}]} \
                if isinstance(cat["object_types"], dict) else None
            with self.assertRaises(PrimsError) as cm:
                kit.facade.install_catalog({"operation_id": "cat-bad", "actor": kit.actor, "domain_id": kit.domain,
                                            "catalog": cat})
            self.assertEqual(cm.exception.code, "CAT_INVALID")

    # CAN-06 --------------------------------------------------------------------------------
    def test_ascii_escaped_transport_within_scalar_limit_is_accepted(self) -> None:
        with synthetic_store("rr-ascii") as kit:
            req = kit.capture_request("ascii-1", text="\U0001D431" * 20000)
            raw = json.dumps(req).encode("ascii")
            self.assertEqual(kit.facade.capture_source_bytes(raw)["receipt"]["outcome"], "committed")

    # INT-02 / TRA-08 / INT-03 / INT-04 / INT-10 --------------------------------------------
    def test_cli_retry_and_output_regressions(self) -> None:
        with synthetic_store("rr-cli", keep_open=False) as kit:
            info = kit.info
            args = ["--dev-root", str(kit.dev_root), "capture", "--store", str(kit.store_dir), "--actor",
                    info["actor_id"], "--domain", info["domain_id"], "--operation-id", "cli-retry-1", "--text",
                    "µ synthetic retry \U0001F9EA"]

            def run(argv):
                buf = io.BytesIO()
                stream = io.TextIOWrapper(buf, encoding="cp1252", errors="strict")
                code = cli.main(argv, stdout=stream)
                stream.flush()
                return code, json.loads(buf.getvalue().decode("utf-8"))
            code1, out1 = run(args)
            self.assertEqual(code1, 0, out1)
            code2, out2 = run(args)
            self.assertEqual(code2, 0, out2)
            self.assertTrue(out2["result"]["replayed"])
            self.assertEqual(out1["result"]["receipt"], out2["result"]["receipt"])
            with mock.patch.object(PrimsFacade, "capture_source",
                                   side_effect=PrimsError("CAP_NOT_DURABLE", "x", durability="pending")):
                code3, out3 = run(args[:-4] + ["--text", "no id given"])
            self.assertEqual(code3, 5)
            self.assertTrue(out3.get("generated_operation_id", "").startswith("cli-"))
            code4, out4 = run(["--dev-root", str(kit.dev_root), "import", "--store", str(kit.store_dir), "--actor",
                               info["actor_id"], "--domain", info["domain_id"], "--file", str(kit.case / "missing.txt")])
            self.assertEqual(out4["error"]["code"], "CLI_INPUT_UNAVAILABLE")
            self.assertNotIn(str(kit.case), json.dumps(out4))

    # INT-07 / INT-08 ------------------------------------------------------------------------
    def test_diagnostic_and_detail_redaction(self) -> None:
        out = diagnostics.sanitize({"code": "src_" + "a" * 32, "event": "photoluminescence", "command": "C:secret.txt"})
        self.assertNotIn("src_" + "a" * 32, json.dumps(out))
        self.assertNotIn("secret", json.dumps(out))
        err = PrimsError("MAN_INVALID", "x", path="synthetic private note text here")
        self.assertNotIn("private", json.dumps(err.as_dict()))

    def test_cli_diagnostics_file_is_written_and_bounded(self) -> None:
        with synthetic_store("rr-diag", keep_open=False) as kit:
            diag = kit.case / "diag.jsonl"
            buf = io.StringIO()
            code = cli.main(["--dev-root", str(kit.dev_root), "--diag-file", str(diag), "status", "--store",
                             str(kit.store_dir), "--actor", kit.actor], stdout=buf)
            self.assertEqual(code, 0)
            lines = diag.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            event = json.loads(lines[0])
            self.assertEqual((event["event"], event["command"], event["exit"]), ("cli_command", "status", 0))
            self.assertNotIn(str(kit.case), lines[0])



class _PlanProxy:
    """Records every parameterized statement, so its plan is checked with the real parameters.

    Expanded SQL (trace callbacks) would substitute literals and hide plans that only fail with
    bound parameters, such as a partial index the planner cannot prove usable.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self.statements: list[tuple[str, tuple]] = []

    def execute(self, sql, params=()):
        self.statements.append((sql, tuple(params)))
        return self._conn.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


#: Tables that grow with use. A hot-path statement must reach them through a selective index.
GROWING = {"operation", "commit_log", "commit_seal", "receipt", "operation_outcome", "source_capture", "record",
           "record_revision", "record_alias", "identifier_claim", "field_evidence", "operation_anchor",
           "projection_marker", "relation_revision"}
#: Columns whose equality alone selects a large part of a growing table (found by the 100k baseline:
#: the pending-marker probe walked every record marker by (domain_id, target_kind)).
_LOW_CARDINALITY = "|".join(("domain_id", "lineage_id", "store_instance_id", "target_kind", "operation_kind",
                             "operation_state", "alias_status", "claim_status", "clock_status", "txn_kind", "field"))
_SQL_WORDS = {"WHERE", "JOIN", "LEFT", "CROSS", "INNER", "ON", "USING", "INDEXED", "ORDER", "GROUP", "LIMIT", "UNION",
              "SET", "AND", "OR"}
#: Statements that walk an index in order and stop at a small LIMIT (SC §12 bounded scans).
BOUNDED = ("ORDER BY seq DESC LIMIT 1", "ORDER BY captured_at_us DESC LIMIT 1",
           "ORDER BY s.recorded_seq DESC LIMIT ?", "WHERE r.domain_id = ? ORDER BY r.record_id LIMIT ?")


class ScaleRegressions(unittest.TestCase):
    """M-01 baseline findings: per-operation costs must not grow with the store."""

    def test_hot_path_statements_never_scan_growing_tables(self) -> None:
        # Found by the 10k baseline: replay lookup scanned operation (partial index vs bound kind),
        # candidate alias/label/identifier classes scanned the domain, per-record alias and
        # identifier reads scanned their tables, and projection deleted FTS rows by unindexed columns.
        from prims.service.query import SCAN_CAP
        with synthetic_store("rr-plan", catalog=True) as kit:
            f = kit.facade
            cat = load_fixture("ds10/catalog.json")["version"]
            proxy = _PlanProxy(session(f.store).conn)
            session(f.store).conn = proxy
            try:
                sids = [f.capture_source(kit.capture_request(f"rr-plan-c{i}", text=f"synthetic note {i} 退火"))
                        ["receipt"]["source_id"] for i in range(3)]
                rids = [f.create_record({"operation_id": f"rr-plan-r{i}", "actor": kit.actor, "domain_id": kit.domain,
                                         "catalog_version": cat, "type": "specimen", "label": f"Plan specimen {i}",
                                         "attributes": {"material": "Ga2O3"}, "aliases": [f"PLAN-{i}"]})
                        ["receipt"]["record_id"] for i in range(3)]
                f.capture_source(kit.capture_request("rr-plan-c0", text="synthetic note 0 退火"))  # replay
                f.refresh_projection(actor=owner_of(f))
                f.correct_capture({"operation_id": "rr-plan-fix", "actor": kit.actor, "domain_id": kit.domain,
                                   "source_id": sids[0], "base_revision": 1, "reason": "synthetic correction",
                                   "original": {"encoding": "UTF-8", "language": "zh-Hans+en",
                                                "normalization": "none", "text": "corrected synthetic note"}})
                f.refresh_projection(actor=owner_of(f))
                for mention in ("PLAN-1", "plan-1", "Plan specimen 1", "specimen", "zz"):
                    f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention=mention)
                f.get_record(actor=kit.actor, domain_id=kit.domain, record_id=rids[0])
                f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=sids[1])
                f.list_stream(actor=kit.actor, domain_id=kit.domain, after_seq=1, limit=5)
                for query in ("退火", "synthetic note"):
                    f.search_sources(actor=kit.actor, domain_id=kit.domain, query=query)
                f.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture", operation_id="rr-plan-c1")
            finally:
                session(f.store).conn = proxy._conn
            conn = session(f.store).conn
            checked, problems = 0, []
            for sql, params in proxy.statements:
                if sql.split(None, 1)[0].upper() not in ("SELECT", "WITH", "DELETE", "UPDATE"):
                    continue
                checked += 1
                bounded = any(b in sql for b in BOUNDED)
                if bounded and sql.rstrip().endswith("LIMIT ?"):
                    self.assertLessEqual(params[-1], SCAN_CAP + 1, sql)
                plan = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
                details = {node: line for (node, _parent, _n, line) in plan}
                names = {}  # plan lines name aliases ("SCAN o"): map them back to tables
                for t, alias in re.findall(r"\b(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?", sql, re.IGNORECASE):
                    names[t] = t
                    if alias and alias.upper() not in _SQL_WORDS:
                        names[alias] = t
                for (_node, parent, _n, line) in plan:
                    if re.fullmatch(r"(?:CORRELATED )?SCALAR SUBQUERY \d+", details.get(parent, "")) and \
                            re.search(r"\b(?:min|max)\(", sql):
                        continue  # min()/max() over an index prefix: a single seek
                    scan = re.match(r"SCAN (\w+)(?: |$)", line)
                    prefix = re.fullmatch(r"SEARCH (\w+) USING (?:COVERING )?INDEX \w+ \((.*)\)", line)
                    if prefix and not all(re.fullmatch(rf"(?:{_LOW_CARDINALITY})=\?", term)
                                          for term in prefix.group(2).split(" AND ")):
                        prefix = None  # some term is selective (an id, a value, or a bounded range)
                    table = names.get((scan or prefix).group(1)) if (scan or prefix) else None
                    if table in GROWING and not bounded:
                        problems.append((line, sql[:120]))
                    if re.search(r"VIRTUAL TABLE INDEX \d+:$", line):  # FTS scan with no MATCH or rowid bound
                        problems.append((line, sql[:120]))
            self.assertGreater(checked, 40)
            self.assertEqual(sorted(set(problems)), [])

    def test_deferred_fk_children_are_indexed(self) -> None:
        # The commit seal keeps a deferred FK outstanding for the whole operation, so SQLite
        # searches the children of every deferred FK that references a row being inserted
        # (found by the 10k baseline: every operation insert scanned commit_log).
        conn = sqlite3.connect(":memory:")
        try:
            schema.apply_schema(conn)
            deferred: dict[str, list[tuple[str, list[str]]]] = {}
            for (table, sql) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"):
                for m in re.finditer(r"FOREIGN KEY\s*\(([^)]*)\)\s*REFERENCES\s+(\w+)\s*\([^)]*\)\s*"
                                     r"DEFERRABLE INITIALLY DEFERRED", sql):
                    deferred.setdefault(m.group(2), []).append((table, [c.strip() for c in m.group(1).split(",")]))
                for line in sql.split("\n"):
                    m = re.match(r"\s*(\w+)\s+\w+\b.*?REFERENCES\s+(\w+)\s*\([^)]*\)\s*DEFERRABLE INITIALLY DEFERRED",
                                 line)
                    if m and m.group(1) != "FOREIGN":
                        deferred.setdefault(m.group(2), []).append((table, [m.group(1)]))
            self.assertEqual(sum(len(v) for v in deferred.values()), 19)  # every deferred FK was parsed
            self.assertIn(("commit_log", ["operation_pk"]), deferred["operation"])
            self.assertIn(("commit_log", ["seq"]), deferred["commit_seal"])
            # Parents written only by administrative operations (a few rows per store): their deferred
            # children are searched once per such operation. lineage has one row per lineage.
            admin_only, tiny = {"actor", "domain", "domain_policy", "lineage"}, {"lineage"}
            self.assertLessEqual(admin_only, set(deferred))
            for parent, children in sorted(deferred.items()):
                for table, cols in children:
                    if parent in admin_only or table in tiny:
                        continue
                    with self.subTest(parent=parent, child=table):
                        q = f"SELECT 1 FROM {table} WHERE " + " AND ".join(f"{c} = ?" for c in cols)
                        plan = conn.execute("EXPLAIN QUERY PLAN " + q, (1,) * len(cols)).fetchone()[3]
                        self.assertRegex(plan, r"^SEARCH \w+ USING (?:COVERING |INTEGER PRIMARY KEY|PRIMARY KEY|INDEX)")
                        self.assertNotRegex(plan, r"\((?:domain_id|lineage_id)=\?\)$")
        finally:
            conn.close()

    def test_reprojection_replaces_only_the_previous_rows_of_a_target(self) -> None:
        from prims.service.query import FTS_SLOTS
        with synthetic_store("rr-reproj", catalog=True) as kit:
            f = kit.facade
            cat = load_fixture("ds10/catalog.json")["version"]
            keep = f.capture_source(kit.capture_request("rr-rp-keep", text="unchanged alpha note"))["receipt"]
            sid = f.capture_source(kit.capture_request("rr-rp-c", text="first alpha note"))["receipt"]["source_id"]
            rid = f.create_record({"operation_id": "rr-rp-r", "actor": kit.actor, "domain_id": kit.domain,
                                   "catalog_version": cat, "type": "specimen", "label": "Old alpha label",
                                   "attributes": {"material": "Ga2O3"}, "aliases": ["ALPHA-B", "ALPHA-A"]}
                                  )["receipt"]["record_id"]
            while f.refresh_projection(actor=owner_of(f))["indexed"]:
                pass
            f.correct_capture({"operation_id": "rr-rp-fix", "actor": kit.actor, "domain_id": kit.domain,
                               "source_id": sid, "base_revision": 1, "reason": "synthetic correction",
                               "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                                            "text": "second beta note"}})
            f.revise_record({"operation_id": "rr-rp-rev", "actor": kit.actor, "domain_id": kit.domain,
                             "record_id": rid, "base_revision": 1, "reason": "synthetic correction",
                             "label": "New beta label", "attributes": {"material": "Ga2O3"}})
            while f.refresh_projection(actor=owner_of(f))["indexed"]:
                pass
            conn = session(f.store).conn
            ordinal = conn.execute("SELECT domain_ordinal FROM domain WHERE domain_id = ?", (kit.domain,)).fetchone()[0]
            table = schema.fts_table_name(ordinal)

            def rows(target):
                return conn.execute(f"SELECT rowid, body, target_revision, field FROM {table} WHERE target_id = ? "
                                    "ORDER BY rowid", (target,)).fetchall()
            self.assertEqual([r[1:] for r in rows(sid)], [("second beta note", 2, "text")])
            self.assertEqual([r[1:] for r in rows(rid)], [("New beta label", 2, "label"), ("ALPHA-A", 2, "alias"),
                                                           ("ALPHA-B", 2, "alias")])
            self.assertEqual([r[1:] for r in rows(keep["source_id"])], [("unchanged alpha note", 1, "text")])
            # No stale rows anywhere: every target holds one revision in one marker's slot range.
            per_target = conn.execute(f"SELECT target_id, count(DISTINCT rowid / {FTS_SLOTS}), "
                                      f"count(DISTINCT target_revision) FROM {table} GROUP BY target_id").fetchall()
            self.assertGreaterEqual(len(per_target), 3)
            self.assertEqual({r[1:] for r in per_target}, {(1, 1)})
            found = f.search_sources(actor=kit.actor, domain_id=kit.domain, query="alpha note")["items"]
            self.assertEqual([i["source_id"] for i in found], [keep["source_id"]])
            beta = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="beta label")["items"]
            self.assertEqual([(i["object_id"], i["match_class"], i["revision"]) for i in beta], [(rid, "substring", 2)])
            self.assertEqual(f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="Old alpha")["items"], [])

if __name__ == "__main__":
    unittest.main()
