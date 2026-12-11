"""Shared synthetic test harness. All generated files go to a fresh owned
directory under $PRIMS_DS12_RUNTIME (external synthetic root) or, if unset,
the system temporary directory. Nothing is written inside the repository."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG_ROOT = HERE.parent
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from prims_ds12 import fixture_model, service  # noqa: E402
from prims_ds12.store import Store  # noqa: E402

FIXTURE = json.loads((PKG_ROOT / "fixtures" / "synthetic_scenario.json").read_text(encoding="utf-8"))
OWNER = FIXTURE["owner"]


def runtime_root() -> Path:
    env = os.environ.get("PRIMS_DS12_RUNTIME")
    if env:
        root = Path(env)
        if not root.is_dir():
            raise RuntimeError("PRIMS_DS12_RUNTIME must name an existing directory")
        return root
    return Path(tempfile.gettempdir())


class SliceTest(unittest.TestCase):
    """Fresh store + synthetic objects per test."""

    def setUp(self):
        self.run_dir = runtime_root() / f"ds12-test-{uuid.uuid4().hex[:12]}"
        self.run_dir.mkdir(exist_ok=False)
        self.store_dir = self.run_dir / "store"
        self.store = Store.genesis(self.store_dir, OWNER, FIXTURE["domain"])
        self.addCleanup(self._close)
        self.dom = service.domain_by_label(self.store, FIXTURE["domain"])
        self.ids = {}
        for o in FIXTURE["objects"]:
            self.ids[o["key"]] = service.create_object_manual(
                self.store, OWNER, self.dom, o["type"], o["label"], o["attributes"], o["aliases"])["object_id"]

    def _close(self):
        try:
            self.store.close()
        except Exception:
            pass

    def fresh(self):
        """Start over on a brand-new synthetic store within the same test."""
        self.store.close()
        self.setUp()

    def reopen(self):
        self.store.close()
        self.store = Store.open(self.store_dir)
        return self.store

    # helpers -------------------------------------------------------------
    def capture(self, key="main", text=None):
        return service.capture_source(self.store, OWNER, self.dom, text or FIXTURE["notes"][key],
                                      FIXTURE["captured_at"])

    def request(self, source_id, terms=("光谱仪A", "氧化镓", "硅片")):
        return service.request_proposal(self.store, OWNER, source_id, list(terms))

    def fixture_payload(self, req) -> dict:
        return json.loads(fixture_model.propose(req["context"]))

    def ingest(self, req, payload):
        raw = payload if isinstance(payload, (bytes, str)) else json.dumps(payload, ensure_ascii=False)
        return service.ingest_response(self.store, OWNER, req["request_id"], raw)

    def ready_proposal(self, key="main"):
        src = self.capture(key)
        req = self.request(src["source_id"])
        ready = self.ingest(req, self.fixture_payload(req))
        return src, req, ready

    def approve_first(self, ready):
        g = ready["review"]["groups"][0]
        service.approve_group(self.store, OWNER, ready["proposal_id"], ready["revision"], g["group_key"],
                              g["digest"])
        return g

    def counts(self):
        return service.counts(self.store)

    def assertOutcome(self, exc_ctx, outcome, code=None):
        err = exc_ctx.exception
        self.assertEqual(err.outcome, outcome, err.as_dict())
        if code is not None:
            self.assertEqual(err.code, code, err.as_dict())
