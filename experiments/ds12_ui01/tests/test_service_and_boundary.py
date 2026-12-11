import ast
import pathlib
import subprocess
import sys
import unittest

from tests import support  # noqa: F401
from ds12_ui01.service import MockReviewService, Query

PKG = pathlib.Path(__file__).resolve().parents[1] / "ds12_ui01"


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = MockReviewService()

    def test_ten_thousand_deterministic_rows(self):
        p = self.svc.page(Query(), 0, 1)
        self.assertEqual(p.total, 10_000)
        again = MockReviewService().page(Query(), 0, 5)
        self.assertEqual(self.svc.page(Query(), 0, 5).rows, again.rows)

    def test_bounded_pages(self):
        for off, lim in ((0, 0), (0, 1001), (-1, 10)):
            with self.assertRaises(ValueError):
                self.svc.page(Query(), off, lim)
        self.assertEqual(len(self.svc.page(Query(), 9990, 200).rows), 10)
        self.assertEqual(self.svc.page(Query(), 10_000, 10).rows, ())

    def test_sorting_all_columns_both_directions(self):
        for col in range(7):
            for desc in (False, True):
                rows = self.svc.page(Query(sort_col=col, descending=desc), 0, 1000).rows
                keys = [r.cell(col) if col != 4 else r.score for r in rows]
                if col == 1:
                    keys = [k.casefold() for k in keys]
                self.assertEqual(keys, sorted(keys, reverse=desc), (col, desc))

    def test_filter_cjk_latin_symbol(self):
        for needle in ("衍射", "xrd", "µm", "λmax", "Fe₃O₄"):
            p = self.svc.page(Query(text=needle), 0, 1000)
            self.assertGreater(p.total, 0, needle)
            self.assertTrue(all(needle.casefold() in (r.id + r.title + r.kind + r.status + r.source).casefold()
                                for r in p.rows))
        self.assertEqual(self.svc.page(Query(text="no-such-token-☃"), 0, 10).total, 0)

    def test_detail_and_evidence(self):
        rid = self.svc.page(Query(), 0, 1).rows[0].id
        self.assertIn(rid, self.svc.detail(rid).body)
        ev = self.svc.evidence(rid)
        self.assertTrue(1 <= len(ev) <= 4)
        self.assertEqual(self.svc.evidence(rid), ev)
        self.assertTrue(all(len(e.sha256) == 64 for e in ev))

    def test_save_note_exact_bytes_and_lone_surrogate(self):
        s = "µ μ λ Å Å 中文 😀  "
        n = self.svc.save_note(s)
        self.assertEqual(n.text.encode("utf-8"), s.encode("utf-8"))
        self.assertEqual(n.utf8_len, len(s.encode("utf-8")))
        with self.assertRaises(UnicodeEncodeError):
            self.svc.save_note("bad \ud800")

    def test_service_module_has_no_qt(self):
        code = f"import sys; sys.path.insert(0, {str(PKG.parent)!r}); import ds12_ui01.service; print(any(m.startswith('PySide6') for m in sys.modules))"
        out = subprocess.run([sys.executable, "-I", "-c", code], cwd=PKG.parent, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


class BoundaryTests(unittest.TestCase):
    FORBIDDEN = {"sqlite3", "_sqlite3", "dbm", "shelve", "pickle"}

    def test_no_storage_imports_anywhere_in_package(self):
        for path in PKG.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            mods = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    mods |= {a.name.split(".")[0] for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    mods.add(node.module.split(".")[0])
            self.assertFalse(mods & self.FORBIDDEN, f"{path.name}: {mods & self.FORBIDDEN}")

    def test_widget_layer_uses_only_the_service_protocol(self):
        for name in ("ui.py", "models.py"):
            tree = ast.parse((PKG / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module == "service":
                    names = {a.name for a in node.names}
                    self.assertNotIn("MockReviewService", names, name)


if __name__ == "__main__":
    unittest.main()
