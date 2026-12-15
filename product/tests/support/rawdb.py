"""Raw-SQL builder for schema-level tests.

It deliberately bypasses the service layer: DC-02/DC-04 and the other
structural rules must hold against direct SQL writers, not only against
well-behaved Python callers. Synthetic values only.
"""

from __future__ import annotations

import itertools
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterable

from prims.core import canonical, pins as pinlib
from prims.store import schema

T0 = "2026-12-11T00:00:00Z"
PROFILE = "prims.canonical/python-sorted-json/1"
KIND_ALIASES = {"measurement_event": "event", "configuration_change": "event"}


@dataclass
class Txn:
    seq: int
    op: str | None


class RawDB:
    """A schema-v1 database with a genesis transaction applied by raw SQL."""

    def __init__(self, path: str = ":memory:", dev_profile: int = 1, genesis: bool = True) -> None:
        self.conn = sqlite3.connect(path, isolation_level=None)
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA recursive_triggers=ON")
        self.conn.execute("BEGIN")
        schema.apply_schema(self.conn)
        self.conn.execute("COMMIT")
        self._n = itertools.count(1)
        self.store = self.nid("store")
        self.inst = self.nid("inst")
        self.lin = self.nid("lin")
        self.actor = self.nid("actor")
        self.d1 = self.nid("dom")
        self.domains = [self.d1]
        if genesis:
            self.genesis(dev_profile)

    # -- helpers -----------------------------------------------------------
    def nid(self, prefix: str) -> str:
        return f"{prefix}_{next(self._n):012x}"

    def x(self, sql: str, *args):
        return self.conn.execute(sql, args)

    def one(self, sql: str, *args):
        row = self.conn.execute(sql, args).fetchone()
        return None if row is None else row[0]

    def count(self, table: str) -> int:
        return self.one(f"SELECT count(*) FROM {table}")

    def max_seq(self) -> int:
        return self.one("SELECT max(seq) FROM commit_log")

    @contextmanager
    def txn(self, txn_kind: str, op_kind: str | None = None, *, domain: str | None = None, issuer: str | None = "cli",
            actor: str | None = None, op_id: str | None = None, payload_digest: str | None = None,
            receipt: bool = True, lineage: str | None = None, seal: bool = True):
        """BEGIN IMMEDIATE; commit_log row; optional operation; body; receipt; seal; COMMIT."""
        c = self.conn
        c.execute("BEGIN IMMEDIATE")
        try:
            op = self.nid("op") if op_kind else None
            c.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                      "committed_utc) VALUES (?,?,?,?,?,?)",
                      (lineage or self.lin, txn_kind, op, actor or self.actor, 1, T0))
            seq = self.max_seq()
            if op_kind:
                self.insert_operation(op, op_kind, seq, domain=domain or self.d1,
                                      issuer=None if op_kind == "capture" else issuer, actor=actor or self.actor,
                                      op_id=op_id or op, payload_digest=payload_digest)
            yield Txn(seq, op)
            if op_kind and receipt:
                self.insert_receipt(op, seq)
            if seal:
                self.seal(seq)
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise

    def insert_operation(self, op, op_kind, seq, *, domain, issuer, actor, op_id, payload_digest=None,
                         inst=None, lin=None):
        self.x("INSERT INTO operation(operation_pk, store_instance_id, lineage_id, domain_id, issuer, actor_id, "
               "operation_kind, operation_id, payload_digest, operation_state, state_seq, created_seq) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               op, inst or self.inst, lin or self.lin, domain, issuer, actor, op_kind, op_id,
               payload_digest or canonical.digest("prims.store.operation_payload/1", {"op": op_id}),
               "started", seq, seq)

    def seal(self, seq: int) -> None:
        self.x("INSERT INTO commit_seal VALUES (?)", seq)

    def insert_receipt(self, op, seq, kind="local"):
        body = {"operation_pk": op}
        self.x("INSERT INTO receipt(receipt_id, operation_pk, receipt_kind, receipt_schema, receipt_canonical, "
               "receipt_digest, commit_seq, created_seq) VALUES (?,?,?,?,?,?,?,?)",
               self.nid("rcpt"), op, kind, "prims.store.local_receipt/1", canonical.canonical_text(body),
               canonical.digest("prims.store.local_receipt/1", body), seq, seq)

    # -- genesis -------------------------------------------------------------
    def genesis(self, dev_profile: int = 1) -> None:
        c = self.conn
        c.execute("BEGIN IMMEDIATE")
        try:
            op = self.nid("op")
            c.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                      "committed_utc) VALUES (?,?,?,?,?,?)", (self.lin, "genesis", op, self.actor, 1, T0))
            seq = self.max_seq()
            self.x("INSERT INTO operation_issuer VALUES ('cli', 'developer command line', ?)", seq)
            self.x("INSERT INTO actor VALUES (?, 'person', 'Synthetic Owner', ?)", self.actor, seq)
            self.x("INSERT INTO lineage(lineage_id, store_id, store_instance_id, writer_generation, origin_kind, "
                   "origin_operation_pk, parent_lineage_id, parent_cutoff_seq, parent_snapshot_digest, "
                   "ancestry_unknown_reason, created_utc, created_seq) VALUES (?,?,?,1,'genesis',?,NULL,NULL,NULL,"
                   "NULL,?,?)", self.lin, self.store, self.inst, op, T0, seq)
            self.x("INSERT INTO store_meta VALUES (1,?,?,'primary',?,1,?,?,?,?,?)",
                   self.store, self.inst, self.lin, PROFILE, PROFILE, dev_profile, T0, seq)
            self.x("INSERT INTO writer_designation VALUES (?, 'active', ?, ?)", self.lin, seq, seq)
            self._insert_domain(self.d1, "Synthetic Domain 1", 1, seq)
            self.insert_operation(op, "genesis", seq, domain=self.d1, issuer="cli", actor=self.actor, op_id=op)
            for cap in ("capture", "read", "search", "propose", "review", "admit", "correct", "setup_repair"):
                self.grant(self.d1, cap, seq, op)
            self.x("INSERT INTO schema_migration VALUES (1, NULL, ?, 'test', ?, 'genesis', ?)",
                   schema.schema_digest(), seq, seq)
            self.insert_receipt(op, seq)
            self.seal(seq)
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise

    def _insert_domain(self, dom, label, ordinal, seq):
        self.x("INSERT INTO domain VALUES (?,?,?,'active',1,?,?)", dom, label, ordinal, seq, seq)
        self.x("INSERT INTO domain_policy VALUES (?,1,'owner_local',NULL,'durable_local',?,NULL,?)", dom, T0, seq)

    def grant(self, dom, cap, seq, op, actor=None, route=None):
        self.x("INSERT INTO grant_ VALUES (?,?,1,?,?,?,?,'active',NULL,?,?,?)", self.nid("grant"), dom,
               actor or self.actor, cap, route[0] if route else None, route[1] if route else None, op, seq, seq)

    def add_domain(self) -> str:
        dom = self.nid("dom")
        with self.txn("domain_create", "domain_create") as t:
            self._insert_domain(dom, f"Synthetic Domain {len(self.domains) + 1}", len(self.domains) + 1, t.seq)
            for cap in ("capture", "read", "search", "propose", "review", "admit", "correct", "setup_repair"):
                self.grant(dom, cap, t.seq, t.op)
        self.domains.append(dom)
        return dom

    # -- catalog ---------------------------------------------------------------
    def load_catalog(self, catalog: dict) -> str:
        version = catalog["version"]
        with self.txn("catalog_load", "catalog_load") as t:
            for key, spec in sorted(catalog["object_types"].items()):
                self.x("INSERT INTO type_def VALUES (?,?,NULL,?,?,'{}',?)", key, spec["type_version"],
                       KIND_ALIASES.get(spec["kind"], spec["kind"]),
                       canonical.canonical_text(spec["attributes"]), t.seq)
            for rel, spec in sorted(catalog["relation_types"].items()):
                self.x("INSERT INTO relation_type_def VALUES (?,1,?,?,?,?,NULL,0,?)", rel,
                       canonical.canonical_text(spec["subject"]), canonical.canonical_text(spec["object"]),
                       '["logical","pinned"]', canonical.canonical_text(spec["qualifiers"]), t.seq)
            self.x("INSERT INTO catalog_version VALUES (?,?,?,'active',?,?,?)", version,
                   canonical.canonical_text(catalog), canonical.digest("prims.catalog/1", catalog), t.op, t.seq, t.seq)
            for key, spec in sorted(catalog["object_types"].items()):
                self.x("INSERT INTO catalog_object_type VALUES (?,?,?,?)", version, key, spec["type_version"], t.seq)
            for rel in sorted(catalog["relation_types"]):
                self.x("INSERT INTO catalog_relation_type VALUES (?,?,1,?)", version, rel, t.seq)
        self.catalog_version = version
        self.catalog_digest = canonical.digest("prims.catalog/1", catalog)
        return version

    # -- records -----------------------------------------------------------------
    def create_record(self, dom: str, type_key: str = "specimen", label: str = "synthetic specimen",
                      attributes: dict | None = None) -> str:
        rec = self.nid("rec")
        kind = self.one("SELECT kind FROM type_def WHERE type_key = ?", type_key)
        with self.txn("manual_create", "manual_create", domain=dom) as t:
            self.x("INSERT INTO record VALUES (?,?,?,?,1,?)", rec, dom, kind, type_key, t.seq)
            self._insert_revision(rec, 1, dom, type_key, attributes or {}, t, None)
        return rec

    def revise_record(self, rec: str, attributes: dict | None = None) -> int:
        dom, type_key, cur = self.conn.execute(
            "SELECT domain_id, type_key, current_revision FROM record WHERE record_id = ?", (rec,)).fetchone()
        with self.txn("manual_revise", "manual_revise", domain=dom) as t:
            self._insert_revision(rec, cur + 1, dom, type_key, attributes or {"note": f"rev {cur + 1}"}, t, cur)
        return cur + 1

    def _insert_revision(self, rec, rev, dom, type_key, attributes, t, base):
        self.x("INSERT INTO record_revision VALUES (?,?,?,?,?,1,?,?,?,'[]',?, 'admitted',?,?,?,NULL,'manual',?,?,?)",
               rec, rev, dom, self.nid("rrev"), type_key, self.catalog_version, f"label {rec} r{rev}",
               canonical.canonical_text(attributes), "initial" if rev == 1 else "correction", base,
               None if rev == 1 else "synthetic correction", self.actor, t.op, T0, t.seq)

    # -- sources -----------------------------------------------------------------
    def capture(self, dom: str, text: str = "昨天在光谱仪A上测量了氧化镓薄膜，3次", *, channel="quick_note",
                mode="interactive", captured_us: int | None = 1_000_000, clock="device_clock",
                op_id: str | None = None) -> str:
        src = self.nid("src")
        with self.txn("capture", "capture", domain=dom, op_id=op_id) as t:
            self.insert_source(src, 1, dom, text, t, channel=channel, mode=mode, captured_us=captured_us,
                               clock=clock)
        return src

    def insert_source(self, src, rev, dom, text, t, *, channel="quick_note", mode="interactive",
                      captured_us=1_000_000, clock="device_clock", base=None, reason=None):
        captured_at = None if clock == "unknown_offset" else "2026-12-11T09:30:00+09:00"
        self.x("INSERT INTO source_capture VALUES (?,?,?,?,?,?,?,?,'UTF-8','none',?,?,?,?,?,?,NULL,NULL,?,NULL,?,?,?,?)",
               src, rev, dom, channel, mode, text, canonical.text_sha256(text), "zh", captured_at,
               None if clock == "unknown_offset" else captured_us,
               "yesterday" if clock == "unknown_offset" else None, clock, T0, t.seq, self.actor, base, reason,
               t.op, t.seq)

    # -- AI request path (WP02-owned procedures, raw here) -------------------------
    def route(self) -> tuple[str, int]:
        if getattr(self, "_route", None):
            return self._route
        rid = self.nid("route")
        with self.txn("route_register", "route_register") as t:
            self.x("INSERT INTO route VALUES (?,1,'dev_fixture',NULL,'synthetic extraction','tmpl/1','[\"source_text\"]',"
                   "NULL,NULL,NULL,?)", rid, t.seq)
            self.x("INSERT INTO route_status VALUES (?,1,'proposed',NULL,?,?)", rid, t.seq, t.seq)
        self._route = (rid, 1)
        return self._route

    def request(self, dom: str, src: str, candidates: Iterable[tuple[str, int]], *, seal: bool = True) -> str:
        route = self.route()
        req = self.nid("req")
        cands = sorted(candidates)
        ctx = {"request_id": req, "domain_id": dom, "catalog_version": self.catalog_version,
               "source": {"source_id": src, "revision": 1},
               "candidates": [{"object_id": o, "revision": r} for o, r in cands]}
        ctx_digest = canonical.digest("prims.request.context/1", ctx)
        with self.txn("request") as t:
            text_sha = self.one("SELECT text_sha256 FROM source_capture WHERE source_id = ? AND revision = 1", src)
            self.x("INSERT INTO proposal_request VALUES (?,?,?,1,?,?,?,?,?,?,?,?,?,?,NULL,'1','tmpl/1',"
                   "'[\"source_text\"]',?)", req, dom, src, route[0], route[1], self.catalog_version, self.actor,
                   text_sha, self.catalog_digest, ctx_digest,
                   canonical.digest("prims.request.authority/1", {"r": req}), self.inst, self.lin, t.seq)
            for o, r in cands:
                self.x("INSERT INTO request_candidate VALUES (?,?,?,?,'exact_alias',?)", req, o, r, dom, t.seq)
            if seal:
                self.x("INSERT INTO request_context VALUES (?,?,?,?)", req, canonical.canonical_text(ctx), ctx_digest,
                       t.seq)
        return req

    def proposal(self, req: str) -> str:
        prop = self.nid("prop")
        dom, inst, lin, authority_digest = self.conn.execute(
            "SELECT domain_id, store_instance_id, lineage_id, authority_binding_digest "
            "FROM proposal_request WHERE request_id = ?", (req,)).fetchone()
        payload = {"request_id": req, "groups": []}
        att = self.nid("att")
        with self.txn("request") as t:
            self.x("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                   att, req, inst, lin, t.seq, t.seq)
        with self.txn("dispatch") as t:
            self.x("UPDATE request_attempt SET attempt_state = 'dispatched', dispatch_authority_digest = ?, "
                   "state_seq = ? WHERE attempt_id = ?", authority_digest, t.seq, att)
        raw = b"{}"
        with self.txn("ingest") as t:
            self.x("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                   "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?",
                   canonical.text_sha256(raw.decode()), raw, t.seq, att)
        with self.txn("ingest") as t:
            self.x("INSERT INTO proposal VALUES (?,?,?,1,?)", prop, dom, req, t.seq)
            self.x("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)", prop,
                   canonical.canonical_text(payload), canonical.digest("prims.proposal.payload/1", payload), t.seq)
            self.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, lineage_id, "
                   "outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,'committed',NULL,NULL,?)",
                   req, att, dom, inst, lin, t.seq)
        return prop

    def group(self, prop: str, group_key: str, pin_list: Iterable[tuple[str, int]], *, codes: list | None = None,
              status: str = "valid", base: str | None = None, request_id: str | None = None,
              pin_request_id: str | None = None, revision: int = 1, in_txn: Txn | None = None) -> str:
        grp = self.nid("grp")
        dom, req = self.conn.execute("SELECT domain_id, request_id FROM proposal WHERE proposal_id = ?",
                                     (prop,)).fetchone()
        pins_sorted = sorted(pin_list)

        def body(t):
            self.x("INSERT INTO proposal_group VALUES (?,?,?,?,?,?)", grp, dom, prop, request_id or req, group_key,
                   t.seq)
            for o, r in pins_sorted:
                self.x("INSERT INTO group_pin VALUES (?,?,?,?,?,?)", grp, revision, o, r, pin_request_id or req,
                       t.seq)
            b = base if base is not None else pinlib.base_canonical(pins_sorted)
            self.x("INSERT INTO group_state VALUES (?,?,?,?,?,?,?,?,?)", grp, revision, prop, request_id or req,
                   canonical.digest("prims.review.group/1", {"g": grp}), b, status,
                   canonical.canonical_text(codes or []), t.seq)
            self.x("INSERT INTO review_generation VALUES (?,1,'initial',NULL,?)", grp, t.seq)

        if in_txn is not None:
            body(in_txn)
        else:
            with self.txn("ingest") as t:
                body(t)
        return grp

    def approve(self, grp: str, pin_list: Iterable[tuple[str, int]] | None = None,
                acks: Iterable[tuple[str, str]] = (), *, approval_id: str | None = None,
                pin_group: str | None = None, request_id: str | None = None) -> str:
        appr = approval_id or self.nid("appr")
        g = self.conn.execute("SELECT g.domain_id, g.proposal_id, g.request_id, g.group_key, s.proposal_revision, "
                              "s.group_digest, s.base_canonical FROM proposal_group g JOIN group_state s USING "
                              "(group_id) WHERE g.group_id = ?", (grp,)).fetchone()
        dom, prop, req, gkey, prev, gdig, base = g
        if pin_list is None:
            pin_list = [tuple(r) for r in self.conn.execute(
                "SELECT object_id, object_revision FROM group_pin WHERE group_id = ? AND proposal_revision = ?",
                (grp, prev))]
        r = self.conn.execute("SELECT context_digest, authority_binding_digest, source_id, source_revision, "
                              "text_sha256, catalog_version, catalog_digest FROM proposal_request WHERE request_id = ?",
                              (request_id or req,)).fetchone()
        with self.txn("review_approve", "review_approve", domain=dom) as t:
            for o, rv in pin_list:
                self.x("INSERT INTO approval_pin VALUES (?,?,?,?,?,?,?)", appr, o, rv, dom, pin_group or grp, prev,
                       t.seq)
            for code, path in acks:
                self.x("INSERT INTO approval_ack VALUES (?,?,?,?,'acknowledged',?)", appr, code, path, dom, t.seq)
            self.x("INSERT INTO approval VALUES (?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',NULL,?,?,?)",
                   appr, dom, prop, prev, grp, gkey, request_id or req, gdig, *r, base, self.actor, self.inst,
                   self.lin, PROFILE, canonical.digest("prims.approval/1", {"a": appr}),
                   canonical.digest("prims.store.approval_ack/1", [list(a) for a in sorted(acks)]), T0, t.op, t.seq, t.seq)
        return appr

    def admit(self, appr: str, *, issuer: str | None = "cli") -> str:
        a = self.conn.execute("SELECT domain_id, group_id, proposal_revision, review_generation, approved_by "
                              "FROM approval WHERE approval_id = ?", (appr,)).fetchone()
        dom, grp, prev, gen, by = a
        with self.txn("admission", "admission", domain=dom, issuer=issuer) as t:
            self.x("INSERT INTO group_admission VALUES (?,?,?,?,?,?,?,?,?)", grp, dom, appr, t.op, prev, gen, by,
                   t.seq, t.seq)
            self.x("UPDATE approval SET approval_status = 'consumed', consumed_by_operation_pk = ?, status_seq = ? "
                   "WHERE approval_id = ?", t.op, t.seq, appr)
        return t.op
