"""Static boundary checks for the Qt workspace package (same rules as WP06 Tk)."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PRODUCT_ROOT = Path(__file__).resolve().parents[3]
QT_DIR = PRODUCT_ROOT / "prims" / "ui" / "qt"
QT_FILES = sorted(QT_DIR.glob("*.py"))
PURE_MODULES = ("model.py", "textspan.py", "strings.py", "library_port.py", "__init__.py")

FORBIDDEN_PREFIXES = (
    "tests", "sqlite3", "socket", "http", "urllib", "requests", "subprocess",
    "ftplib", "smtplib", "prims.store", "prims.service", "prims.ai", "prims.catalog",
    "tkinter", "asyncio", "multiprocessing",
)
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__"}
FORBIDDEN_TOKENS = ("sqlite3", "PRAGMA", "INSERT INTO", "SELECT ", "_store", "register_fixture",
                    "seed_route", "grant_egress", "_facade", "_read_port", "api_key", "http://",
                    "https://", "admit_group(gid)\n")


def _imports(tree: ast.AST) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.append(("." * node.level) + (node.module or ""))
    return names


class QtBoundaryTests(unittest.TestCase):
    def test_package_exists(self) -> None:
        self.assertTrue(QT_FILES)

    def test_no_storage_service_network_test_or_toolkit_leaks(self) -> None:
        for path in QT_FILES:
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(path))
            for name in _imports(tree):
                self.assertFalse(any(name == p or name.startswith(p + ".") for p in FORBIDDEN_PREFIXES),
                                 f"{path.name}: forbidden import {name}")
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, FORBIDDEN_CALLS, f"{path.name}: {node.func.id}()")
            for token in FORBIDDEN_TOKENS:
                self.assertNotIn(token, text, f"{path.name}: {token}")

    def test_pure_modules_do_not_import_qt(self) -> None:
        for name in PURE_MODULES:
            tree = ast.parse((QT_DIR / name).read_text(encoding="utf-8"))
            for imported in _imports(tree):
                self.assertFalse(imported.startswith("PySide6"), f"{name}: {imported}")

    def test_only_public_application_layers_are_imported(self) -> None:
        allowed = ("prims.ui.common.i18n",)
        for path in QT_FILES:
            for name in _imports(ast.parse(path.read_text(encoding="utf-8"))):
                if name.startswith("prims."):
                    self.assertIn(name, allowed, f"{path.name}: {name}")

    def test_admission_is_only_reached_from_an_explicit_user_confirmation(self) -> None:
        text = (QT_DIR / "organize_page.py").read_text(encoding="utf-8")
        self.assertEqual(text.count("admit_group("), 1)
        before = text[: text.index("admit_group(")]
        self.assertIn('elif action == "add":', before)
        self.assertIn("self.confirm_dialog(", before[before.rindex('elif action == "add":'):])
        for path in QT_FILES:
            if path.name != "organize_page.py":
                self.assertNotIn("admit_group", path.read_text(encoding="utf-8"), path.name)
            self.assertNotIn("approve_group", (QT_DIR / "window.py").read_text(encoding="utf-8"))

    def test_common_and_tk_are_not_modified_by_qt_package(self) -> None:
        # The Qt package composes the shared controller; it defines no replacement for it.
        for path in QT_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("class WorkspaceController", text)
            self.assertNotIn("class WorkspaceService", text)


if __name__ == "__main__":
    unittest.main()
