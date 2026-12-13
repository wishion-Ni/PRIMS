"""Shared synthetic store builder for service-level tests.

Every store lives in a fresh case directory under the external lab root
(``PRIMS_LAB_ROOT``), inside a prepared DEV root; nothing is written into
the repository. Synthetic data only.
"""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from prims.service.facade import PrimsFacade
from prims.store import lifecycle
from tests.support import PRODUCT_ROOT, load_fixture, new_case_dir, remove_case_dir

SYNTHETIC_TEXT = "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。"
PY = sys.executable


class FakeClock:
    """Deterministic, settable UTC clock."""

    def __init__(self, start: datetime | None = None) -> None:
        self.value = start or datetime(2026, 12, 11, 0, 30, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, **kw) -> None:
        self.value = self.value + timedelta(**kw)

    def set(self, value: datetime) -> None:
        self.value = value


@dataclass
class Kit:
    case: Path
    dev_root: Path
    store_dir: Path
    info: dict
    facade: PrimsFacade
    clock: FakeClock

    @property
    def actor(self) -> str:
        return self.info["actor_id"]

    @property
    def domain(self) -> str:
        return self.info["domain_id"]

    def reopen(self, **kw) -> PrimsFacade:
        self.facade.close()
        self.facade = PrimsFacade.open(self.store_dir, dev_root=self.dev_root, clock=self.clock, **kw)
        return self.facade

    def capture_request(self, op_id: str, text: str = SYNTHETIC_TEXT, **overrides) -> dict:
        req = {"capture_operation_id": op_id, "actor": self.actor, "domain_id": self.domain,
               "channel": "quick_note", "captured_at": "2026-12-11T09:30:00+09:00",
               "original": {"encoding": "UTF-8", "language": "zh-Hans+en", "normalization": "none", "text": text}}
        req.update(overrides)
        return req

    def install_catalog(self, op_id: str = "catalog-ds10") -> dict:
        return self.facade.install_catalog({"operation_id": op_id, "actor": self.actor, "domain_id": self.domain,
                                            "catalog": load_fixture("ds10/catalog.json")})

    def run_cli(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
        env = dict(os.environ, PYTHONPATH=str(PRODUCT_ROOT), PYTHONIOENCODING="utf-8")
        return subprocess.run([PY, "-X", "utf8", "-m", "prims.cli", "--dev-root", str(self.dev_root), *args],
                              cwd=str(PRODUCT_ROOT), env=env, capture_output=True, timeout=timeout)


@contextmanager
def synthetic_store(label: str = "store", *, catalog: bool = False, clock: FakeClock | None = None,
                    keep_open: bool = True):
    """Yield a :class:`Kit` with a fresh DEV store (facade open unless ``keep_open=False``)."""
    case = new_case_dir(label)
    clock = clock or FakeClock()
    facade = None
    try:
        dev_root = lifecycle.prepare_dev_root(case / "devroot")
        store_dir = dev_root / "store"
        info = PrimsFacade.create_store(store_dir, owner_label="Synthetic Owner", domain_label="Synthetic Domain",
                                        dev_root=dev_root, clock=clock)
        if keep_open:
            facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
        kit = Kit(case, dev_root, store_dir, info, facade, clock)
        if catalog and facade is not None:
            kit.install_catalog()
        yield kit
    finally:
        try:
            if facade is not None:
                kit.facade.close()
        except Exception:
            pass
        remove_case_dir(case)


def session(store):
    """White-box test access for inspection, SQLite fault injection and raw DDL checks only."""
    from prims.store.coordinator import _session
    return _session(store)
