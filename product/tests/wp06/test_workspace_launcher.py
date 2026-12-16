"""WP06 launcher metadata tests (no Tk mainloop and no repository writes)."""

from __future__ import annotations

import argparse
import json
import unittest
from pathlib import Path

from tests.support import new_case_dir, remove_case_dir
from tests.wp06 import launch_workspace


class LauncherMetadataTests(unittest.TestCase):
    def test_fresh_workspace_then_reopen_without_overwrite(self):
        case = new_case_dir("wp06-launcher")
        try:
            dev_root = case / "devroot"
            first = launch_workspace._prepare(argparse.Namespace(
                dev_root=str(dev_root), new=False))
            self.assertEqual(first[0], dev_root.resolve())
            self.assertTrue(first[1].exists())
            meta_path = dev_root / "wp06-workspace.json"
            self.assertTrue(meta_path.exists())
            saved = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["owner_id"], first[2]["owner_id"])
            second = launch_workspace._prepare(argparse.Namespace(
                dev_root=str(dev_root), new=False))
            self.assertEqual(second[2]["owner_id"], first[2]["owner_id"])
            self.assertEqual(second[2]["domain_id"], first[2]["domain_id"])
            with self.assertRaises(SystemExit):
                launch_workspace._prepare(argparse.Namespace(
                    dev_root=str(dev_root), new=True))
            self.assertEqual(json.loads(meta_path.read_text(encoding="utf-8")),
                             saved)
        finally:
            remove_case_dir(case)


if __name__ == "__main__":
    unittest.main()
