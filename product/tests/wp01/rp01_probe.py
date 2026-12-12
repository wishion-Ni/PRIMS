"""RP01 failing-reproduction probe: one script, run against the reviewed tree and the repaired tree.

Each probe prints DEFECT (the review finding reproduces) or FIXED. Run with the
product directory of the tree under test as cwd/PYTHONPATH and PRIMS_LAB_ROOT
set; synthetic stores only. No probe prints ids, paths or text.
"""
import inspect
import sqlite3
import sys

from prims.core.errors import CODES, PrimsError
from prims.service import facade as F
from prims.store import authority, operations
from tests.support.rawdb import RawDB
from tests.support.storekit import synthetic_store

results = []


def report(finding, probe, defect):
    results.append((finding, probe, "DEFECT" if defect else "FIXED"))
    print(f"{finding:5} {'DEFECT' if defect else 'FIXED ':6} {probe}", flush=True)


def accepted(db, fn):
    try:
        fn()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK")


# F-04: structural transaction integrity (raw SQL on the actual DDL); a fresh store per probe
def fresh_probe(label, fn):
    db = RawDB()
    try:
        report("F-04", label, accepted(db, lambda: fn(db)))
    finally:
        db.conn.close()


def issuer_in_manual(db):
    with db.txn("manual_create", "manual_create") as t:
        db.x("INSERT INTO operation_issuer VALUES ('cli2', 'unreviewed surface', ?)", t.seq)


def unsealed(sql):
    def run(db):
        db.conn.execute("BEGIN")
        db.conn.execute(sql)
        db.conn.execute("COMMIT")
    return run


def in_unrelated(sql):
    def run(db):
        with db.txn("manual_create", "manual_create"):
            db.x(sql)
    return run


fresh_probe("issuer registered inside a manual_create transaction", issuer_in_manual)
for col, sql in (("store_role", "UPDATE store_meta SET store_role = 'retired'"),
                 ("schema_version", "UPDATE store_meta SET schema_version = 2")):
    fresh_probe(f"unsealed store_meta change ({col})", unsealed(sql))
    fresh_probe(f"store_meta {col} changed under an unrelated (manual_create) transaction", in_unrelated(sql))

# F-03 / F-05 / F-06 / F-02 on a synthetic store
with synthetic_store("rp01-repro") as kit:
    f = kit.facade
    a2 = f.create_actor({"operation_id": "r-a2", "actor": kit.actor, "domain_id": kit.domain, "actor_kind": "person",
                         "display_label": "Synthetic Restricted"})["receipt"]["actor_id"]
    for cap in ("capture", "read", "search", "setup_repair"):
        f.issue_grant({"operation_id": f"r-g-{cap}", "actor": kit.actor, "domain_id": kit.domain, "grantee": a2,
                       "capability": cap})

    def ok(fn):
        try:
            fn()
            return True
        except PrimsError:
            return False
    report("F-03", "non-Owner with setup_repair creates a domain",
           ok(lambda: f.create_domain({"operation_id": "r-d", "actor": a2, "domain_id": kit.domain,
                                       "label": "Synthetic Repro Domain"})))
    report("F-03", "non-Owner with setup_repair creates an actor",
           ok(lambda: f.create_actor({"operation_id": "r-a3", "actor": a2, "domain_id": kit.domain,
                                      "actor_kind": "software", "display_label": "Synthetic X"})))
    report("F-03", "status/verify callable without any actor",
           "actor" not in inspect.signature(f.status).parameters)

    src = f.capture_source(kit.capture_request("r-cap", text="alpha beta gamma original"))["receipt"]
    refresh = (lambda: f.refresh_projection(actor=kit.actor)) if "actor" in inspect.signature(
        f.refresh_projection).parameters else f.refresh_projection
    while refresh()["indexed"]:
        pass
    f.correct_capture({"operation_id": "r-fix", "actor": kit.actor, "domain_id": kit.domain,
                       "source_id": src["source_id"], "base_revision": 1, "reason": "synthetic",
                       "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                                    "text": "delta epsilon corrected"}})
    hit = f.search_sources(actor=kit.actor, domain_id=kit.domain, query="alpha")["items"]
    report("F-05", "superseded revision returned without a stale/current label",
           bool(hit) and "is_current" not in hit[0])
    report("F-06", "search item without match_basis (folded vs exact)", bool(hit) and "match_basis" not in hit[0])

    missing = [c for c in ("REQ_CONTEXT_STALE", "RESP_SCHEMA", "GROUP_DUPLICATE_CANDIDATE", "ADM_AUTHORITY_REVOKED")
               if c not in CODES]
    report("F-02", f"contract codes unregistered ({len(missing)} of 4 probed)", bool(missing))
    report("F-02", "admission/review kinds without a capability mapping",
           "admission" not in authority.CAPABILITY_FOR_KIND)
    stub = getattr(F.PrimsFacade, "admit_group")
    report("F-02", "boundary stubs take *args/**kwargs (no typed signature)",
           any(p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in inspect.signature(stub).parameters.values()))
    try:
        operations.OperationSpec("admission", "r-adm", kit.domain, kit.actor, {}, receipt_kind="admission")
        admission_supported = "admission" in getattr(operations, "RECEIPT_SCHEMA", {})
    except Exception:
        admission_supported = False
    report("F-02", "kernel has no admission receipt profile", not admission_supported)

# F-01: equality completeness under a type filter (600 > the 500 snapshot cap share one identifier)
from tests.support import load_fixture  # noqa: E402
CATALOG = load_fixture("ds10/catalog.json")["version"]
with synthetic_store("rp01-repro-f01", catalog=True) as kit:
    f = kit.facade

    def rec(op, type_key):
        return f.create_record({"operation_id": op, "actor": kit.actor, "domain_id": kit.domain,
                                "catalog_version": CATALOG, "type": type_key, "label": "Same Label QX",
                                "attributes": {}, "aliases": ["film-QX"],
                                "identifiers": [{"scheme": "lot", "value": "LOT7-QX"}]})["receipt"]["record_id"]
    specimens = sorted(rec(f"s{i}", "specimen") for i in range(600))
    cut, instruments, i = specimens[499], [], 0
    while sum(r > cut for r in instruments) < 3 or len(instruments) < 3:
        instruments.append(rec(f"i{i}", "instrument"))
        i += 1
    refresh = (lambda: f.refresh_projection(actor=kit.actor)) if "actor" in inspect.signature(
        f.refresh_projection).parameters else f.refresh_projection
    while refresh()["indexed"]:
        pass
    for mention in ("LOT7-QX", "film-QX", "Same Label QX"):
        res = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention=mention, type_keys=["instrument"],
                                limit=50)
        got = {it["object_id"] for it in res["items"]}
        silent = got != set(instruments) and not res.get("truncated") and not res.get("scan_capped")
        report("F-01", f"typed equality ({len(got)}/{len(instruments)} instruments, flags clear) mention#{len(mention)}",
               silent or got != set(instruments))

print(f"defects={sum(r[2] == 'DEFECT' for r in results)} probes={len(results)}")
