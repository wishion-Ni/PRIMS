"""Render product/tests/wp02/VECTOR_TRACEABILITY.md from product/fixtures/ai/vector_matrix.json.

    python product/tests/wp02/wp02_support/matrix_doc.py --write

The markdown is generated; test_vector_matrix verifies it is in sync.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
TESTS = HERE.parents[1]
PRODUCT = HERE.parents[3]
MATRIX = PRODUCT / "fixtures" / "ai" / "vector_matrix.json"
DOC = TESTS / "VECTOR_TRACEABILITY.md"

ORDER = ("executed_pure", "partial", "deferred")


def load():
    return json.loads(MATRIX.read_bytes().decode("utf-8"))


def render(m):
    vs = m["vectors"]
    counts = {c: sum(1 for v in vs if v["class"] == c) for c in ORDER}
    out = []
    w = out.append
    w("# V1 vector traceability (R1-I02-A02, early pure checkpoint)\n")
    w("<!-- GENERATED from product/fixtures/ai/vector_matrix.json by "
      "product/tests/wp02/wp02_support/matrix_doc.py; do not edit by hand. -->\n")
    w("Source of expected results: `architecture/DS10_R1_MINIMUM_CONTRACT.md` section 10. "
      "Test names are `module.Class.method` under `product/tests/wp02/`.\n")
    w("Tests that use the labeled test double of the shared digest/catalog services show WP02's "
      "orchestration agrees with the double and the DS-10 vectors; they are not production catalog-engine "
      "acceptance.\n")
    w("This matrix is an implementer claim. It says which part of each vector WP02's pure "
      "logic executes; it does not say a vector is accepted, and no entry claims full WP02 acceptance.\n")
    w("## Classes\n")
    for c in ORDER:
        w(f"- **{c}**: {m['classes'][c]}")
    w("")
    w(f"Totals: {len(vs)} vectors - executed_pure {counts['executed_pure']}, "
      f"partial {counts['partial']}, deferred {counts['deferred']}.\n")
    w("## Summary\n")
    w("| Vector | Class | Tests | Dependency |")
    w("|---|---|---|---|")
    for v in vs:
        w(f"| {v['id']} | {v['class']} | {len(v['tests'])} | {v['dependency'] or '-'} |")
    w("")
    w("## Detail\n")
    for v in vs:
        w(f"### {v['id']} - {v['class']}\n")
        w(f"- Vector: {v['vector']}")
        w(f"- Spec expected: {v['spec_expected']}")
        if v["covered"]:
            w(f"- Covered by WP02 pure logic: {v['covered']}")
        if v["not_covered"]:
            w(f"- Not covered here: {v['not_covered']}")
        if v["dependency"]:
            w(f"- Depends on: {v['dependency']}")
        if v["tests"]:
            w("- Tests:")
            for t in v["tests"]:
                w(f"  - `{t}`")
        w("")
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv):
    text = render(load())
    if "--write" in argv:
        DOC.write_bytes(text.encode("utf-8"))
        print("wrote", DOC.name)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
