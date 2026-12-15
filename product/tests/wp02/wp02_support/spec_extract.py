"""Extract the accepted DS-10 JSON fixtures verbatim from the specification.

Test-support tool (WP02 scope). It never defines a fixture: every stored fixture
is the parsed content of one fenced JSON block of
``architecture/DS10_R1_MINIMUM_CONTRACT.md``, addressed by its 1-based fence line
numbers in the LF-normalised file. ``test_spec_fixtures`` re-extracts each block
from the live specification and fails if the stored copy differs, so a fixture
cannot drift from the authoritative text.

Usage (from the repository root)::

    python product/tests/wp02/wp02_support/spec_extract.py --write
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

SPEC_RELATIVE = "architecture/DS10_R1_MINIMUM_CONTRACT.md"
#: Git blob of the specification at the registration baseline (9430790).
SPEC_BLOB_OID = "e6ccc80f78eef1e3078f402d4efaf1d2a6980d01"
#: SHA-256 of the LF-normalised specification (equals the committed-blob digest).
SPEC_LF_SHA256 = "9263617cbccbe092b785ee50a7481b0dd27a3346cf5fcf1a131677731b0f0f0d"

# name -> (opening fence line, closing fence line), 1-based, LF-normalised text.
BLOCKS: dict[str, tuple[int, int, str]] = {
    "s22_catalog": (70, 122, "DS-10 §2.2 narrow catalog"),
    "s25_proposal": (229, 371, "DS-10 §2.5 synthetic proposal (g1 valid, g2 blocked)"),
    "s28_cf01_group": (473, 852, "DS-10 §2.8 complete C-F01/C-F02 group cf01"),
    "s28_pin_snapshot": (856, 868, "DS-10 §2.8 historical-pin snapshot summary"),
    "s62_context": (1544, 1621, "DS-10 §6.2 complete disclosed context"),
    "s62_authority_metadata": (1627, 1654, "DS-10 §6.2 trusted request authority metadata"),
    "p13_context": (1227, 1307, "DS-10 §5.6 V1-P13 context"),
    "p13_authority_preimage": (1311, 1336, "DS-10 §5.6 V1-P13 authority preimage"),
    "p13_proposal": (1340, 1461, "DS-10 §5.6 V1-P13 proposal payload"),
    "p13_approval_binding": (1467, 1495, "DS-10 §5.6 V1-P13 approval binding"),
    "p13_admission_operation": (1499, 1515, "DS-10 §5.6 V1-P13 admission operation"),
}


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / SPEC_RELATIVE).is_file():
            return parent
    raise FileNotFoundError(SPEC_RELATIVE)


def spec_lines(root: Path | None = None) -> tuple[list[str], str]:
    root = root or repo_root()
    raw = (root / SPEC_RELATIVE).read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    return text.split("\n"), hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_block(lines: list[str], open_line: int, close_line: int):
    if not lines[open_line - 1].startswith("```json"):
        raise ValueError(f"line {open_line} is not a ```json fence")
    if lines[close_line - 1].strip() != "```":
        raise ValueError(f"line {close_line} is not a closing fence")
    return json.loads("\n".join(lines[open_line:close_line - 1]))


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str]) -> int:
    root = repo_root()
    lines, digest = spec_lines(root)
    if digest != SPEC_LF_SHA256:
        print("specification differs from the registration baseline", file=sys.stderr)
        return 2
    out = root / "product" / "fixtures" / "ai" / "ds10"
    manifest = {
        "note": (
            "Fixtures are verbatim parses of fenced JSON blocks of the accepted DS-10 "
            "specification; synthetic public data only. Regenerate with spec_extract.py."
        ),
        "spec_path": SPEC_RELATIVE,
        "spec_blob_oid": SPEC_BLOB_OID,
        "spec_lf_sha256": SPEC_LF_SHA256,
        "blocks": {},
    }
    for name, (a, b, label) in BLOCKS.items():
        obj = extract_block(lines, a, b)
        text = dump(obj)
        if "--write" in argv:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{name}.json").write_bytes(text.encode("utf-8"))
        manifest["blocks"][name] = {
            "file": f"{name}.json",
            "spec_fence_lines": [a, b],
            "description": label,
        }
    if "--write" in argv:
        (out / "MANIFEST.json").write_bytes(dump(manifest).encode("utf-8"))
        print(f"wrote {len(BLOCKS)} fixtures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
