# Shared core fixtures (WP01)

Synthetic only. Every JSON file under `ds10/` and `pin01/` is a verbatim copy
of a fenced JSON block in `architecture/DS10_R1_MINIMUM_CONTRACT.md` or
`architecture/DS09_R1_MINIMUM_CONTRACT.md` at the registration baseline.
`manifest.json` lists the expected digests, the canonical vectors, the
embedded digest links and the V1-N29 negative `base` forms.

`product/tests/wp01/test_core_vectors.py` re-extracts the blocks from the
design documents, asserts each fixture file equals one of them exactly,
and recomputes every value with `prims.core`. It never trusts a stored digest.

| Path | Source |
|---|---|
| `ds10/catalog.json` | DS-10 §2.2 narrow catalog |
| `ds10/proposal.json` | DS-10 §2.5 proposal payload (groups `g1`, `g2`) |
| `ds10/cf01_group.json` | DS-10 §2.8 C-F01/C-F02 semantic-profile group (not digest-bound) |
| `ds10/historical_pin.json` | DS-10 §2.8 historical-pin fixture |
| `ds10/approval.json`, `admission_operation.json`, `receipt.json` | DS-10 §5.5 |
| `ds10/context.json`, `authority_metadata.json` | DS-10 §6.2 |
| `ds10/capture_request.json`, `capture_ack.json` | DS-09 §3.4 |
| `pin01/*` | DS-10 §5.6 V1-P13 positive vector |

These files are the approved shared core fixture. WP04 scientific
definition content is out of scope here.
