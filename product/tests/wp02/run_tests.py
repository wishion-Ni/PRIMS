"""Run the WP02 tests from any working directory: ``python product/tests/wp02/run_tests.py``.

Adds ``product/`` (for ``prims``) and this directory (for ``wp02_support``) to ``sys.path``,
then discovers ``test_*.py`` here. Standard library only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover(str(HERE), pattern="test_*.py", top_level_dir=str(HERE))
    result = unittest.TextTestRunner(verbosity=int("-v" in sys.argv) + 1).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
