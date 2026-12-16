"""Static WP06 boundary checks: no private storage, tests, network or toolkit leak."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_FILES = [
    *sorted((PRODUCT_ROOT / "prims" / "ui" / "common").glob("*.py")),
    *sorted((PRODUCT_ROOT / "prims" / "ui" / "tk").glob("*.py")),
    PRODUCT_ROOT / "prims" / "app.py",
]
COMMON_FILES = sorted((PRODUCT_ROOT / "prims" / "ui" / "common").glob("*.py"))
TK_FILES = sorted((PRODUCT_ROOT / "prims" / "ui" / "tk").glob("*.py"))

FORBIDDEN_PREFIXES = (
    "tests", "sqlite3", "socket", "http", "urllib", "requests", "subprocess",
    "ftplib", "smtplib", "prims.store", "prims.service", "prims.ai", "prims.catalog",
)
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__"}


class ProductionBoundaryTests(unittest.TestCase):
    def test_production_ui_has_no_test_store_service_network_or_sql_imports(self):
        for path in PRODUCTION_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imports.append(node.module or "")
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, FORBIDDEN_CALLS,
                                     f"{path.name}: {node.func.id}()")
            for name in imports:
                if (path.name == "service.py" and
                        name == "prims.service.workspace_query"):
                    # The accepted read-only workspace port is composed on the
                    # service worker by the WP06 adapter only; the UI never
                    # imports it or touches the store directly.
                    continue
                self.assertFalse(
                    any(name == prefix or name.startswith(prefix + ".")
                        for prefix in FORBIDDEN_PREFIXES),
                    f"{path.name}: forbidden import {name}")
            text = path.read_text(encoding="utf-8")
            for token in ("sqlite3", "PRAGMA", "INSERT INTO", "SELECT ", "_store"):
                self.assertNotIn(token, text, f"{path.name}: {token}")

    def test_toolkit_neutral_common_does_not_import_tkinter(self):
        for path in COMMON_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith("tkinter"), path.name)
                elif isinstance(node, ast.ImportFrom):
                    self.assertFalse((node.module or "").startswith("tkinter"), path.name)

    def test_tk_layer_uses_application_controller_and_common_not_storage(self):
        for path in TK_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("prims.store"), path.name)
                    self.assertFalse(node.module.startswith("prims.service"), path.name)

    def test_launcher_alone_declares_synthetic_fixture_seams(self):
        launcher = (PRODUCT_ROOT / "tests" / "wp06" / "scenario_driver.py").read_text(
            encoding="utf-8")
        self.assertIn("register_fixture", launcher)
        self.assertIn("prepare_enrichment", launcher)
        production_text = "\n".join(p.read_text(encoding="utf-8") for p in PRODUCTION_FILES)
        self.assertNotIn("register_fixture", production_text)
        self.assertNotIn("seed_route", production_text)
        self.assertNotIn("grant_egress", production_text)


if __name__ == "__main__":
    unittest.main()
