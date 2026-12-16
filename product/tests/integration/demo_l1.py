"""Minimal developer demonstration of the bounded synthetic L1 joint lifecycle.

Test-only CLI harness (not a production UI).  It uses one actual DEV store and
the public facade for the lifecycle.  The only L1 seams are the existing
route/``ai_egress`` kernel seeding and the registered in-process deterministic
``dev_fixture`` response builder; there is no network, provider or real data.

Launch (from the repository root):

    $env:PYTHONPATH = "product"
    python -X utf8 product/tests/integration/demo_l1.py --dev-root C:\\Temp\\prims-l1-demo --manual

Use a fresh DEV root/store path each run.  ``--manual`` pauses between stages
for a hand-driven demonstration; without it the same sequence runs to completion
and prints ``DEMO_OK``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
if str(PRODUCT_ROOT) not in sys.path:
    sys.path.insert(0, str(PRODUCT_ROOT))

from prims.service.facade import PrimsFacade  # noqa: E402
from prims.service import request as request_service  # noqa: E402
from prims.store import lifecycle  # noqa: E402
from tests.wp02.wp02_support.l1kit import (  # noqa: E402
    L1Env,
    blocked_group,
    measure_group,
    proposal,
)


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _clock():
    return datetime(2026, 12, 16, 0, 30, tzinfo=timezone.utc)


def run(dev_root_arg: str, store_arg: str | None, *, manual: bool = False) -> dict:
    dev_root = Path(dev_root_arg).resolve()
    store_dir = (Path(store_arg).resolve() if store_arg else dev_root / "store")
    if store_dir.exists():
        raise SystemExit(f"refusing to reuse an existing store path: {store_dir}")
    lifecycle.prepare_dev_root(dev_root)
    info = PrimsFacade.create_store(
        store_dir, owner_label="Synthetic L1 Demo Owner", domain_label="Synthetic L1 Demo Domain",
        dev_root=dev_root, clock=_clock)
    facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=_clock)
    try:
        owner, domain = info["actor_id"], info["domain_id"]
        note = _load_json(PRODUCT_ROOT / "fixtures" / "integration" / "synthetic_note.json")
        catalog = _load_json(PRODUCT_ROOT / "fixtures" / "core" / "ds10" / "catalog.json")
        facade.install_catalog({"operation_id": "demo-install-catalog", "actor": owner,
                                "domain_id": domain, "catalog": catalog})

        def stage(title: str) -> None:
            print(f"--- {title} ---")
            if manual:
                try:
                    input("Press Enter to continue...")
                except EOFError:
                    pass

        stage("1. Genesis and synthetic candidates")
        specimen = facade.create_record({
            "operation_id": "demo-record-specimen", "actor": owner, "domain_id": domain,
            "catalog_version": "prims.catalog/1", "type": "specimen",
            "label": "Specimen BETA", "attributes": {}})["receipt"]["record_id"]
        instrument = facade.create_record({
            "operation_id": "demo-record-instrument", "actor": owner, "domain_id": domain,
            "catalog_version": "prims.catalog/1", "type": "instrument",
            "label": "Instrument ALPHA", "attributes": {}, "aliases": ["ALPHA"]})["receipt"]["record_id"]
        print(json.dumps({"specimen_id": specimen, "instrument_id": instrument}, sort_keys=True))

        stage("2. Natural-language capture")
        capture = facade.capture_source({
            "capture_operation_id": "demo-capture-1", "actor": owner, "domain_id": domain,
            "channel": "quick_note", "captured_at": "2026-12-16T09:30:00+09:00",
            "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                         "text": note["text"]}})["receipt"]
        print(json.dumps({"source_id": capture["source_id"],
                          "revision": capture["revision"]}, sort_keys=True))

        stage("3. Scoped dev_fixture context/request")
        env = L1Env(SimpleNamespace(facade=facade, actor=owner, domain=domain))
        route_id, route_revision = env.seed_route()
        env.grant_egress(route_id, route_revision)

        def deterministic_response(delivery):
            ctx = delivery["context"]
            specimen_id = next(c["object_id"] for c in ctx["candidates"]
                               if c["type"] == "specimen")
            unresolved = [{
                "mention": "noisy", "anchor": {"start": ctx["source"]["text"].index("noisy"),
                                               "end": ctx["source"]["text"].index("noisy") + 5,
                                               "quote": "noisy"},
                "reason": "synthetic unresolved mention", "candidate_ids": [specimen_id],
            }]
            return proposal(
                ctx,
                [measure_group(ctx, "g1"), blocked_group("g2"), measure_group(ctx, "g3")],
                unresolved=unresolved)

        env.register_fixture(deterministic_response)
        prepared = facade.request_enrichment(env.enrichment(
            capture["source_id"], capture["revision"]))
        print(json.dumps({"request_id": prepared["request_id"],
                          "attempt_id": prepared["attempt_id"]}, sort_keys=True))

        stage("4. Deterministic dev_fixture dispatch and raw response")
        facade.request_proposal(env.ref(prepared))
        raw = request_service.take_dev_fixture_response(env.store, prepared["attempt_id"])
        facade.store_raw_response(env.raw_msg(prepared, raw))
        print(json.dumps({"raw_bytes": len(raw)}, sort_keys=True))

        stage("5. WP02 validation and durable proposal")
        validation = facade.validate_proposal(env.ref(prepared))
        print(json.dumps({k: validation[k] for k in
                          ("outcome", "validation_state", "proposal_id",
                           "proposal_revision", "review_available")}, sort_keys=True))
        proposal_id = validation["proposal_id"]

        stage("6. WP03 proposal presentation and review acknowledgment")
        batch = facade.open_review(actor=owner, domain_id=domain,
                                   request_id=prepared["request_id"])
        summary = [{"group_key": g["group_key"], "group_state": g["group_state"],
                    "codes": g["codes"]} for g in batch["groups"]]
        print(json.dumps({"groups": summary, "unresolved": batch["unresolved"],
                          "source": batch["source"]}, sort_keys=True))
        g1 = next(g for g in batch["groups"] if g["group_key"] == "g1")
        g3 = next(g for g in batch["groups"] if g["group_key"] == "g3")

        def approve(group, op_id):
            return facade.decide_group({
                "operation_id": op_id, "actor": owner, "domain_id": domain,
                "proposal_id": proposal_id, "proposal_revision": batch["proposal_revision"],
                "review_generation": group["review_generation"],
                "group_id": group["group_id"], "group_digest": group["group_digest"],
                "decision": "approve", "acknowledged": group["codes"]})

        try:
            facade.decide_group({
                "operation_id": "demo-approve-g3-empty", "actor": owner, "domain_id": domain,
                "proposal_id": proposal_id, "proposal_revision": batch["proposal_revision"],
                "review_generation": g3["review_generation"], "group_id": g3["group_id"],
                "group_digest": g3["group_digest"], "decision": "approve",
                "acknowledged": []})
        except Exception as exc:  # expected for a review-coded group
            print(json.dumps({"empty_ack_refused": getattr(exc, "code", type(exc).__name__)},
                             sort_keys=True))
        approved_g1 = approve(g1, "demo-approve-g1")
        approved_g3 = approve(g3, "demo-approve-g3")
        print(json.dumps({"g1_state": approved_g1["group_state"],
                          "g3_state": approved_g3["group_state"]}, sort_keys=True))

        stage("7. Transactional admission")
        admission = facade.admit_group({
            "operation": {
                "operation_id": "demo-admit-g1", "scope": {
                    "issuer": "cli", "actor": owner, "domain_id": domain,
                    "store_instance_id": env.store.identity.store_instance_id,
                    "lineage_id": env.store.identity.lineage_id, "operation_kind": "admission"},
                "proposal_id": proposal_id, "proposal_revision": 1,
                "group_id": g1["group_id"], "group_digest": g1["group_digest"]},
            "approval_id": approved_g1["approval"]["approval_id"]})
        receipt = admission["receipt"]
        print(json.dumps({"schema": receipt["schema"], "receipt_id": receipt["receipt_id"],
                          "records": receipt["records"], "relations": receipt["relations"],
                          "source_links": receipt["source_links"]}, sort_keys=True))

        stage("8. Source-linked query")
        record_id = receipt["records"][0]["record_id"]
        record = facade.get_record(actor=owner, domain_id=domain, record_id=record_id)
        relation = facade.get_relation(actor=owner, domain_id=domain,
                                       relation_id=receipt["relations"][0]["relation_id"])
        print(json.dumps({"record_id": record["record_id"], "type": record["type"],
                          "evidence": sorted(record["evidence"]),
                          "operation_anchors": len(record["operation_anchors"]),
                          "relation_id": relation["relation_id"], "rel_type": relation["rel_type"],
                          "relation_evidence": sorted(relation["evidence"])}, sort_keys=True))
        print("DEMO_OK")
        return {"proposal_id": proposal_id, "receipt_id": receipt["receipt_id"],
                "record_id": record_id}
    finally:
        try:
            facade.close()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-root", required=True, help="fresh DEV root directory outside the repository")
    parser.add_argument("--store", help="store directory (default: <dev-root>/store)")
    parser.add_argument("--manual", action="store_true", help="pause between demonstration stages")
    args = parser.parse_args()
    run(args.dev_root, args.store, manual=args.manual)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
