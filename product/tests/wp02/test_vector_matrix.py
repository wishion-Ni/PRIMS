"""The vector traceability matrix must be complete, honest about classes, and point at real tests."""
import re
import unittest
from pathlib import Path

from wp02_support import matrix_doc

REPO = Path(__file__).resolve().parents[3]
SPEC = REPO / "architecture" / "DS10_R1_MINIMUM_CONTRACT.md"
TESTS_DIR = Path(__file__).resolve().parent


def _spec_ids():
    if not SPEC.is_file():
        return None
    text = SPEC.read_bytes().decode("utf-8").replace("\r\n", "\n")
    sec = text.split("## 10. Positive and negative vectors")[1].split("## 11.")[0]
    return [m.group(1) for m in re.finditer(r"^\| (V1-[PN]\d+[ab]?) \|", sec, re.M)]


def _all_test_ids():
    ids = set()

    def walk(s):
        for t in s:
            if isinstance(t, unittest.TestSuite):
                walk(t)
            else:
                ids.add(t.id())

    loader = unittest.TestLoader()
    walk(loader.discover(str(TESTS_DIR), pattern="test_*.py", top_level_dir=str(TESTS_DIR)))
    return ids


class MatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = matrix_doc.load()
        cls.ids = _all_test_ids()

    def test_every_spec_vector_has_exactly_one_entry(self):
        have = [v["id"] for v in self.m["vectors"]]
        self.assertEqual(len(have), len(set(have)))
        spec = _spec_ids()
        if spec is None:
            self.skipTest("spec not present in this checkout")
        self.assertEqual(sorted(have), sorted(spec))
        self.assertEqual(len(spec), 44)

    def test_classes_are_the_three_allowed_ones(self):
        for v in self.m["vectors"]:
            self.assertIn(v["class"], matrix_doc.ORDER, v["id"])

    def test_executed_and_partial_entries_cite_tests_and_say_what_is_not_covered(self):
        for v in self.m["vectors"]:
            if v["class"] in ("executed_pure", "partial"):
                self.assertTrue(v["tests"], v["id"])
                self.assertTrue(v["covered"], v["id"])
            if v["class"] == "partial":
                self.assertTrue(v["not_covered"], v["id"])
                self.assertTrue(v["dependency"], v["id"])

    def test_deferred_entries_claim_no_tests(self):
        for v in self.m["vectors"]:
            if v["class"] == "deferred":
                self.assertEqual(v["tests"], [], v["id"])
                self.assertTrue(v["not_covered"], v["id"])
                self.assertTrue(v["dependency"], v["id"])

    def test_every_cited_test_exists(self):
        missing = [(v["id"], t) for v in self.m["vectors"] for t in v["tests"] if t not in self.ids]
        self.assertEqual(missing, [])

    def test_no_test_is_cited_twice_within_one_vector(self):
        for v in self.m["vectors"]:
            self.assertEqual(len(v["tests"]), len(set(v["tests"])), v["id"])

    def test_generated_markdown_is_in_sync(self):
        # line-ending neutral: a Windows checkout may apply CRLF conversion
        doc = matrix_doc.DOC.read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(doc, matrix_doc.render(self.m))


if __name__ == "__main__":
    unittest.main()
