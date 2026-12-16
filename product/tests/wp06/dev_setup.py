"""Test-only fresh synthetic DEV store initializer for the WP06 workspace.

Writes only synthetic records through the public facade and a launcher metadata
sidecar outside the authoritative store.  No SQL or private store access is
used here.
"""

from __future__ import annotations

import json
from pathlib import Path

from prims.service.facade import PrimsFacade
from prims.store import lifecycle

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = PRODUCT_ROOT / "fixtures" / "core" / "ds10" / "catalog.json"


def load_synthetic_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def create_fresh_store(dev_root: Path, store_dir: Path, *, clock=None) -> dict:
    """Create one fresh synthetic DEV store with catalog and two candidates."""
    if store_dir.exists():
        raise RuntimeError("refusing to create over an existing store path")
    lifecycle.prepare_dev_root(dev_root)
    kwargs = {} if clock is None else {"clock": clock}
    info = PrimsFacade.create_store(
        store_dir, owner_label="WP06 Synthetic Workspace Owner",
        domain_label="WP06 Synthetic Workspace Domain", dev_root=dev_root, **kwargs)
    try:
        with PrimsFacade.open(store_dir, dev_root=dev_root, **kwargs) as facade:
            facade.install_catalog({
                "operation_id": "wp06-install-catalog", "actor": info["actor_id"],
                "domain_id": info["domain_id"], "catalog": load_synthetic_catalog()})
            facade.create_record({
                "operation_id": "wp06-candidate-specimen", "actor": info["actor_id"],
                "domain_id": info["domain_id"], "catalog_version": "prims.catalog/1",
                "type": "specimen", "label": "Specimen BETA", "attributes": {}})
            facade.create_record({
                "operation_id": "wp06-candidate-instrument", "actor": info["actor_id"],
                "domain_id": info["domain_id"], "catalog_version": "prims.catalog/1",
                "type": "instrument", "label": "Instrument ALPHA", "attributes": {}})
    except BaseException:
        raise
    return {
        "owner_id": info["actor_id"], "domain_id": info["domain_id"],
        "store_dir": str(store_dir.resolve()), "dev_root": str(dev_root.resolve()),
        "workspace_label": "PRIMS WP06 Synthetic Workspace",
    }
