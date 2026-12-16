"""DEV launcher for the bounded WP06 synthetic Tk workspace.

Run from the repository root on Windows:

    $env:PYTHONPATH = "product"
    python -X utf8 product/tests/wp06/launch_workspace.py --dev-root C:\\Temp\\prims-wp06-demo

If the DEV root has no store, a fresh synthetic store is created. Reusing the
same --dev-root reopens that exact store without overwriting it. Use --new to
refuse accidentally overwriting an existing workspace. Use another DEV root for
a separate fresh demonstration store.

This test-only launcher owns route/egress-grant/fixture registration through the
injected scenario driver. Production application/UI modules import no test code.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
if str(PRODUCT_ROOT) not in sys.path:
    sys.path.insert(0, str(PRODUCT_ROOT))

from prims.app import launch  # noqa: E402
from prims.service.facade import PrimsFacade  # noqa: E402
from prims.ui.common.controller import WorkspaceController  # noqa: E402
from prims.ui.common.service import WorkspaceService  # noqa: E402
from tests.wp06.dev_setup import create_fresh_store  # noqa: E402
from tests.wp06.scenario_driver import SyntheticScenarioDriver  # noqa: E402

_META_NAME = "wp06-workspace.json"


def _inside_repository(path: Path) -> bool:
    return any((p / ".git").exists() for p in (path, *path.parents))


def _prepare(args: argparse.Namespace) -> tuple[Path, Path, dict]:
    dev_root = Path(args.dev_root).resolve()
    if _inside_repository(dev_root):
        raise SystemExit("refusing a DEV root inside a Git repository; use an external synthetic root")
    store_dir = dev_root / "store"
    meta_path = dev_root / _META_NAME
    if dev_root.exists() and not dev_root.is_dir():
        raise SystemExit("--dev-root must be a directory path")
    if args.new and store_dir.exists():
        raise SystemExit(f"refusing to overwrite existing synthetic store: {store_dir}")
    if store_dir.exists():
        if not meta_path.exists():
            raise SystemExit(
                "existing store has no WP06 launcher metadata; use a fresh --dev-root "
                "(the launcher will not guess identity with SQL)")
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            raise SystemExit("WP06 launcher metadata is unreadable; use a fresh --dev-root")
        for key in ("owner_id", "domain_id"):
            if not isinstance(meta.get(key), str) or not meta.get(key):
                raise SystemExit("WP06 launcher metadata is incomplete; use a fresh --dev-root")
        print(f"Reopening synthetic workspace: {store_dir}")
        return dev_root, store_dir, meta
    if meta_path.exists():
        raise SystemExit("launcher metadata exists but its store is missing; use a fresh --dev-root")
    dev_root.mkdir(parents=True, exist_ok=True)
    meta = create_fresh_store(dev_root, store_dir)
    with open(meta_path, "x", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
    print(f"Created fresh synthetic workspace: {store_dir}")
    return dev_root, store_dir, meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-root", required=True,
                        help="external synthetic DEV root; reusing it reopens the same store")
    parser.add_argument("--new", action="store_true",
                        help="create a fresh workspace and refuse if the store already exists")
    parser.add_argument("--auto-close-ms", type=int, default=None,
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    dev_root, store_dir, meta = _prepare(args)
    driver = SyntheticScenarioDriver()

    def service_factory():
        facade = PrimsFacade.open(store_dir, dev_root=dev_root)
        return WorkspaceService(
            facade, meta["owner_id"], meta["domain_id"], scenario_driver=driver,
            workspace_label=meta.get("workspace_label", "PRIMS WP06 Synthetic Workspace"))

    controller = WorkspaceController(service_factory, worker_name="prims-wp06-service-worker")
    try:
        launch(controller, auto_close_ms=args.auto_close_ms)
    finally:
        controller.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
