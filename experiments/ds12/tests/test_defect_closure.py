"""B-F02 regression tests: targeted exploration defect closure (synthetic data only).

Each test reproduces a defect observed on the frozen input 4262fbb and asserts the
repaired, typed outcome plus the absence of unauthorized or duplicate writes.
"""

from __future__ import annotations

import builtins
import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURE, OWNER, PKG_ROOT, SliceTest
from prims_ds12 import canonical, diagnostics, fixture_model, native, recovery, service
from prims_ds12.canonical import StrictJSONError, canonical_bytes, strict_loads
from prims_ds12.cli import typed_attributes
from prims_ds12.store import PrimsError, Store

HUGE = "9" * 5000


def huge_int_body(payload: dict) -> bytes:
    """A size-valid (well under 64 KiB) response carrying a 5,000-digit integer."""
    p = copy.deepcopy(payload)
    p["groups"][0]["operations"][0]["attributes"]["attempt_count"] = 0
    body = json.dumps(p, ensure_ascii=False).replace('"attempt_count": 0', '"attempt_count": ' + HUGE)
    return body.encode("utf-8")


class StrictIntegerTests(SliceTest):
    """B-P2-01."""

    def test_bounded_integer_parsing(self):
        limit_before = sys.get_int_max_str_digits()
        for ok in ("0", "-0", str(2 ** 53), str(-(2 ** 53)), "1" * 16):
            if abs(int(ok)) <= 2 ** 53:
                self.assertEqual(strict_loads(ok), int(ok))
        for bad in (HUGE, "-" + HUGE, "1" * 17, str(2 ** 53 + 1), str(-(2 ** 53) - 1)):
            with self.assertRaises(StrictJSONError):
                strict_loads(bad)
            with self.assertRaises(StrictJSONError):
                strict_loads('{"a":[' + bad + "]}")
        self.assertEqual(sys.get_int_max_str_digits(), limit_before)  # global limit untouched

    def test_huge_integer_response_is_typed_malformed_and_consumes_request(self):
        src = self.capture()
        req = self.request(src["source_id"])
        body = huge_int_body(self.fixture_payload(req))
        self.assertLess(len(body), canonical.MAX_BYTES)
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            service.ingest_response(self.store, OWNER, req["request_id"], body)
        self.assertOutcome(ctx, "rejected", "malformed_response")
        held_id = ctx.exception.detail["held_id"]
        after = self.counts()
        self.assertEqual(after["held_response"], before["held_response"] + 1)
        for table in ("proposal", "object", "relation", "admission_receipt", "approval"):
            self.assertEqual(after[table], before[table], table)
        row = self.store.conn.execute("SELECT * FROM held_response WHERE held_id=?", (held_id,)).fetchone()
        self.assertEqual(row["claimed_request_id"], req["request_id"])
        self.assertEqual(row["raw_sha256"], "sha256:" + hashlib.sha256(body).hexdigest())  # inert digest only
        self.assertEqual(row["raw_bytes"], len(body))
        status = self.store.conn.execute("SELECT status FROM proposal_request WHERE request_id=?",
                                         (req["request_id"],)).fetchone()[0]
        self.assertEqual(status, "responded")
        # the attempt is spent: a later (valid) response is late, never a retry
        late = service.ingest_response(self.store, OWNER, req["request_id"],
                                       fixture_model.propose(req["context"]))
        self.assertEqual((late["outcome"], late["code"]), ("held", "duplicate_or_late_response"))
        self.assertEqual(self.counts()["proposal"], before["proposal"])


class ManualValidationTests(SliceTest):
    """B-P2-02: manual create/revise enforce the same catalog type rules as AI admission."""

    BAD_EVENT_ATTRS = {
        "bool as int": {"attempt_count": True},
        "float as int": {"attempt_count": 1.0},
        "text as int": {"attempt_count": "3"},
        "int out of range": {"attempt_count": 2 ** 53 + 1},
        "int as text": {"observation": 5},
        "list": {"observation": [1]},
        "object": {"observation": {"a": 1}},
        "marker 1": {"observation": {"unknown": 1}},
        "marker 1.0": {"observation": {"unknown": 1.0}},
        "marker extra key": {"observation": {"unknown": True, "x": 1}},
        "null": {"observation": None},
        "lone surrogate": {"observation": "a\ud800"},
        "unknown name": {"bogus": "x"},
        "non-text name": {5: "x"},
        "text too long": {"observation": "x" * 4001},
    }

    def assertNoObjectWrite(self, fn, code="invalid_object", outcome="rejected"):
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            fn()
        self.assertOutcome(ctx, outcome, code)
        self.assertEqual(self.counts(), before)
        return ctx.exception

    def test_create_rejects_what_ai_admission_rejects(self):
        for name, attrs in self.BAD_EVENT_ATTRS.items():
            with self.subTest(name):
                self.assertNoObjectWrite(lambda: service.create_object_manual(
                    self.store, OWNER, self.dom, "measurement_event", "m", attrs))

    def test_ai_path_uses_the_same_rules(self):
        from prims_ds12.proposal import object_field_problems
        for name, attrs in self.BAD_EVENT_ATTRS.items():
            if name in ("lone surrogate", "non-text name"):
                continue  # not representable in strict JSON; covered by the parser
            with self.subTest(name):
                src = self.capture()
                req = self.request(src["source_id"])
                payload = self.fixture_payload(req)
                payload["groups"][0]["operations"][0]["attributes"] = attrs
                raw = json.dumps(payload, ensure_ascii=False)
                with self.assertRaises(PrimsError) as ctx:
                    self.ingest(req, raw)
                self.assertIn(ctx.exception.code, ("invalid_proposal", "malformed_response"))
                self.assertTrue(object_field_problems("measurement_event", "m", attrs))

    def test_create_label_alias_and_container_rules(self):
        cases = {
            "empty label": dict(label="  "),
            "label surrogate": dict(label="x\udc00"),
            "label not text": dict(label=5),
            "label too long": dict(label="x" * 201),
            "alias not list": dict(aliases="abc"),
            "alias not text": dict(aliases=[5]),
            "alias empty": dict(aliases=[" "]),
            "alias surrogate": dict(aliases=["b\ud800"]),
            "alias duplicate": dict(aliases=["a", "a"]),
            "too many aliases": dict(aliases=[f"a{i}" for i in range(33)]),
            "attributes not dict": dict(attributes=[("material", "Si")]),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                args = dict(label="x", attributes={}, aliases=[])
                args.update(kw)
                self.assertNoObjectWrite(lambda: service.create_object_manual(
                    self.store, OWNER, self.dom, "specimen", args["label"], args["attributes"], args["aliases"]))
        self.assertNoObjectWrite(lambda: service.create_object_manual(self.store, OWNER, self.dom, ["x"], "x"),
                                 code="unknown_type")

    def test_valid_manual_values_round_trip_exactly(self):
        res = service.create_object_manual(
            self.store, OWNER, self.dom, "measurement_event", "m",
            {"attempt_count": 3, "observation": "?", "status": {"unknown": True}, "occurred_literal": ""},
            ["b", "a"])
        row = self.store.conn.execute("SELECT attributes FROM object_revision WHERE object_id=?",
                                      (res["object_id"],)).fetchone()
        self.assertEqual(json.loads(row[0]), {"attempt_count": 3, "observation": "?",
                                              "status": {"unknown": True}, "occurred_literal": ""})
        aliases = [r[0] for r in self.store.conn.execute("SELECT alias FROM alias WHERE object_id=? ORDER BY alias",
                                                          (res["object_id"],))]
        self.assertEqual(aliases, ["a", "b"])

    def test_revise_enforces_rules_and_exact_expected_revision(self):
        oid = self.ids["film"]
        for name, kw in {
            "bool revision": dict(expected_revision=True, label="r"),
            "float revision": dict(expected_revision=1.0, label="r"),
            "text revision": dict(expected_revision="1", label="r"),
            "zero revision": dict(expected_revision=0, label="r"),
        }.items():
            with self.subTest(name):
                self.assertNoObjectWrite(lambda: service.revise_object(self.store, OWNER, oid, **kw),
                                         code="invalid_revision")
        for name, kw in {
            "unknown attribute": dict(attributes={"bogus": "x"}),
            "bool attribute": dict(attributes={"material": True}),
            "label surrogate": dict(label="z\ud800"),
            "label object": dict(label={"x": 1}),
            "label empty": dict(label=""),
            "attributes list": dict(attributes=["x"]),
        }.items():
            with self.subTest(name):
                self.assertNoObjectWrite(lambda: service.revise_object(self.store, OWNER, oid, 1, **kw))
        res = service.revise_object(self.store, OWNER, oid, 1, attributes={"material": "Ga2O3", "note": "?"})
        self.assertEqual(res["revision"], 2)
        revs = self.store.conn.execute("SELECT revision, attributes FROM object_revision WHERE object_id=? "
                                       "ORDER BY revision", (oid,)).fetchall()
        self.assertEqual([r[0] for r in revs], [1, 2])  # previous revision kept
        self.assertEqual(json.loads(revs[0][1]), {"material": "Ga2O3"})
        self.assertNoObjectWrite(lambda: service.revise_object(self.store, OWNER, oid, 1, label="stale"),
                                 code="stale_base", outcome="conflict")

    def test_revise_failure_rolls_back_atomically(self):
        oid = self.ids["film"]
        before = self.counts()

        def boom(*_a, **_k):
            raise RuntimeError("injected")
        with mock.patch.object(self.store, "commit", side_effect=boom):
            with self.assertRaises(RuntimeError):
                service.revise_object(self.store, OWNER, oid, 1, label="x")
        self.assertFalse(self.store.conn.in_transaction)
        self.assertEqual(self.counts(), before)


class TypedCLIAttributeTests(SliceTest):
    """B-P2-02: explicit typed CLI attribute representation (no implicit coercion)."""

    def test_typed_attribute_parsing(self):
        self.assertEqual(typed_attributes(["note=?"], None, None), {"note": "?"})
        self.assertEqual(typed_attributes(["note=a=b"], ["attempt_count=-3"], ["status"]),
                         {"note": "a=b", "attempt_count": -3, "status": {"unknown": True}})
        self.assertEqual(typed_attributes(["note="], None, None), {"note": ""})
        for bad in ("attempt_count=3.0", "attempt_count=true", "attempt_count=+3", "attempt_count= 3",
                    "attempt_count=٣", "attempt_count=" + "1" * 17, "attempt_count", "attempt_count="):
            with self.subTest(bad), self.assertRaises(PrimsError) as ctx:
                typed_attributes(None, [bad], None)
            self.assertOutcome(ctx, "rejected", "invalid_integer_literal")
        with self.assertRaises(PrimsError) as ctx:
            typed_attributes(["note=a"], None, ["note"])
        self.assertOutcome(ctx, "rejected", "duplicate_attribute")
        with self.assertRaises(PrimsError) as ctx:
            typed_attributes(["noequals"], None, None)
        self.assertOutcome(ctx, "rejected", "invalid_attribute_argument")

    def test_real_process_cli_add_object(self):
        store_dir = self.store_dir
        self.store.close()
        base = [sys.executable, "-X", "utf8", "-B", "-m", "prims_ds12", "add-object", str(store_dir),
                "--actor", OWNER, "--domain", FIXTURE["domain"], "--type", "measurement_event", "--label", "m"]

        def cli(*extra):
            p = subprocess.run(base + list(extra), cwd=PKG_ROOT, capture_output=True, timeout=60)
            out = json.loads(p.stdout.decode("utf-8")) if p.stdout.strip() else None
            return p.returncode, out

        code, out = cli("--int-attr", "attempt_count=3", "--text-attr", "observation=?", "--unknown-attr", "status")
        self.assertEqual((code, out["outcome"]), (0, "saved"))
        oid = out["object_id"]
        self.assertEqual(cli("--text-attr", "attempt_count=3")[1]["code"], "invalid_object")  # text in int field
        self.assertEqual(cli("--int-attr", "attempt_count=3.0")[1]["code"], "invalid_integer_literal")
        self.assertEqual(cli("--int-attr", "attempt_count=" + HUGE)[1]["code"], "invalid_integer_literal")
        self.assertEqual(cli("--attr", "observation=?")[0], 2)  # old ambiguous flag is gone (argparse error)
        self.store = Store.open(store_dir)
        row = self.store.conn.execute("SELECT attributes FROM object_revision WHERE object_id=?", (oid,)).fetchone()
        self.assertEqual(json.loads(row[0]), {"attempt_count": 3, "observation": "?", "status": {"unknown": True}})
        self.assertEqual(self.store.conn.execute("SELECT count(*) FROM object WHERE label='m'").fetchone()[0], 1)


class TwoGroupMixin:
    def two_group_ready(self):
        src = self.capture()
        req = self.request(src["source_id"])
        payload = self.fixture_payload(req)
        g2 = copy.deepcopy(payload["groups"][0])
        g2["group_key"] = "g2"
        for op in g2["operations"]:
            if op.get("temp_id"):
                op["temp_id"] += "_2"
            for end in ("subject", "object"):
                if isinstance(op.get(end), dict) and "temp_id" in op[end]:
                    op[end]["temp_id"] += "_2"
        payload["groups"].append(g2)
        ready = self.ingest(req, payload)
        self.assertEqual([g["group_key"] for g in ready["review"]["groups"]], ["g1", "g2"])
        return ready

    def group(self, pid, key):
        view = service.review(self.store, OWNER, pid)
        return view, next(g for g in view["groups"] if g["group_key"] == key)

    def payload_group(self, pid, key):
        row = self.store.conn.execute("SELECT payload FROM proposal WHERE proposal_id=? ORDER BY revision DESC "
                                      "LIMIT 1", (pid,)).fetchone()
        return copy.deepcopy(next(g for g in json.loads(row[0])["groups"] if g["group_key"] == key))


class GroupIdentityTests(TwoGroupMixin, SliceTest):
    """B-P2-03: stable group identity; no duplicate admission through re-keying,
    new proposal revisions or new operation IDs."""

    def dispose(self, pid, how):
        view, g1 = self.group(pid, "g1")
        if how == "admitted":
            service.approve_group(self.store, OWNER, pid, view["revision"], "g1", g1["digest"])
            service.admit_group(self.store, OWNER, f"{how}-op-first", pid, view["revision"], "g1", g1["digest"])
        else:
            service.reject_group(self.store, OWNER, pid, "g1")

    def test_disposed_group_cannot_be_rekeyed_or_edited(self):
        for how in ("admitted", "rejected"):
            with self.subTest(how):
                ready = self.two_group_ready()
                pid = ready["proposal_id"]
                self.dispose(pid, how)
                before = self.counts()
                for key in ("g1-rekeyed", "g1"):
                    edited = self.payload_group(pid, "g1")
                    edited["group_key"] = key
                    edited["summary"] = "changed"
                    with self.assertRaises(PrimsError) as ctx:
                        service.edit_group(self.store, OWNER, pid, 1, "g1", edited)
                    self.assertOutcome(ctx, "conflict", "group_already_disposed")
                self.assertEqual(self.counts(), before)

    def test_pending_group_cannot_be_rekeyed(self):
        ready = self.two_group_ready()
        pid = ready["proposal_id"]
        before = self.counts()
        for key in ("g-new", "g1", ""):
            edited = self.payload_group(pid, "g2")
            edited["group_key"] = key
            with self.subTest(key), self.assertRaises(PrimsError) as ctx:
                service.edit_group(self.store, OWNER, pid, 1, "g2", edited)
            self.assertOutcome(ctx, "rejected", "group_identity_immutable")
        self.assertEqual(self.counts(), before)

    def test_editing_other_group_does_not_resurrect_disposed_group(self):
        for how in ("admitted", "rejected"):
            with self.subTest(how):
                ready = self.two_group_ready()
                pid = ready["proposal_id"]
                _, g2_old = self.group(pid, "g2")
                service.approve_group(self.store, OWNER, pid, 1, "g2", g2_old["digest"])  # rev-1 approval
                self.dispose(pid, how)
                objects = self.counts()["object"]
                edited = self.payload_group(pid, "g2")
                edited["summary"] = "edited g2"
                rev2 = service.edit_group(self.store, OWNER, pid, 1, "g2", edited)
                self.assertEqual(rev2["revision"], 2)
                view, g1 = self.group(pid, "g1")
                self.assertEqual(g1["disposition"], how)  # still disposed under revision 2
                with self.assertRaises(PrimsError) as ctx:
                    service.approve_group(self.store, OWNER, pid, 2, "g1", g1["digest"])
                self.assertOutcome(ctx, "conflict", "group_already_disposed")
                for op_id in (f"{how}-op-first", f"{how}-op-new-1", f"{how}-op-new-2"):
                    with self.assertRaises(PrimsError) as ctx:
                        service.admit_group(self.store, OWNER, op_id, pid, 2, "g1", g1["digest"])
                    if how == "admitted" and op_id == f"{how}-op-first":
                        self.assertOutcome(ctx, "conflict", "operation_payload_mismatch")
                    else:
                        self.assertOutcome(ctx, "conflict", "group_already_disposed")
                # the revision-1 approval of g2 is invalidated by the new revision
                with self.assertRaises(PrimsError) as ctx:
                    service.admit_group(self.store, OWNER, f"{how}-op-g2-old", pid, 1, "g2", g2_old["digest"])
                self.assertOutcome(ctx, "held", "superseded_revision")
                self.assertEqual(self.counts()["object"], objects)
                # g2 at revision 2 still admits normally, exactly once
                _, g2 = self.group(pid, "g2")
                service.approve_group(self.store, OWNER, pid, 2, "g2", g2["digest"])
                r = service.admit_group(self.store, OWNER, f"{how}-op-g2", pid, 2, "g2", g2["digest"])
                self.assertEqual(r["outcome"], "admitted")
                with self.assertRaises(PrimsError) as ctx:
                    service.admit_group(self.store, OWNER, f"{how}-op-g2-again", pid, 2, "g2", g2["digest"])
                self.assertOutcome(ctx, "conflict", "group_already_disposed")
                self.assertEqual(self.counts()["object"], objects + len(r["created"]))
                self.assertEqual(self.store.conn.execute(
                    "SELECT count(*) FROM group_disposition WHERE proposal_id=?", (pid,)).fetchone()[0], 2)


class RejectAndReportingTests(TwoGroupMixin, SliceTest):
    def test_repeated_reject_is_idempotent_and_reject_after_admit_conflicts(self):
        ready = self.two_group_ready()
        pid = ready["proposal_id"]
        first = service.reject_group(self.store, OWNER, pid, "g1")
        self.assertNotIn("replayed", first)
        before = self.counts()
        again = service.reject_group(self.store, OWNER, pid, "g1")
        self.assertEqual((again["outcome"], again["replayed"]), ("rejected_by_reviewer", True))
        self.assertEqual(self.counts(), before)
        _, g2 = self.group(pid, "g2")
        service.approve_group(self.store, OWNER, pid, 1, "g2", g2["digest"])
        service.admit_group(self.store, OWNER, "op-g2", pid, 1, "g2", g2["digest"])
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            service.reject_group(self.store, OWNER, pid, "g2")
        self.assertOutcome(ctx, "conflict", "group_already_disposed")
        self.assertEqual(self.counts(), before)
        self.assertFalse(self.store.conn.in_transaction)

    def test_committed_proposal_reported_truthfully_without_review_grant(self):
        dom = service.add_domain(self.store, "proposer", "lab-proposer")
        self.store.conn.execute("UPDATE grant_ SET operations=? WHERE actor='proposer'",
                                (json.dumps(["capture", "query", "propose"]),))
        src = service.capture_source(self.store, "proposer", dom, FIXTURE["notes"]["main"], FIXTURE["captured_at"])
        req = service.request_proposal(self.store, "proposer", src["source_id"], [])
        before = self.counts()
        res = service.ingest_response(self.store, "proposer", req["request_id"],
                                      fixture_model.propose(req["context"]))
        self.assertEqual(res["outcome"], "proposal_ready")
        self.assertIsNone(res["review"])  # no review view (source quotes) disclosed
        self.assertFalse(res["review_available"])
        self.assertEqual(self.counts()["proposal"], before["proposal"] + 1)
        with self.assertRaises(PrimsError) as ctx:
            service.review(self.store, "proposer", res["proposal_id"])
        self.assertOutcome(ctx, "denied", "not_found_or_denied")

    def test_held_response_in_inspection_store_has_no_fabricated_id(self):
        src = self.capture()
        req = self.request(src["source_id"])
        raw = fixture_model.propose(req["context"])
        recovery.backup(self.store, OWNER, self.run_dir / "bk")
        recovery.restore_inspect(self.run_dir / "bk", self.run_dir / "rs")
        with Store.open(self.run_dir / "rs") as r:
            before = service.counts(r)
            res = service.ingest_response(r, OWNER, req["request_id"], raw)
            self.assertEqual((res["outcome"], res["persisted"], res["held_id"]), ("held", False, None))
            self.assertEqual(service.counts(r), before)

    def test_unmatched_delivery_is_not_attributed_to_another_actors_request(self):
        service.add_domain(self.store, "colleague", "lab-colleague")
        src = self.capture()
        req = self.request(src["source_id"])
        res = service.ingest_response(self.store, "colleague", req["request_id"], b'{"x":1}')
        self.assertEqual((res["outcome"], res["code"], res["persisted"]), ("held", "unmatched_request", True))
        row = self.store.conn.execute("SELECT claimed_request_id FROM held_response WHERE held_id=?",
                                      (res["held_id"],)).fetchone()
        self.assertIsNone(row[0])
        st = service.source_status(self.store, OWNER, src["source_id"])
        self.assertEqual([r["held_responses"] for r in st["requests"] if r["request_id"] == req["request_id"]], [0])
        unknown = service.ingest_response(self.store, "colleague", "req_does_not_exist", b'{"x":1}')
        self.assertEqual({k: unknown[k] for k in ("outcome", "code", "persisted")},
                         {k: res[k] for k in ("outcome", "code", "persisted")})
        # the requester's own attempt is untouched
        status = self.store.conn.execute("SELECT status FROM proposal_request WHERE request_id=?",
                                         (req["request_id"],)).fetchone()[0]
        self.assertEqual(status, "pending")


class GenericDenialTests(SliceTest):
    """Unknown and unauthorized look identical in affected lookup paths."""

    def test_unknown_and_unauthorized_are_identical(self):
        service.add_domain(self.store, "colleague", "lab-colleague")
        src = self.capture()
        req = self.request(src["source_id"])
        ready = self.ingest(req, self.fixture_payload(req))
        pid, g = ready["proposal_id"], ready["review"]["groups"][0]
        native_root = self.run_dir / "native"
        native_root.mkdir()
        (native_root / "a.csv").write_text("x", encoding="utf-8")
        root = native.bind_root(self.store, OWNER, self.dom, str(native_root))
        ref = native.reference_file(self.store, OWNER, root["root_id"], "a.csv")
        c = "colleague"
        pairs = {
            "source_view": lambda x: service.source_view(self.store, c, x or src["source_id"]),
            "source_status": lambda x: service.source_status(self.store, c, x or src["source_id"]),
            "correct_source": lambda x: service.correct_source(self.store, c, x or src["source_id"], "t"),
            "request_proposal": lambda x: service.request_proposal(self.store, c, x or src["source_id"], []),
            "revise_object": lambda x: service.revise_object(self.store, c, x or self.ids["film"], 1),
            "approve_group": lambda x: service.approve_group(self.store, c, x or pid, 9, "g1", g["digest"]),
            "edit_group": lambda x: service.edit_group(self.store, c, x or pid, 9, "g1", {}),
            "reject_group": lambda x: service.reject_group(self.store, c, x or pid, "g1"),
            "admit_group": lambda x: service.admit_group(self.store, c, "op-c", x or pid, 9, "g1", g["digest"]),
            "review": lambda x: service.review(self.store, c, x or pid),
            "reference_file": lambda x: native.reference_file(self.store, c, x or root["root_id"], "a.csv"),
            "verify_reference": lambda x: native.verify_reference(self.store, c, x or ref["ref_id"]),
        }
        before = self.counts()
        for name, fn in pairs.items():
            with self.subTest(name):
                answers = []
                for arg in ("id_unknown_0000", None):
                    with self.assertRaises(PrimsError) as ctx:
                        fn(arg)
                    answers.append(ctx.exception.as_dict())
                self.assertEqual(answers[0], answers[1])
                self.assertEqual((answers[0]["outcome"], answers[0]["code"]), ("denied", "not_found_or_denied"))
                self.assertNotIn("current_revision", answers[0])
        self.assertEqual(self.counts(), before)


class ManualSourceBindingTests(SliceTest):
    """Project Control static finding: manual create with a source from another domain."""

    def setUp(self):
        super().setUp()
        self.src = self.capture()  # domain A (owner)

    def assertNoLink(self, actor, domain):
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            service.create_object_manual(self.store, actor, domain, "specimen", "linked", {}, [],
                                         self.src["source_id"])
        self.assertOutcome(ctx, "denied", "not_found_or_denied")
        self.assertEqual(self.counts(), before)
        view = service.source_view(self.store, OWNER, self.src["source_id"])
        self.assertEqual(view["linked_objects"], [])

    def test_grantee_of_other_domain_cannot_link_foreign_source(self):
        dom_b = service.add_domain(self.store, "colleague", "lab-B")
        self.assertNoLink("colleague", dom_b)

    def test_actor_with_both_domains_cannot_cross_link(self):
        dom_b = service.add_domain(self.store, OWNER, "lab-B2")
        self.assertNoLink(OWNER, dom_b)

    def test_unknown_source_is_the_same_denial(self):
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            service.create_object_manual(self.store, OWNER, self.dom, "specimen", "x", {}, [], "src_unknown")
        self.assertOutcome(ctx, "denied", "not_found_or_denied")
        self.assertEqual(self.counts(), before)

    def test_source_access_rechecked_at_write_boundary(self):
        """Revocation between the pre-check and the write transaction still denies."""
        real_begin = self.store.begin

        def revoke_then_begin():
            self.store.conn.execute("UPDATE grant_ SET operations=? WHERE actor=? AND domain_id=?",
                                    (json.dumps(["admit"]), OWNER, self.dom))  # 'query' revoked
            real_begin()
        before = self.counts()
        with mock.patch.object(self.store, "begin", side_effect=revoke_then_begin):
            with self.assertRaises(PrimsError) as ctx:
                service.create_object_manual(self.store, OWNER, self.dom, "specimen", "x", {}, [],
                                             self.src["source_id"])
        self.assertOutcome(ctx, "denied", "not_found_or_denied")
        self.assertFalse(self.store.conn.in_transaction)
        self.assertEqual(self.counts(), before)

    def test_same_domain_link_still_works(self):
        res = service.create_object_manual(self.store, OWNER, self.dom, "specimen", "linked", {}, [],
                                           self.src["source_id"])
        view = service.source_view(self.store, OWNER, self.src["source_id"])
        self.assertEqual(view["linked_objects"], [res["object_id"]])


class MalformedArgumentTests(SliceTest):
    """Public service arguments: typed rejections, never storage/conversion exceptions."""

    def test_sweep(self):
        src = self.capture()
        req = self.request(src["source_id"])
        ready = self.ingest(req, self.fixture_payload(req))
        pid, g = ready["proposal_id"], ready["review"]["groups"][0]
        s, d = self.store, self.dom
        calls = {
            "candidates limit": lambda: service.list_candidates(s, OWNER, d, "硅片", None, "x"),
            "candidates limit nan": lambda: service.list_candidates(s, OWNER, d, "硅片", None, float("nan")),
            "candidates types item": lambda: service.list_candidates(s, OWNER, d, "硅片", [{"a": 1}]),
            "candidates types str": lambda: service.list_candidates(s, OWNER, d, "硅片", "specimen"),
            "query limit": lambda: service.query(s, OWNER, d, None, None, "x"),
            "query limit bool": lambda: service.query(s, OWNER, d, None, None, True),
            "query offset text": lambda: service.query(s, OWNER, d, None, None, 10, "x"),
            "query offset negative": lambda: service.query(s, OWNER, d, None, None, 10, -1),
            "query type object": lambda: service.query(s, OWNER, d, None, {"a": 1}),
            "recent offset object": lambda: service.recent_sources(s, OWNER, d, 10, {"a": 1}),
            "search limit float": lambda: service.search_sources(s, OWNER, d, "测量", 2.5),
            "request terms str": lambda: service.request_proposal(s, OWNER, src["source_id"], "光谱仪A"),
            "request terms too many": lambda: service.request_proposal(s, OWNER, src["source_id"], ["a"] * 21),
            "request transport": lambda: service.request_proposal(s, OWNER, src["source_id"], [], {"a": 1}),
            "approve revision text": lambda: service.approve_group(s, OWNER, pid, "1", "g1", g["digest"]),
            "approve revision bool": lambda: service.approve_group(s, OWNER, pid, True, "g1", g["digest"]),
            "edit group list": lambda: service.edit_group(s, OWNER, pid, 1, "g1", ["x"]),
            "edit key object": lambda: service.edit_group(s, OWNER, pid, 1, {"a": 1}, {}),
            "edit revision bool": lambda: service.edit_group(s, OWNER, pid, True, "g1", {}),
            "admit issuer object": lambda: service.admit_group(s, OWNER, "op", pid, 1, "g1", g["digest"], {"a": 1}),
            "admit actor object": lambda: service.admit_group(s, {"a": 1}, "op", pid, 1, "g1", g["digest"]),
            "add_domain label": lambda: service.add_domain(s, OWNER, {"a": 1}),
            "add_domain duplicate": lambda: service.add_domain(s, OWNER, FIXTURE["domain"]),
            "add_domain grantees str": lambda: service.add_domain(s, OWNER, "lab-z", "abc"),
            "add_domain grantee object": lambda: service.add_domain(s, OWNER, "lab-z", [{"a": 1}]),
            "revoke actor": lambda: service.revoke_grants(s, {"a": 1}, d),
            "bind root int": lambda: native.bind_root(s, OWNER, d, 5),
            "verify_backup int": lambda: recovery.verify_backup(5),
        }
        before = self.counts()
        for name, fn in calls.items():
            with self.subTest(name):
                try:
                    fn()
                except PrimsError as exc:
                    self.assertIn(exc.outcome, ("rejected", "conflict", "unsupported", "denied"), exc.as_dict())
                except Exception as exc:  # pragma: no cover - the failure being guarded
                    self.fail(f"{name}: uncontrolled {type(exc).__name__}")
                else:
                    self.fail(f"{name}: accepted")
        self.assertEqual(self.counts(), before)
        self.assertFalse(s.conn.in_transaction)


class DiagnosticsEnumTests(unittest.TestCase):
    def test_malformed_enum_values_are_redacted_not_raised(self):
        for field in ("component", "outcome", "txn"):
            for value in (["x"], {"a": 1}, {"ok"}, b"ok", 1):
                with self.subTest(field=field, value=type(value).__name__):
                    out = diagnostics.sanitize({field: value})
                    self.assertEqual(out[field], diagnostics.REDACTED)
        diagnostics.event(diagnostics.logging.INFO, "service", "probe", outcome=["x"], txn={"a": 1})


class RestoreConfinementTests(SliceTest):
    """B-R01: manifest member paths and completion marker are validated before any read."""

    def setUp(self):
        super().setUp()
        self.capture()
        self.bk = self.run_dir / "bk"
        recovery.backup(self.store, OWNER, self.bk)
        outside = self.run_dir / "outside"
        outside.mkdir()
        self.canary = outside / "store.sqlite"
        shutil.copyfile(self.bk / "payload" / "store.sqlite", self.canary)  # synthetic canary
        (outside / "canary-marker.txt").write_text("synthetic canary, outside the backup envelope",
                                                   encoding="utf-8")
        self.canary_sha = recovery._file_sha256(self.canary)
        self.n = 0

    def copy_backup(self):
        self.n += 1
        b = self.run_dir / f"bk-{self.n}"
        shutil.copytree(self.bk, b)
        return b

    def rewrite(self, b, mutate_manifest=None, marker_bytes=None):
        man = json.loads((b / recovery.MANIFEST).read_text(encoding="utf-8"))
        if mutate_manifest:
            mutate_manifest(man)
        mb = canonical_bytes(man)
        (b / recovery.MANIFEST).write_bytes(mb)
        marker = {"generation_id": man["generation_id"],
                  "manifest_sha256": "sha256:" + hashlib.sha256(mb).hexdigest(),
                  "verified": ["integrity_check"]}
        (b / recovery.MARKER).write_bytes(marker_bytes if marker_bytes is not None else canonical_bytes(marker))
        return b

    def assertRefused(self, b, outcome, code, reason=None):
        opened = []
        real_open = builtins.open

        def recording_open(file, *a, **k):
            opened.append(str(file))
            return real_open(file, *a, **k)
        target = self.run_dir / f"rs-{self.n}-{code}"
        with mock.patch.object(builtins, "open", side_effect=recording_open), \
                mock.patch.object(io, "open", side_effect=recording_open):  # pathlib reads use io.open
            with self.assertRaises(PrimsError) as ctx:
                recovery.restore_inspect(b, target)
        self.assertOutcome(ctx, outcome, code)
        if reason is not None:
            self.assertEqual(ctx.exception.detail.get("reason"), reason)
        canary_dir = os.path.normcase(str(self.canary.parent.resolve()))
        touched = [p for p in opened if os.path.normcase(str(Path(p).resolve())).startswith(canary_dir)]
        self.assertEqual(touched, [], "a file outside the backup envelope was opened")
        self.assertFalse(target.exists(), "restore target created despite refusal")

    def point_member(self, path):
        def m(man):
            man["members"][0]["path"] = path
            man["members"][0]["sha256"] = self.canary_sha
        return m

    def test_escaping_member_paths(self):
        for path, reason in (("../outside/store.sqlite", "traversal"),
                             ("payload/../../outside/store.sqlite", "traversal"),
                             ("..\\outside\\store.sqlite", "traversal"),
                             (str(self.canary), "absolute"),
                             (self.canary.as_posix(), "absolute"),
                             ("/outside/store.sqlite", "absolute"),
                             ("\\\\server\\share\\store.sqlite", "absolute"),
                             ("payload/other.sqlite", "unexpected"),
                             ("payload\\store.sqlite", "unexpected"),
                             ("./payload/store.sqlite", "traversal")):
            with self.subTest(path):
                self.assertRefused(self.rewrite(self.copy_backup(), self.point_member(path)),
                                   "rejected", "unsupported_member_path", reason)

    def test_duplicate_and_extra_members(self):
        def dup(man):
            man["members"].append(dict(man["members"][0]))
        self.assertRefused(self.rewrite(self.copy_backup(), dup), "rejected", "unsupported_member_path",
                           "duplicate")

        def extra(man):
            man["members"].append({"path": "../outside/store.sqlite", "sha256": self.canary_sha})
        self.assertRefused(self.rewrite(self.copy_backup(), extra), "rejected", "unsupported_member_path",
                           "traversal")

        def empty(man):
            man["members"] = []
        self.assertRefused(self.rewrite(self.copy_backup(), empty), "rejected", "invalid_manifest")

    def test_malformed_completion_marker(self):
        for raw in (b"[]", b'"x"', b"{}", b"null", b'{"manifest_sha256":5}', b'{"a":1,"a":2}', b"\xff",
                    b'{"generation_id":"bkgen_' + b"0" * 32 + b'","manifest_sha256":"sha256:' + b"0" * 64
                    + b'","verified":["x"],"extra":1}', b"9" * 5000):
            with self.subTest(raw[:20]):
                self.assertRefused(self.rewrite(self.copy_backup(), marker_bytes=raw),
                                   "held", "invalid_completion_marker")

    def test_marker_generation_mismatch_and_manifest_structure(self):
        b = self.copy_backup()

        def other_gen(man):
            man["generation_id"] = "bkgen_" + "1" * 32
        self.rewrite(b, other_gen)
        mk = json.loads((b / recovery.MARKER).read_text(encoding="utf-8"))
        mk["generation_id"] = "bkgen_" + "2" * 32
        (b / recovery.MARKER).write_bytes(canonical_bytes(mk))
        self.assertRefused(b, "rejected", "invalid_manifest")
        for name, mutate in {
            "extra key": lambda m: m.update({"x": 1}),
            "kind": lambda m: m.update({"kind": "other"}),
            "cutoff bool": lambda m: m["cutoff"].update({"commit_seq": True}),
            "fingerprint": lambda m: m.update({"semantic_fingerprint": {}}),
            "members not list": lambda m: m.update({"members": {"path": recovery.MEMBER_PATH}}),
        }.items():
            with self.subTest(name):
                self.assertRefused(self.rewrite(self.copy_backup(), mutate), "rejected", "invalid_manifest")

    def test_unexpected_layout(self):
        b = self.rewrite(self.copy_backup())
        (b / "extra.txt").write_text("x", encoding="utf-8")
        self.assertRefused(b, "rejected", "unexpected_backup_layout")
        b = self.rewrite(self.copy_backup())
        (b / "payload" / "store.sqlite-wal").write_bytes(b"")
        self.assertRefused(b, "rejected", "unexpected_backup_layout")

    def test_hard_linked_member_refused(self):
        b = self.rewrite(self.copy_backup(), self.point_member(recovery.MEMBER_PATH))
        member = b / "payload" / "store.sqlite"
        member.unlink()
        try:
            os.link(self.canary, member)
        except OSError as exc:  # pragma: no cover - filesystem without hard links
            self.skipTest(f"hard links unavailable: {type(exc).__name__}")
        self.assertRefused(b, "rejected", "unsupported_link")

    def test_reparse_payload_directory_refused(self):
        b = self.rewrite(self.copy_backup(), self.point_member(recovery.MEMBER_PATH))
        shutil.rmtree(b / "payload")
        link = b / "payload"
        made = False
        try:
            import _winapi  # stdlib on Windows: directory junction, no privilege needed
            _winapi.CreateJunction(str(self.canary.parent), str(link))
            made = True
        except (ImportError, OSError, AttributeError):
            try:
                os.symlink(self.canary.parent, link, target_is_directory=True)
                made = True
            except (OSError, NotImplementedError):
                pass
        if not made:  # pragma: no cover
            self.skipTest("neither a junction nor a symlink could be created")
        self.addCleanup(lambda: os.rmdir(link) if os.path.lexists(link) else None)  # link only, not target
        self.assertRefused(b, "rejected", "unsupported_link")
        self.assertTrue(self.canary.is_file())

    def test_valid_backup_still_restores(self):
        b = self.rewrite(self.copy_backup())  # re-written but structurally valid
        res = recovery.restore_inspect(b, self.run_dir / "rs-ok")
        self.assertEqual((res["outcome"], res["semantic_match"], res["promoted"]),
                         ("inspection_ready", True, False))


if __name__ == "__main__":
    unittest.main()
