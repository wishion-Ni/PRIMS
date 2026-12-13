"""RP02 targeted growth check for the paths RP02 changed; runs on the reviewed and the repaired tree.

Run it from product/ with PRIMS_LAB_ROOT set. It uses synthetic stores only and prints no ids, paths or
text. It measures:

- identifier de-duplication (R02-04): SQLite VM steps for ``limit=2`` as one record's repeated claims
  grow (at most 32 per record);
- per-domain projection authority (R02-08): VM steps of a refresh as the number of domains grows;
- kernel overhead (R02-02/03/05): VM steps and wall time per capture. Wall time is indicative only and
  host-dependent; the authorizer runs when a statement is prepared, never per row.
"""
import itertools
import json
import sys
import time
from unittest.mock import patch

from prims.core.ids import new_id
from prims.service import records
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


def dedup(claims: int) -> dict:
    counter = itertools.count(1)
    fixed = lambda p: "rec_" + format(next(counter), "032x") if p == "rec" else new_id(p)  # noqa: E731
    with synthetic_store(f"rp02-growth-dedup-{claims}", catalog=True) as kit, patch.object(records, "new_id", fixed):
        f = kit.facade
        for i, n in enumerate((claims, 1, 1, 1)):
            f.create_record({"operation_id": f"d{i}", "actor": kit.actor, "domain_id": kit.domain,
                             "catalog_version": CATALOG, "type": "instrument", "label": f"Synthetic {i}",
                             "attributes": {}, "identifiers": [{"scheme": "lot", "value": "DUP99",
                                                                "issuer_namespace": f"n{j}"} for j in range(n)]})
        n, out = steps(session(f.store).conn, lambda: f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="DUP99",
                                                               limit=2, type_keys=["instrument"]))
        return {"claims_on_first_record": claims, "vm_steps": n, "items": len(out["items"]),
                "truncated": out["truncated"]}


def projection(domains: int) -> dict:
    with synthetic_store(f"rp02-growth-proj-{domains}") as kit:
        f = kit.facade
        for i in range(domains - 1):
            dom = f.create_domain({"operation_id": f"dom{i}", "actor": kit.actor, "domain_id": kit.domain,
                                   "label": f"Synthetic {i}"})["receipt"]["created_domain_id"]
            f.capture_source(kit.capture_request(f"c{i}", text="Synthetic note", domain_id=dom))
        f.capture_source(kit.capture_request("home", text="Synthetic note"))
        total, rounds = 0, 0
        while True:
            n, out = steps(session(f.store).conn, lambda: f.refresh_projection(actor=kit.actor))
            total += n
            rounds += 1
            if not out["indexed"]:
                break
        return {"domains": domains, "vm_steps_all_rounds": total, "rounds": rounds}


def kernel(captures: int) -> dict:
    with synthetic_store("rp02-growth-kernel") as kit:
        f = kit.facade
        f.capture_source(kit.capture_request("warm", text="Synthetic warm-up"))
        vm, t0 = 0, time.perf_counter()
        for i in range(captures):
            n, _ = steps(session(f.store).conn, lambda: f.capture_source(kit.capture_request(f"k{i}", text=f"Synthetic {i}")))
            vm += n
        wall = time.perf_counter() - t0
        return {"captures": captures, "vm_steps_per_capture": vm // captures,
                "wall_ms_per_capture_indicative": round(1000 * wall / captures, 2)}


def main():
    for row in [dedup(k) for k in (4, 16, 32)] + [projection(d) for d in (2, 8, 32)] + [kernel(200)]:
        print(json.dumps(row, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
