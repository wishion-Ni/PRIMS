"""RP02 reproduction probe: one script, run against the reviewed tree (5024bd0) and the repaired tree.

Each probe prints DEFECT (the review R1-I01-R02 finding reproduces) or FIXED. It uses only interfaces
present on both trees. Run it with the product directory of the tree under test as cwd/PYTHONPATH and
PRIMS_LAB_ROOT set. It uses synthetic stores only and prints no ids, paths or text.
"""
import itertools
import sqlite3
import sys
from unittest.mock import patch

from prims.core import canonical
from prims.core import contracts as C
from prims.core.errors import CODES, PrimsError
from prims.core.ids import new_id
from prims.service import facade as F
from prims.service import records
from prims.store import operations
from prims.store.lifecycle import fmt_utc
from tests.support.storekit import session
from tests.support import load_fixture
from tests.support.rawdb import RawDB
from tests.support.storekit import synthetic_store

results = []


def report(group, probe, defect):
    results.append((group, probe, "DEFECT" if defect else "FIXED"))
    print(f"{group:6} {'DEFECT' if defect else 'FIXED ':6} {probe}", flush=True)


def op_id():
    return new_id("op")[3:15]


def sys_txn(store, kind, actor, domain, body, capability):
    return operations.run_system_transaction(store, kind, actor_id=actor, domain_id=domain, capability=capability,
                                             body=body)


def committed_kinds(conn, after):
    return [k for (k,) in conn.execute("SELECT txn_kind FROM commit_log WHERE seq > ? ORDER BY seq", (after,))]


def max_seq(conn):
    return conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]


def held_insert(conn, store, seq, held_id):
    conn.execute("INSERT INTO held_response VALUES (?,NULL,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                 (held_id, store.identity.store_instance_id, "sha256:" + "ab" * 32, b"{}", seq))


def actor_with(kit, *caps):
    f = kit.facade
    a = f.create_actor(dict(actor=kit.actor, domain_id=kit.domain, operation_id=op_id(), actor_kind="person",
                            display_label="Synthetic Probe Actor"))["receipt"]["actor_id"]
    for cap in caps:
        f.issue_grant(dict(actor=kit.actor, domain_id=kit.domain, operation_id=op_id(), grantee=a, capability=cap))
    return a


def revoke(kit, grantee, cap, domain=None):
    kit.facade.revoke_grant(dict(actor=kit.actor, domain_id=domain or kit.domain, operation_id=op_id(),
                                 grantee=grantee, capability=cap))


# R02-01: a weaker capability must not open request/dispatch/ingest
def r0201():
    with synthetic_store("rp02p-01") as kit:
        store = kit.facade.store
        reader = actor_with(kit, "read")
        for kind in ("request", "dispatch", "ingest"):
            for who, label, cap in ((kit.actor, "substituted capability 'read'", "read"),
                                    (reader, "read-only actor", "read")):
                start = max_seq(session(store).conn)
                try:
                    sys_txn(store, kind, who, kit.domain, lambda conn, seq, now: seq, cap)
                except PrimsError:
                    pass
                durable = committed_kinds(session(kit.reopen().store).conn, start)
                store = kit.facade.store
                report("R02-01", f"{kind}: {label} committed a transaction", bool(durable))
            start = max_seq(session(store).conn)
            sys_txn(store, kind, kit.actor, kit.domain, lambda conn, seq, now: seq, "propose")
            ok = committed_kinds(session(kit.reopen().store).conn, start) == [kind]
            store = kit.facade.store
            report("R02-01", f"{kind}: legal propose transaction missing", not ok)


# R02-02: transaction control inside a callback (the review's modes; one fresh store per attack)
def system_attacks(store, kit):
    def seal(conn, seq):
        conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))

    def inner(conn, seq):
        conn.execute("/* cancel */ ROLLBACK")
        sys_txn(store, "ingest", kit.actor, kit.domain,
                lambda c, q, n: held_insert(c, store, q, "held_rp02inner"), "propose")
        raise ValueError("synthetic failure after a child transaction")
    return {
        "comment-prefixed SAVEPOINT": lambda conn, seq: conn.execute("/* t */ SAVEPOINT s"),
        "line-comment ROLLBACK": lambda conn, seq: conn.execute("-- r\nROLLBACK"),
        "seal, then comment-prefixed COMMIT": lambda conn, seq: (seal(conn, seq), conn.execute("/* d */ COMMIT")),
        "seal, then cursor.connection.commit()": lambda conn, seq: (
            seal(conn, seq), conn.execute("SELECT 1").connection.commit()),
        "seal, then cursor.executescript": lambda conn, seq: (
            seal(conn, seq), conn.execute("SELECT 1").executescript("SELECT 1;")),
        "comment ROLLBACK, then nested kernel entry": inner,
    }


def settle(store):
    if session(store).conn.in_transaction:
        try:
            session(store).conn.execute("ROLLBACK")
        except Exception:
            pass


def durable_effects(kit):
    conn = session(kit.reopen().store).conn
    return (conn.execute("SELECT count(*) FROM held_response").fetchone()[0] +
            conn.execute("SELECT count(*) FROM source_capture").fetchone()[0])


def r0202():
    with synthetic_store("rp02p-02-names") as kit:
        names = list(system_attacks(kit.facade.store, kit))
    for name in names:
        with synthetic_store("rp02p-02") as kit:
            store = kit.facade.store
            ran = {}

            def body(conn, seq, now, name=name):
                held_insert(conn, store, seq, "held_rp02probe")
                try:
                    system_attacks(store, kit)[name](conn, seq)
                    ran["executed"] = True
                except ValueError:
                    ran["executed"] = True  # every statement ran; the callback then failed on purpose
                    raise
                except PrimsError as exc:
                    assert exc.code == "STORE_CONSTRAINT"
                    ran["executed"] = False
                return seq
            try:
                sys_txn(store, "ingest", kit.actor, kit.domain, body, "propose")
                raised = False
            except Exception:
                raised = True
            settle(store)
            report("R02-02", f"{name}: executed inside the callback", ran.get("executed", True))
            report("R02-02", f"{name}: failure reported with durable effects", raised and durable_effects(kit) > 0)
    with synthetic_store("rp02p-02-op") as kit:  # operation primitive: cursor rollback, then a child capture
        store = kit.facade.store
        ran = {}

        def body(ctx):
            try:
                rows = ctx.x("SELECT 1")
                assert rows.fetchone() == (1,)
                if hasattr(rows, "connection"):
                    rows.connection.rollback()
                else:
                    # Exercise the underlying rollback refusal as well as the removed cursor route.
                    try:
                        session(store).conn.rollback()
                    except sqlite3.DatabaseError:
                        pass
                kit.facade.capture_source(kit.capture_request(op_id()))
                ran["executed"] = True
            except PrimsError as exc:
                assert exc.code == "STORE_CONSTRAINT"
                ran["executed"] = False
            raise ValueError("synthetic failure after a child operation")
        try:
            operations.run_operation(store, operations.OperationSpec("review_edit", op_id(), kit.domain, kit.actor,
                                                                     {"probe": "op-child"}), body)
            raised = False
        except Exception:
            raised = True
        settle(store)
        report("R02-02", "operation: cursor rollback then child capture executed", ran.get("executed", True))
        report("R02-02", "operation: failure reported with durable effects", raised and durable_effects(kit) > 0)
    with synthetic_store("rp02p-02-legal") as kit:
        start = max_seq(session(kit.facade.store).conn)
        for kind in ("request", "dispatch", "ingest"):
            sys_txn(kit.facade.store, kind, kit.actor, kit.domain, lambda conn, seq, now: seq, "propose")
        kit.facade.capture_source(kit.capture_request(op_id()))
        report("R02-02", "legal sequential transactions missing",
               committed_kinds(session(kit.reopen().store).conn, start) != ["request", "dispatch", "ingest", "capture"])


# R02-03: an error raised after a real COMMIT
class AfterCommit:
    def __init__(self, conn):
        self._c = conn

    def __getattr__(self, name):
        return getattr(self._c, name)

    @property
    def in_transaction(self):
        return self._c.in_transaction

    def execute(self, sql, params=()):
        if sql == "COMMIT":
            self._c.execute(sql)
            raise sqlite3.OperationalError("synthetic error after commit")
        return self._c.execute(sql, params)


def r0203():
    with synthetic_store("rp02p-03") as kit:
        store = kit.facade.store
        start = max_seq(session(store).conn)
        real = session(store).conn
        session(store).conn = AfterCommit(real)
        code = None
        try:
            sys_txn(store, "ingest", kit.actor, kit.domain,
                    lambda conn, seq, now: held_insert(conn, store, seq, "held_rp02after"), "propose")
        except PrimsError as e:
            code = e.code
        finally:
            session(store).conn = real
        durable = committed_kinds(session(kit.reopen().store).conn, start) == ["ingest"]
        report("R02-03", "committed ingest reported as an error (" + str(code) + ")", durable and code is not None)
        report("R02-03", "OP_FAILED_NO_EFFECT with committed effects", durable and code == "OP_FAILED_NO_EFFECT")


# R02-04: repeated identifier claims of one record hide other records
def sequential_record_ids():
    counter = itertools.count(1)
    return patch.object(records, "new_id", lambda p: "rec_" + format(next(counter), "032x") if p == "rec" else new_id(p))


def r0204():
    with synthetic_store("rp02p-04", catalog=True) as kit, sequential_record_ids():
        f = kit.facade
        version = load_fixture("ds10/catalog.json")["version"]
        for i, spaces in enumerate((range(4), [0], [0], [0])):
            f.create_record(dict(actor=kit.actor, domain_id=kit.domain, operation_id=f"dup{i}",
                                 catalog_version=version, type="instrument", label=f"Synthetic {i}", attributes={},
                                 aliases=[], identifiers=[{"scheme": "lot", "value": "DUP99",
                                                           "issuer_namespace": f"n{j}"} for j in spaces]))
        for limit, want, trunc in ((2, 2, True), (4, 4, False), (10, 4, False)):
            out = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="DUP99", limit=limit,
                                    type_keys=["instrument"])
            ids = [i["object_id"] for i in out["items"]]
            bad = len(ids) != want or len(set(ids)) != len(ids) or ids != sorted(ids) or out["truncated"] is not trunc
            report("R02-04", f"limit {limit}: items/truncation wrong", bad)


# R02-05: historical receipts after read is revoked
def r0205():
    with synthetic_store("rp02p-05") as kit:
        f = kit.facade
        b = actor_with(kit, "read", "capture")
        req = kit.capture_request("rp02p-hist", actor=b)
        f.capture_source(req)
        revoke(kit, b, "read")
        for label, call in (("replay", lambda: f.capture_source(req)),
                            ("get_operation", lambda: f.get_operation(actor=b, domain_id=kit.domain, kind="capture",
                                                                      operation_id="rp02p-hist"))):
            try:
                out = call()
                leaked = "receipt" in out
            except PrimsError:
                leaked = False
            report("R02-05", f"{label} returns the receipt without current read", leaked)


# R02-06: admission binding
def admission(kit, op, **over):
    ident = kit.facade.store.identity
    fx = load_fixture("ds10/admission_operation.json")
    scope = {"issuer": "cli", "actor": kit.actor, "domain_id": kit.domain, "store_instance_id": ident.store_instance_id,
             "lineage_id": ident.lineage_id, "operation_kind": "admission"}
    return operations.OperationSpec("admission", op, kit.domain, kit.actor, dict(fx, operation_id=op, scope=scope,
                                                                                 **over))


def receipt_from(spec, mutate=None):
    fx = load_fixture("ds10/receipt.json")

    def body(ctx):
        if mutate:
            mutate(spec)
        p = spec.payload
        return {"proposal": dict(fx["proposal"], proposal_id=p["proposal_id"],
                                 revision=p["proposal_revision"], group_id=p["group_id"]),
                "context_digest": fx["context_digest"], "authority_binding_digest": fx["authority_binding_digest"],
                "records": [], "relations": [], "source_links": [], "unanchored_evidence": []}
    return body


def r0206():
    report("R02-06", "DS-10 receipt digest does not reproduce",
           operations.receipt_digest("admission", load_fixture("ds10/receipt.json")) !=
           "sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9")
    for label, over in (("bool revision", {"proposal_revision": True}), ("zero revision", {"proposal_revision": 0}),
                        ("negative revision", {"proposal_revision": -3})):
        with synthetic_store("rp02p-06") as kit:
            spec = admission(kit, "rp02p-adm", **over)
            try:
                operations.run_operation(kit.facade.store, spec, receipt_from(spec))
                committed = True
            except PrimsError:
                committed = False
            report("R02-06", f"{label} admitted", committed)
    with synthetic_store("rp02p-06m") as kit:
        spec = admission(kit, "rp02p-mut")
        try:
            operations.run_operation(kit.facade.store, spec,
                                     receipt_from(spec, lambda s: s.payload.update(group_id="grp_syn_different")))
            committed = True
        except PrimsError:
            committed = False
        report("R02-06", "callback mutation rebound the committed operation", committed)


# R02-07: lifecycle (raw SQL on the actual DDL)
def accepted(db, fn):
    try:
        fn()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK")


def r0207():
    def designation_in_ordinary(db):
        with db.txn("manual_create", "manual_create") as t:
            db.x("UPDATE writer_designation SET designation_state = 'recovery_isolated', state_seq = ?", t.seq)

    def retirement_row_while_active(db):
        with db.txn("retire", "retire") as t:
            db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", db.lin, t.seq - 1, "sha256:" + "0a" * 32,
                 t.op, "2026-12-11T00:00:00.000Z", t.seq)

    def self_successor(db):  # quiesce; a retirement row alone; then self-successor + retired designation
        with db.txn("retire", "retire") as t:
            db.x("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ?", t.seq)
        with db.txn("retire", "retire") as t:
            db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", db.lin, t.seq - 1, "sha256:" + "0a" * 32,
                 t.op, "2026-12-11T00:00:00.000Z", t.seq)
        with db.txn("retire", "retire") as t:
            db.x("UPDATE lineage_retirement SET successor_lineage_id = lineage_id")
            db.x("UPDATE writer_designation SET designation_state = 'retired', state_seq = ?", t.seq)

    def legal_retirement(db):
        with db.txn("retire", "retire") as t:
            db.x("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ?", t.seq)
        with db.txn("retire", "retire") as t:
            db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", db.lin, t.seq - 1, "sha256:" + "0a" * 32,
                 t.op, "2026-12-11T00:00:00.000Z", t.seq)
            db.x("UPDATE writer_designation SET designation_state = 'retired', state_seq = ?", t.seq)
            db.x("UPDATE store_meta SET store_role = 'retired'")

    for label, fn, want in (("recovery designation in an ordinary transaction", designation_in_ordinary, False),
                            ("retirement row while the designation stays active", retirement_row_while_active, False),
                            ("partial retirement, then self-successor", self_successor, False),
                            ("legal two-stage retirement refused", legal_retirement, True)):
        db = RawDB()
        try:
            report("R02-07", label, accepted(db, lambda: fn(db)) is not want)
        finally:
            db.conn.close()


# R02-08: Owner projection over a restricted domain and a domain without read
def r0208():
    with synthetic_store("rp02p-08") as kit:
        f = kit.facade
        doms = {}
        for label in ("restricted", "read-revoked"):
            dom = f.create_domain(dict(actor=kit.actor, domain_id=kit.domain, operation_id=op_id(),
                                       label="Synthetic " + label))["receipt"]["created_domain_id"]
            f.capture_source(kit.capture_request(op_id(), text="Synthetic note", domain_id=dom))
            doms[label] = dom
        f.revise_policy(dict(actor=kit.actor, domain_id=doms["restricted"], operation_id=op_id(),
                             offline_rule="durable_local", domain_status="restricted"))
        revoke(kit, kit.actor, "read", doms["read-revoked"])
        while f.refresh_projection(actor=kit.actor)["indexed"]:
            pass
        conn = session(f.store).conn
        for label, dom in doms.items():
            ordinal = conn.execute("SELECT domain_ordinal FROM domain WHERE domain_id = ?", (dom,)).fetchone()[0]
            rows = conn.execute(f"SELECT count(*) FROM fts_d{ordinal}").fetchone()[0]
            report("R02-08", f"{label} domain content projected", rows > 0)


# R02-09: shared consumer contracts
def r0209():
    for code in ("GROUP_SEMANTIC", "GROUP_ANCHOR", "GROUP_REF_UNAVAILABLE", "GROUP_TRUSTED_CONTEXT", "GROUP_SCOPE"):
        report("R02-09C", f"{code} rejects the envelope", CODES[code].outcome != "blocked")
    spec = F.INTERFACES["dispose_held"]
    report("R02-09A", "disposition promises receipt/replay on a primitive without them",
           "receipt" in C.DispositionAck.__annotations__ and "run_system_transaction" in spec.transaction)
    held_keys = C.HeldView.__annotations__
    report("R02-09B", "held view lacks commit-log actor and request-match fields",
           not {"received_by", "request_matched", "claimed_request_id"} <= set(held_keys))
    with synthetic_store("rp02p-09", catalog=True) as kit:
        version = load_fixture("ds10/catalog.json")["version"]
        kit.facade.create_record(dict(actor=kit.actor, domain_id=kit.domain, operation_id="c1", catalog_version=version,
                                      type="instrument", label="Synthetic meter", attributes={}, aliases=["meter QX"],
                                      identifiers=[]))
        out = kit.facade.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="meter QX", limit=5)
        item = out["items"][0]
        report("R02-09D", "candidate items lack matched_value/ambiguity_flags/aliases",
               not {"matched_value", "ambiguity_flags", "aliases"} <= set(item))
        report("R02-09D", "candidate coverage lacks searched_fields", "searched_fields" not in out["coverage"])


for probe in (r0201, r0202, r0203, r0204, r0205, r0206, r0207, r0208, r0209):
    try:
        probe()
    except Exception as e:  # a probe that cannot run on this tree is reported, never hidden
        report(probe.__name__.upper().replace("R02", "R02-")[:6], f"probe error {type(e).__name__}", True)

defects = [r for r in results if r[2] == "DEFECT"]
print(f"TOTAL {len(results)} probes, {len(defects)} DEFECT")
sys.exit(int(len(results) != 51 or bool(defects)))
