"""B01 discovery on real synthetic DEV stores, including DS-09 correction observations."""

import unittest
from dataclasses import asdict

from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service.request import DevFixtureTimeout
from prims.service.workspace_query import WorkspaceReadPort
from tests.integration import support as joint
from tests.support.storekit import session
from tests.wp02.wp02_support.l1kit import SOURCE_TEXT, blocked_group, l1_env, measure_group, proposal


def _sources(e, *args):
    return WorkspaceReadPort(e.f.store).list_workspace_sources(e.owner, e.domain, *args)


def _requests(e, cap, *args):
    return WorkspaceReadPort(e.f.store).list_source_requests(
        e.owner, e.domain, cap["source_id"], cap["revision"], *args)


def _restart(e):
    e.cleanup()
    e.f = e.kit.reopen()
    e.store = e.f.store


def _selection(batch, group):
    return dict(request_id=batch["request_id"], proposal_id=batch["proposal_id"],
                proposal_revision=batch["proposal_revision"], group_id=group["group_id"],
                review_generation=group["review_generation"], group_digest=group["group_digest"])


def _proof(e):
    # Independent state and write observations, including no-op UPDATEs.
    db = session(e.store).conn
    return (db.total_changes, db.execute("PRAGMA schema_version").fetchone(),
            e.rows("SELECT * FROM sqlite_schema ORDER BY name"),
            e.rows("SELECT * FROM receipt ORDER BY operation_pk"),
            e.rows("SELECT * FROM commit_log ORDER BY seq"), e.f.verify(actor=e.owner))


def _actor(e, caps):
    actor = e.f.create_actor(dict(operation_id=new_id("op"), actor=e.owner, domain_id=e.domain,
                                  actor_kind="person", display_label="Synthetic workspace user"))["receipt"]["actor_id"]
    for cap in caps:
        e.f.issue_grant(dict(operation_id=new_id("op"), actor=e.owner, domain_id=e.domain,
                             grantee=actor, capability=cap))
    return actor


def _revoke(e, actor, cap):
    e.f.revoke_grant(dict(operation_id=new_id("op"), actor=e.owner, domain_id=e.domain,
                          grantee=actor, capability=cap))


class WorkspaceTests(unittest.TestCase):
    def denied(self, fn, *args, **kw):
        with self.assertRaises(PrimsError) as error:
            fn(*args, **kw)
        self.assertEqual(error.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
        return str(error.exception)

    def test_saved_identity_manual_and_current_history(self):
        with l1_env("workspace-sources") as e:
            self.assertEqual(_sources(e).items, ())
            a, b = e.capture("a"), e.capture("b")
            manual = e.create_record("Synthetic specimen")
            text = e.f.get_source(actor=e.owner, domain_id=e.domain,
                                  source_id=manual["source_id"], revision=1)["text"]
            duplicate_json = e.capture("json", text)
            before = _proof(e)
            rows = _sources(e).items
            self.assertEqual([s.source_id for s in rows],
                             [x["source_id"] for x in (a, b, manual, duplicate_json)])
            self.assertEqual(rows[0].preview, rows[1].preview)
            self.assertNotEqual(rows[0].source_id, rows[1].source_id)
            self.assertTrue(all(s.capture_state == "saved" and not s.has_request and not s.has_proposal
                                for s in rows))
            self.assertEqual((rows[2].submission_mode, rows[2].preview), ("manual_structured", None))
            self.assertEqual(rows[3].preview, text[:200])
            self.assertEqual(rows[3].channel, "quick_note")
            self.assertEqual(_proof(e), before)
            e.correct(a["source_id"], 1, "x" * 201)
            first = _sources(e).items[0]
            self.assertEqual((first.source_id, first.revision, first.base_revision, first.capture_state),
                             (a["source_id"], 2, 1, "corrected"))
            self.assertEqual(first.original_recorded_seq, rows[0].recorded_seq)
            self.assertEqual(first.captured_at, rows[0].captured_at)
            self.assertGreater(first.recorded_seq, rows[-1].recorded_seq)
            self.assertEqual(first.correction_reason, "synthetic correction")
            self.assertEqual(first.preview, "x" * 200)
            self.assertTrue(first.preview_truncated)
            self.assertTrue(_requests(e, a).complete)
            self.assertEqual(_requests(e, a).items, ())

    def test_two_keysets_new_pages_reauthorize_and_refresh(self):
        with l1_env("workspace-pages") as e:
            cap = e.ready()
            acks = [e.prepared(cap) for _ in range(3)]
            for page, maximum in ((lambda *args: _sources(e, *args), 200),
                                  (lambda *args: _requests(e, cap, *args), 50)):
                first = page(0, 2)
                self.assertTrue(first.has_more)
                self.assertFalse(first.complete)
                tail = page(first.next_after_seq, 2)
                self.assertEqual(len(tail.items), 1)
                self.assertTrue(tail.complete)
                self.assertFalse(tail.has_more)
                self.assertIsNone(tail.next_after_seq)
                self.assertEqual(page(first.next_after_seq.seq, 2), tail)
                self.assertEqual(first.items + tail.items, page(0, maximum).items)
                for invalid in ((0, True), (0, 0), (0, maximum + 1), (-1, 1), (1 << 63, 1)):
                    with self.assertRaises(PrimsError):
                        page(*invalid)
            rows = _requests(e, cap).items
            self.assertEqual([r.request_id for r in rows], [a["request_id"] for a in acks])
            self.assertTrue(all(r.attempt_state == "prepared" and r.outcome is None for r in rows))
            self.assertTrue(_sources(e).items[0].has_request)
            self.assertFalse(_sources(e).items[0].has_proposal)
            e.f.cancel_enrichment(actor=e.owner, domain_id=e.domain, attempt_id=acks[0]["attempt_id"])
            self.assertEqual(_requests(e, cap).items[0].attempt_state, "cancelled")

    def test_transport_and_settlement_are_independent_and_redacted(self):
        with l1_env("workspace-transport") as e:
            cap = e.ready()
            ack = e.dispatched(cap)
            self.assertEqual(_requests(e, cap).items[0].attempt_state, "dispatched")
            e.f.store_raw_response(e.raw_msg(ack, b"PRIVATE_SYNTHETIC_RESPONSE"))
            received = _requests(e, cap).items[0]
            self.assertEqual((received.attempt_state, received.outcome), ("response_received", None))
            e.validate(ack)
            for error in (DevFixtureTimeout, RuntimeError):
                def fail(delivery, error=error):
                    raise error()
                e.register_fixture(fail)
                e.dispatched(cap)
            e.register_fixture(lambda d: proposal(d["context"], [blocked_group()]))
            held = e.received(cap)
            e.validate(held)
            _restart(e)
            before = _proof(e)
            rows = _requests(e, cap).items
            self.assertEqual([(r.attempt_state, r.outcome) for r in rows],
                             [("response_received", "rejected"), ("timeout", None),
                              ("unknown", None), ("response_received", "held")])
            self.assertEqual(rows[-1].stored_validation, "all_blocked")
            self.assertEqual(rows[-1].error_code, "NO_REVIEWABLE_GROUP")
            for row in rows:
                self.assertIsNone(row.proposal_id)
                self.assertFalse(row.groups)
                for token in ("PRIVATE_SYNTHETIC_RESPONSE", "raw", "context", "disclosure", "recipient",
                              "authority_binding_digest", "held_id", "approval_id"):
                    self.assertNotIn(token, repr(asdict(row)))
            self.assertEqual(_proof(e), before)

    def test_mixed_groups_after_restart_and_exact_approval(self):
        with l1_env("workspace-mixed") as e:
            cap, ack, result, _ = joint.commit_response(
                e, lambda ctx: [measure_group(ctx, f"g{i}") for i in range(1, 6)] + [blocked_group("g6")])
            pid = result["proposal_id"]
            batch = joint.open_batch(e, ack["request_id"])
            g1, g2, g3, g4 = [joint.group_of(batch, f"g{i}") for i in range(1, 5)]
            approved = joint.decide(e, pid, 1, g1)["approval"]["approval_id"]
            joint.admit(e, pid, 1, g1, approved)
            active = joint.decide(e, pid, 1, g2)["approval"]["approval_id"]
            joint.decide(e, pid, 1, g3, decision="defer", acknowledged=[])
            e.f.reject_group(dict(operation_id="reject", actor=e.owner, domain_id=e.domain,
                                  group_id=g4["group_id"], proposal_revision=1, reason="synthetic"))
            _restart(e)
            before = _proof(e)
            self.assertTrue(_sources(e).items[0].has_proposal)
            row, = _requests(e, cap).items
            self.assertNotIn(active, repr(row))
            self.assertEqual([g.group_state for g in row.groups],
                             ["admitted", "approved", "deferred", "rejected", "pending_review", "blocked"])
            self.assertEqual(row.stored_validation, "partially_blocked")
            self.assertEqual(row.groups[-1].stored_validation, "blocked")
            resumed = joint.open_batch(e, row.request_id)
            self.assertEqual({g.group_key: g.group_state for g in row.groups},
                             {g["group_key"]: g["group_state"] for g in resumed["groups"]})
            recover = WorkspaceReadPort(e.f.store).recover_active_approval
            selection = _selection(resumed, joint.group_of(resumed, "g2"))
            self.assertEqual(recover(e.owner, e.domain, **selection).approval_id, active)
            for key, value in dict(request_id=new_id("req"), proposal_id=new_id("prop"), proposal_revision=2,
                                   group_id=g1["group_id"], review_generation=2,
                                   group_digest="sha256:" + "0"*64).items():
                self.denied(recover, e.owner, e.domain, **{**selection, key: value})
            self.denied(recover, e.owner, e.domain, **_selection(batch, g1))
            self.assertEqual(_proof(e), before)
            joint.admit(e, pid, 1, g2, active)
            self.denied(recover, e.owner, e.domain, **selection)

    def test_domain_and_current_grants_each_page(self):
        with l1_env("workspace-auth") as e:
            cap = e.ready()
            e.prepared(cap)
            e.prepared(cap)
            port = WorkspaceReadPort(e.f.store)
            other = e.f.create_domain(dict(operation_id="other", actor=e.owner, domain_id=e.domain,
                                           label="Synthetic other"))["receipt"]["created_domain_id"]
            hidden = e.f.capture_source(e.kit.capture_request("other-note", "Synthetic hidden", domain_id=other))
            self.assertNotIn("Synthetic hidden", repr(_sources(e)))
            self.denied(port.list_source_requests, e.owner, e.domain, hidden["receipt"]["source_id"], 1)
            for cap_name in ("read", "propose", "review"):
                user = _actor(e, ["read", "propose", "review"])
                sources = port.list_workspace_sources(user, e.domain, limit=1)
                args = (user, e.domain, cap["source_id"], 1)
                requests = port.list_source_requests(*args, limit=1)
                denial = self.denied(port.list_workspace_sources, user, other)
                self.assertEqual(denial, self.denied(port.list_workspace_sources, user, new_id("dom")))
                self.assertEqual(denial, self.denied(port.list_source_requests, user, other, cap["source_id"], 1))
                self.assertEqual(denial, self.denied(port.list_source_requests, user, e.domain, new_id("src"), 1))
                self.assertEqual(denial, self.denied(port.list_source_requests, user, e.domain, cap["source_id"], 2))
                _revoke(e, user, cap_name)
                before = _proof(e)
                self.denied(port.list_workspace_sources, user, e.domain, sources.next_after_seq)
                self.denied(port.list_source_requests, *args, requests.next_after_seq)
                self.assertEqual(_proof(e), before)

    def test_approval_reference_requires_admit_and_current_reviewer(self):
        with l1_env("workspace-reviewer") as e:
            cap, ack, result, _ = joint.commit_response(e, lambda ctx: [measure_group(ctx)])
            reviewer = _actor(e, ["read", "review", "propose"])
            batch = joint.open_batch(e, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approved = joint.decide(e, result["proposal_id"], 1, group, actor=reviewer)
            recover = WorkspaceReadPort(e.f.store).recover_active_approval
            selection = _selection(batch, group)
            self.denied(recover, reviewer, e.domain, **selection)
            self.assertEqual(recover(e.owner, e.domain, **selection).approval_id, approved["approval"]["approval_id"])
            _revoke(e, reviewer, "review")
            self.denied(recover, e.owner, e.domain, **selection)
            self.assertEqual(_requests(e, cap).items[0].groups[0].group_state, "approved")

    def test_edit_and_reopen_use_current_revision_and_generation(self):
        with l1_env("workspace-edit") as e:
            cap, ack, result, _ = joint.commit_response(e, lambda ctx: [measure_group(ctx)])
            pid = result["proposal_id"]
            batch = joint.open_batch(e, ack["request_id"])
            group = joint.group_of(batch, "g1")
            joint.decide(e, pid, 1, group)
            joint.edit(e, pid, 1, group, dict(group["group"], summary="Changed synthetic summary"))
            row, = _requests(e, cap).items
            self.assertEqual(row.proposal_revision, 2)
            self.assertEqual(row.groups[0].group_state, "pending_review")
            self.denied(WorkspaceReadPort(e.f.store).recover_active_approval,
                        e.owner, e.domain, **_selection(batch, group))
            e.f.reject_group(dict(operation_id="reject", actor=e.owner, domain_id=e.domain,
                                  group_id=group["group_id"], proposal_revision=2, reason="synthetic"))
            e.f.reopen_group(dict(operation_id="reopen", actor=e.owner, domain_id=e.domain,
                                  group_id=group["group_id"], reason="synthetic"))
            current = _requests(e, cap).items[0].groups[0]
            self.assertEqual((current.review_generation, current.group_state), (2, "pending_review"))

    def _correct(self, e, cap):
        sid = cap["source_id"]
        original = e.rows("SELECT * FROM source_capture WHERE source_id=? AND revision=1", sid)
        receipts = set(e.rows("SELECT * FROM receipt"))
        self.assertTrue(receipts)
        corrected = e.correct(sid, 1, "Synthetic correction replaces the original measurement.")["receipt"]
        self.assertEqual((corrected["source_id"], corrected["revision"]), (sid, 2))
        self.assertEqual(original, e.rows("SELECT * FROM source_capture WHERE source_id=? AND revision=1", sid))
        self.assertTrue(receipts < set(e.rows("SELECT * FROM receipt")))
        self.assertEqual(e.f.get_source(actor=e.owner, domain_id=e.domain, source_id=sid, revision=1)["text"],
                         SOURCE_TEXT)
        source = _sources(e).items[0]
        self.assertEqual((source.revision, source.latest_prior_source_revision_with_request), (2, 1))
        self.assertFalse(source.has_request or source.has_proposal)
        self.assertEqual(_requests(e, corrected).items, ())
        self.assertTrue(_requests(e, cap).items[0].source_changed)
        return corrected

    def test_correction_before_dispatch(self):
        with l1_env("workspace-before-send") as e:
            cap = e.ready()
            ack = e.prepared(cap)
            corrected = self._correct(e, cap)
            with self.assertRaises(PrimsError) as cm:
                e.f.request_proposal(e.ref(ack))
            self.assertEqual(cm.exception.code, "REQ_CONTEXT_STALE")
            self.assertFalse(e.fixture_calls)
            row, = _requests(e, cap).items
            self.assertEqual((row.attempt_state, row.outcome, row.error_code),
                             ("not_sent", "not_sent", "REQ_CONTEXT_STALE"))
            self.assertIsNone(row.proposal_id)
            new = e.prepared(corrected)
            self.assertEqual(_requests(e, corrected).items[0].request_id, new["request_id"])
            self.assertFalse(_requests(e, corrected).items[0].source_changed)
            self.assertEqual(_requests(e, cap).items, (row,))

    def test_correction_before_settlement(self):
        with l1_env("workspace-before-settle") as e:
            cap = e.ready()
            ack = e.received(cap)
            self._correct(e, cap)
            self.assertEqual(e.validate(ack)["outcome"], "held_persisted")
            row, = _requests(e, cap).items
            self.assertEqual((row.attempt_state, row.outcome, row.error_code),
                             ("response_received", "held", "REQ_CONTEXT_STALE"))
            self.assertEqual(e.count("held_response"), 1)
            self.assertIsNone(row.proposal_id)

    # Characterization of the pinned write services. These observations are
    # a separate DS-09 finding, not approval of the stale write behavior.
    def _late_correction(self, when):
        with l1_env("workspace-" + when) as e:
            cap, ack, result, _ = joint.commit_response(e, lambda ctx: [measure_group(ctx)])
            pid = result["proposal_id"]
            if when == "before-approval":
                self._correct(e, cap)
                self.assertEqual(_requests(e, cap).items[0].groups[0].group_state, "pending_review")
            batch = joint.open_batch(e, ack["request_id"])
            group = joint.group_of(batch, "g1")
            self.assertEqual(batch["source"]["revision"], 1)
            aid = joint.decide(e, pid, 1, group)["approval"]["approval_id"]
            if when == "before-admission":
                self._correct(e, cap)
            if when != "after-admission":
                self.assertEqual(_requests(e, cap).items[0].groups[0].group_state, "approved")
                self.denied(WorkspaceReadPort(e.f.store).recover_active_approval, e.owner, e.domain,
                            **_selection(batch, group))
            receipt = joint.admit(e, pid, 1, group, aid)["receipt"]
            self.assertEqual(len(receipt["records"]), 1)
            self.assertEqual(len(receipt["relations"]), 2)
            if when == "after-admission":
                self._correct(e, cap)
            _restart(e)
            before = _proof(e)
            row, = _requests(e, cap).items
            self.assertTrue(row.source_changed)
            self.assertEqual((row.proposal_id, row.source_revision, row.current_source_revision), (pid, 1, 2))
            self.assertEqual(row.groups[0].group_state, "admitted")
            self.assertEqual(_sources(e).items[0].latest_prior_source_revision_with_proposal, 1)
            self.assertEqual(joint.open_batch(e, row.request_id)["source"], batch["source"])
            self.assertEqual(e.rows("SELECT DISTINCT source_revision FROM operation_anchor WHERE source_id=?",
                                    cap["source_id"]), [(1,)])
            self.assertEqual(_proof(e), before)
            replay = joint.admit(e, pid, 1, group, aid)
            self.assertTrue(replay["replayed"])
            self.assertEqual(replay["receipt"], receipt)

    def test_correction_after_proposal_before_approval(self):
        self._late_correction("before-approval")

    def test_correction_after_approval_before_admission(self):
        self._late_correction("before-admission")

    def test_correction_after_admission(self):
        self._late_correction("after-admission")

    def test_multi_proposal_page_batches_unindexed_decisions(self):
        with l1_env("workspace-batch") as e:
            cap = e.ready()
            expected = {}
            for i in range(3):
                ack = e.received(cap)
                result = e.validate(ack)
                group = joint.open_batch(e, ack["request_id"])["groups"][0]
                if i != 1:
                    joint.decide(e, result["proposal_id"], 1, group, decision="defer", op_id=f"defer-{i}")
                expected[ack["request_id"]] = joint.open_batch(e, ack["request_id"])["groups"][0]["group_state"]
            sql = []
            db = session(e.store).conn
            db.set_trace_callback(sql.append)
            try:
                page = _requests(e, cap)
            finally:
                db.set_trace_callback(None)
            self.assertEqual({r.request_id: r.groups[0].group_state for r in page.items}, expected)
            self.assertEqual(sum("FROM group_decision" in s and "'deferred'" in s for s in sql), 1)
            self.assertEqual(sum("FROM proposal_request" in s for s in sql), 1)
            self.assertFalse(any("raw_bytes" in s or "context_canonical" in s for s in sql))
