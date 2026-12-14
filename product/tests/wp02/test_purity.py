"""Static boundary checks: ``prims.ai`` stays pure, WP02-scoped and free of shared-service code.

Checks the source of every module under ``product/prims/ai`` (AST, no import side effects):
standard-library allowlist, no I/O / network / process / clock / randomness, no import of
WP01-owned packages, no second canonical serializer, and no provider or DDL artefacts.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

AI = Path(__file__).resolve().parents[2] / "prims" / "ai"

ALLOWED_IMPORTS = {"__future__", "calendar", "copy", "dataclasses", "hashlib", "json", "re", "typing"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input", "print"}
FORBIDDEN_ATTRS = {"now", "utcnow", "today", "time", "monotonic", "perf_counter", "environ", "getenv",
                   "urlopen", "connect", "system", "popen", "random", "uuid4", "sleep",
                   "write_text", "write_bytes", "read_text", "read_bytes", "mkdir", "unlink"}
FORBIDDEN_SQL = re.compile(r"\b(CREATE\s+TABLE|INSERT\s+INTO|ALTER\s+TABLE|PRAGMA)\b", re.I)


def modules():
    return sorted(p for p in AI.glob("*.py"))


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


class PurityTest(unittest.TestCase):
    def test_modules_exist(self):
        names = {p.stem for p in modules()}
        self.assertTrue({"codes", "context", "envelope", "groups", "limits", "pipeline", "ports", "revision_set", "wire"} <= names)

    def test_only_allowlisted_standard_library_and_package_relative_imports(self):
        for path in modules():
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertIn(a.name.split(".")[0], ALLOWED_IMPORTS, f"{path.name}: import {a.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0:
                        self.assertIn((node.module or "").split(".")[0], ALLOWED_IMPORTS, f"{path.name}: from {node.module}")
                    else:
                        self.assertLessEqual(node.level, 1, f"{path.name}: parent-package import")
                        self.assertNotIn((node.module or "").split(".")[0], {"core", "store", "service", "catalog"})

    def test_no_io_clock_network_process_or_randomness(self):
        for path in modules():
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, FORBIDDEN_CALLS, f"{path.name}: {node.func.id}()")
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, FORBIDDEN_ATTRS, f"{path.name}: .{node.attr}")

    def test_calendar_arithmetic_is_used_only_to_validate_a_supplied_instant_and_no_clock_is_read(self):
        src = (AI / "context.py").read_text(encoding="utf-8")
        self.assertIn("calendar.monthrange", src)
        for path in modules():
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("datetime", text, path.name)
            if path.name != "context.py":
                self.assertNotIn("calendar", text, path.name)

    def test_no_second_canonical_serializer_or_digest_profile(self):
        for path in modules():
            src = path.read_text(encoding="utf-8")
            self.assertNotIn("sort_keys", src, path.name)
            self.assertNotIn("separators", src, path.name)
            self.assertNotIn("json.dumps", src, path.name)
            self.assertNotIn("canonical_bytes", src, path.name)

    def test_only_raw_byte_hashes_are_computed_locally(self):
        uses = {p.name: len(re.findall(r"hashlib\.sha256", p.read_text(encoding="utf-8"))) for p in modules()}
        self.assertEqual({k: v for k, v in uses.items() if v}, {"context.py": 1, "wire.py": 1})

    def test_no_ddl_provider_or_secret_artefacts(self):
        for path in modules():
            src = path.read_text(encoding="utf-8")
            self.assertIsNone(FORBIDDEN_SQL.search(src), path.name)
            for word in ("https://", "http://", "socket", "dpapi", "api_key", "secret", "password", "bearer"):
                self.assertFalse(word in src.lower(), f"{path.name} mentions {word!r}")

    def test_all_package_files_are_in_the_authorized_directory(self):
        self.assertEqual(AI.name, "ai")
        self.assertEqual(AI.parent.name, "prims")
        extra = {p.name for p in AI.iterdir() if p.is_file()} - {p.name for p in modules()} - {"INTEGRATION_CONTRACT.md"}
        self.assertEqual(extra, set())


if __name__ == "__main__":
    unittest.main()
