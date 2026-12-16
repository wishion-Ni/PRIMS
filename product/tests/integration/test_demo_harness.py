"""Executable developer demonstration smoke test (CLI equivalent; Tk is not displayed)."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from tests.integration.support import PRODUCT_ROOT
from tests.support import new_case_dir, remove_case_dir


class DemoHarnessTests(unittest.TestCase):
    def test_cli_demo_runs_actual_dev_store_end_to_end(self) -> None:
        case = new_case_dir("l1-demo-harness")
        try:
            dev_root = case / "devroot"
            script = PRODUCT_ROOT / "tests" / "integration" / "demo_l1.py"
            env = dict(os.environ, PYTHONPATH=str(PRODUCT_ROOT), PYTHONIOENCODING="utf-8")
            completed = subprocess.run(
                [sys.executable, "-X", "utf8", str(script), "--dev-root", str(dev_root)],
                cwd=str(PRODUCT_ROOT), env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("DEMO_OK", completed.stdout)
            self.assertIn('"group_key": "g3"', completed.stdout)
            self.assertIn("GROUP_DUPLICATE_CANDIDATE", completed.stdout)
            self.assertIn("APPR_DIGEST_MISMATCH", completed.stdout)
            self.assertIn('"schema": "prims.admission.receipt/1"', completed.stdout)
            self.assertIn("source_links", completed.stdout)
            self.assertIn("measurement_event", completed.stdout)
        finally:
            remove_case_dir(case)


if __name__ == "__main__":
    unittest.main()
