"""RP01 bounded growth check: SQLite VM steps of changed candidate/search paths at two sizes.

Run from product/ with PRIMS_LAB_ROOT set (stores live in the synthetic lab only).
Counts VM instructions via a progress handler (deterministic, host-independent),
not wall time. Synthetic data only.
"""
import json
import sys

from tests.support.storekit import session
from tests.support import load_fixture
from tests.support.storekit import synthetic_store

CATALOG = load_fixture("ds10/catalog.json")["version"]


def steps(conn, fn):
    n = [0]

    def tick():
        n[0] += 1
        return 0
    conn.set_progress_handler(tick, 100)
    try:
        out = fn()
    finally:
        conn.set_progress_handler(None, 100)
    return n[0] * 100, out


def rec(f, kit, op, type_key, label, alias=None, ident=None):
    req = {"operation_id": op, "actor": kit.actor, "domain_id": kit.domain, "catalog_version": CATALOG,
           "type": type_key, "label": label, "attributes": {}}
    if alias:
        req["aliases"] = [alias]
    if ident:
        req["identifiers"] = [{"scheme": "lot", "value": ident}]
    f.create_record(req)


def build(label, unrelated, shared, instruments=3):
    cm = synthetic_store(label, catalog=True)
    kit = cm.__enter__()
    f = kit.facade
    for i in range(unrelated):
        rec(f, kit, f"u{i}", "specimen", f"Unrelated {i}", alias=f"u-alias-{i}", ident=f"U{i}")
    for i in range(shared):
        rec(f, kit, f"s{i}", "specimen", "Same Label QX", alias="film-QX", ident="LOT7-QX")
    for i in range(instruments):
        rec(f, kit, f"i{i}", "instrument", "Same Label QX", alias="film-QX", ident="LOT7-QX")
    return cm, kit


def measure(kit, projected):
    f, conn = kit.facade, session(kit.facade.store).conn
    if projected:
        while f.refresh_projection(actor=kit.actor)["indexed"]:
            pass
    out = {}
    for name, mention, types in (("identifier_typed", "LOT7-QX", ["instrument"]),
                                 ("alias_typed", "film-QX", ["instrument"]),
                                 ("alias_norm_typed", "FILM-qx", ["instrument"]),
                                 ("label_typed", "Same Label QX", ["instrument"]),
                                 ("identifier_untyped", "LOT7-QX", None),
                                 ("substring_typed", "abel Q", ["instrument"]),
                                 ("unrelated_exact", "u-alias-7", None)):
        n, res = steps(conn, lambda: f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention=mention,
                                                       type_keys=types, limit=20))
        out[name] = {"vm_steps": n, "items": len(res["items"]), "truncated": res["truncated"],
                     "complete": res["coverage"]["complete_within_scope"]}
    n, res = steps(conn, lambda: f.search_sources(actor=kit.actor, domain_id=kit.domain, query="nothing here"))
    out["search_sources"] = {"vm_steps": n, "items": len(res["items"])}
    return out


def main():
    sizes = [("store_growth", 1000, 600), ("store_growth", 4000, 600),
             ("shared_growth", 1000, 600), ("shared_growth", 1000, 2400)]
    report = []
    for axis, unrelated, shared in sizes:
        cm, kit = build(f"rp01-growth-{axis}-{unrelated}-{shared}", unrelated, shared)
        try:
            report.append({"axis": axis, "unrelated": unrelated, "shared": shared,
                           "pending": measure(kit, projected=False), "projected": measure(kit, projected=True)})
        finally:
            cm.__exit__(None, None, None)
        print(json.dumps(report[-1], sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
