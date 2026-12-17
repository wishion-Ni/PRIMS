"""DEV launcher for the bounded synthetic Qt research workspace (R1-QT-01).

Run from the repository root on Windows (PowerShell):

    $env:PYTHONPATH = "product"
    python -X utf8 product/tests/wp06/qt/launch_qt_workspace.py --dev-root C:\\Temp\\prims-qt-demo

The DEV root must be outside any Git repository. If it has no store, a fresh
synthetic store is created; reusing the same --dev-root reopens that exact store
without overwriting it (same sidecar metadata as the WP06 Tk launcher). Only
synthetic data, the deterministic demonstration organizer and the local store
are used: no network, provider, model or real research data.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

PRODUCT_ROOT = Path(__file__).resolve().parents[3]
if str(PRODUCT_ROOT) not in sys.path:
    sys.path.insert(0, str(PRODUCT_ROOT))

from prims.service.facade import PrimsFacade  # noqa: E402
from prims.ui.common.controller import WorkspaceController  # noqa: E402
from prims.ui.common.service import WorkspaceService  # noqa: E402
from tests.wp06.launch_workspace import _prepare  # noqa: E402
from tests.wp06.scenario_driver import SyntheticScenarioDriver  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dev-root", required=True,
                        help="external synthetic DEV root; reusing it reopens the same store")
    parser.add_argument("--new", action="store_true",
                        help="create a fresh workspace and refuse if the store already exists")
    parser.add_argument("--locale", choices=("en", "zh-Hans"), default="en",
                        help="initial interface language (switchable at runtime)")
    parser.add_argument("--auto-close-ms", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    fresh = not (Path(args.dev_root).resolve() / "store").exists()
    dev_root, store_dir, meta = _prepare(args)
    if fresh:
        # Seed records carry sub-second capture times; a note saved within the same
        # second would be recorded with a second-truncated earlier time and flagged
        # as a suspect clock. Waiting one second avoids that known store behaviour.
        time.sleep(1.2)
    driver = SyntheticScenarioDriver()

    def service_factory():
        facade = PrimsFacade.open(store_dir, dev_root=dev_root)
        return WorkspaceService(
            facade, meta["owner_id"], meta["domain_id"], scenario_driver=driver,
            workspace_label=meta.get("workspace_label", "PRIMS WP06 Synthetic Workspace"))

    from prims.ui.qt.app import run

    controller = WorkspaceController(service_factory, worker_name="prims-qt-service-worker")
    try:
        return run(controller, locale=args.locale, auto_close_ms=args.auto_close_ms,
                   screenshot_path=args.screenshot)
    finally:
        controller.close()


if __name__ == "__main__":
    raise SystemExit(main())
