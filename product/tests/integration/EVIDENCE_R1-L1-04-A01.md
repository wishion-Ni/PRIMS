# Evidence — R1-L1-04-A01 (Bounded L1 Joint Integration and End-to-End Validation)

**Status:** local integration candidate; **HOLD** — F-6 evidence and validator diagnostic equivalence require resolution before final joint PASS/publication.
**Authority:** R1-L1-04-A01, sole DSH Engineering L1 integration writer, 2026-12-16 JST.
**Branch:** `integration/r1-l1` (local candidate only; remote branch not advanced).
**Successful disposition not claimed:** the required joint gate is not closed.

## 1. Identities and starting state

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `382eb1af4ed213088ef59d6a2499a892fedd1d90` |
| Claim Blob | `92c7b2c0b7dd8addd5aeef691c98cae53bf24885` |
| Frozen /7 and starting integration HEAD | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Accepted WP02 | `af600a30abe423804a2d08c30d515b1564c6f7df` (tree `7d220a22c8018a3fdda69070915755ec20885bb9`) |
| Accepted WP03 | `5ca94154e228b90920ac36d1118a9d86d89294da` (tree `197f0c84339ebde17cc1e4efc8f592e3f96dd2e4`) |
| Merge exact accepted WP02 | `8425b220918eb82236d16fb3d0e8ee0fcc625c37` (parents `0dcf830`, `af600a3`; tree `7d220a22c8018a3fdda69070915755ec20885bb9`) |
| Merge exact accepted WP03 | `35e7aa835f57f758859d8a1c113ada3005cb1d54` (parents `8425b22`, `5ca9415`; tree `024536f054cde23924f1ce60a8ddbd3be3e51028`) |
| Merge current authoritative main | `598ba87b7e95769e2a8c8e5f452f7b0535883783` (parents `35e7aa8`, `382eb1a`; tree `84043be1072d89c0650dbf13e5ceb5eacc5eb375`) |
| Joint integration tests/fixtures/demo commit | `dcab5f15a4a7bc448d1198e9fa9510d809e55ea8` (tree `28bbebfb4fe388d3dc13bd977fde14fcecc36db2`) |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |
| Frozen interface | `wp01-i1/7` |

The workspace was verified clean and the remote identities were checked before
integration. Local `integration/r1-l1` was fast-forwarded from its stale local
position to the exact `/7` starting HEAD `0dcf830` before the controlled merges.
No source branch, main or remote branch was written.

## 2. Controlled integration and product-union verification

Normal explicit merges (`--no-ff --no-edit`) were performed in the required order:

1. exact WP02 `af600a30`;
2. exact WP03 `5ca94154`;
3. current authoritative main `382eb1af` (governance only; no product changes).

Only `development/R1_IMPLEMENTATION_CLAIMS.json` changed in the main merge. Final
claim bytes equal authoritative main (`92c7b2c0b7dd8addd5aeef691c98cae53bf24885`).
The complete product union was verified against the `/7` base plus the exact accepted
WP02 and WP03 product deltas:

- WP02 product changes: exactly the 10 paths in the accepted claim, including the
  one-time accepted WP01 test assertion exception
  `product/tests/wp01/test_capture_unicode.py`;
- WP03 product changes: exactly the 10 paths in the accepted claim;
- WP02/WP03 product-path overlap: empty;
- accepted product bytes: **0 missing, 0 extra, 0 altered**;
- allowed new integration-only paths are exclusively under
  `product/tests/integration/` and `product/fixtures/integration/`.

No accepted product byte was edited by the integration work.

## 3. Validator equivalence and the F-6 gate

The differential tests use identical synthetic inputs and actual WP02/WP03
implementations: WP02 validates and persists through the public facade; WP03
validates the identical persisted group, context, catalog, source and candidate
snapshot through `prims.service.review.validate_group_content`; WP03 also presents
the result through `open_review`/`edit_group`. The installed DS-10 catalog (and the
test-only integration catalog for interval shapes) is used; synthetic pins are
exactly authorized candidate pairs.

Finite-vector observations (not a universal equivalence claim):

| Case | WP02 persisted/validation result | WP03 validator result |
|---|---|---|
| Valid measure group | `valid`, no codes | accepted |
| Blocked fabricated anchor | `GROUP_ANCHOR`, `operations[0].anchor` | `GROUP_ANCHOR`, `operations.0` |
| Pending edge | `GROUP_SEMANTIC`, `operations[1].qualifiers` | `GROUP_SEMANTIC`, `pending_not_supported` |
| Missing catalog type | `GROUP_SEMANTIC`, `operations[0].type` | `GROUP_SEMANTIC`, `type` |
| Unknown attribute | `GROUP_SEMANTIC`, `operations[0].attributes` | `GROUP_SEMANTIC`, `attributes` |
| Missing evidence | `GROUP_SEMANTIC`, `operations[0].field_evidence` | `GROUP_SEMANTIC`, `operations.0` |
| Undisclosed pin | `GROUP_REF_UNAVAILABLE`, `operations[1].object` | `GROUP_REF_UNAVAILABLE`, `operations.1` |
| Duplicate temp ID | `GROUP_TEMP_DUPLICATE`, `operations[3].temp_id` | `GROUP_TEMP_DUPLICATE`, `operations` |
| Missing operation anchor | `GROUP_ANCHOR`, `operations[0].anchor` | **`GROUP_SEMANTIC`, `operations.0`** |
| Interval / actual-use | `GROUP_SEMANTIC`, `interval_checks_unavailable` | `GROUP_SEMANTIC`, `interval_checks_unavailable` (exact match) |
| Review duplicate content | valid + `GROUP_DUPLICATE_CANDIDATE` at `group` | content accepted; review code preserved/presented and acknowledgment enforced |
| Valid unresolved mention | persisted and presented exactly | exact `open_review` presentation; invalid unresolved is WP02 `rejected/RESP_SCHEMA`, no proposal |

Verified common behavior:

- Valid/blocked/review classifications: valid groups remain reviewable; blocked
  groups remain blocked and non-approvable; review-only groups retain acknowledgments;
- Group digest, pins and base: WP02 persisted values equal the shared
  `prims.core.bindings.group_digest` recomputation and WP03 `open_review` values;
- Source anchors and field evidence: operation/evidence anchors match the pinned
  source text and WP03 source-linked admission receipts;
- Unresolved mentions: exact persisted payload presentation and anchor/candidate
  validation;
- Review acknowledgments: empty acknowledgment refused with `APPR_DIGEST_MISMATCH`;
  correct fresh acknowledgment lawful; summary-only edits preserve review codes and
  require a fresh acknowledgment; proposal-wide invalidation/terminal/sibling behavior
  remains intact;
- Interval/actual-use and pending/missing-catalog rules fail closed; interval /
  actual-use locator is exactly `interval_checks_unavailable`;
- Diagnostic inheritance: summary-only edit of an actual WP02 review-coded group
  preserves `GROUP_DUPLICATE_CANDIDATE`; material edit of a diagnosed group fails
  closed with `GROUP_SEMANTIC`/`diagnostic_revalidation_unavailable`; clean sibling
  edits remain lawful. Summary-only edits of actual WP02 blocked groups whose content
  fails the bounded WP03 validator fail closed and never promote.

**Intentional conservative WP03 restrictions (not semantic incompatibilities):**
material edits of groups carrying stored diagnostics are rejected because the
current partial WP03 validator is not equivalent revalidation; WP03 also does not
recompute advisory duplicate-content warnings on edit.

**Genuine validator-equivalence findings requiring resolution (not implemented under
this claim):**

1. **Missing-anchor code mismatch.** WP02 classifies a missing operation anchor as
   `GROUP_ANCHOR` (`operations[0].anchor`); WP03 currently returns `GROUP_SEMANTIC`
   (`operations.0`) because the anchor is part of the required shape check before the
   explicit anchor check. Minimal production change request (separate authority):
   in `product/prims/service/review.py::validate_group_content`, treat a missing
   operation `anchor` as `GROUP_ANCHOR` at the operation locator (e.g., make anchor
   an optional shape key and explicitly raise `GROUP_ANCHOR` when absent), matching
   WP02 `_operation_anchor`.
2. **Diagnostic path format/granularity is not equivalent** for the blocked matrix
   (WP02 finite locators such as `operations[0].anchor` versus WP03 coarser or
   alternate locators such as `operations.0`/`pending_not_supported`). The exact
   resolution must be established with the original F-6 finding; the preferred
   minimal change is a shared/equivalently mapped WP02/WP03 group validator or
   explicit path-mapping contract, not a silent tolerance. This needs separate
   authority; no production or shared change was made here.

**F-6 status:** the original WP02-R01 F-6 finding text was not available in the
authoritative repository records or Project Control handoff available to this
session. The active claim states that its exact meaning and required resolution
remain unavailable and that missing F-6 prevents final PASS/publication while not
blocking local merge/unaffected verification. F-6 is therefore **open/pending**,
and its exact resolution is not fabricated here.

## 4. Actual end-to-end lifecycle evidence

Using actual DEV stores and the public facade (with only the existing WP02 test-kit
route/`ai_egress` seeding seam and deterministic in-process `dev_fixture` transport):

- **Actual WP02 proposal → WP03 review → admission → query.** A WP02-produced
  proposal containing valid `g1`, blocked `g2` (fabricated anchor), duplicate-content
  `g3` (actual WP02 review code `GROUP_DUPLICATE_CANDIDATE` at `group`) and an
  unresolved mention was committed as `proposal_committed`/`partially_blocked`.
  `open_review` showed `g1` pending_review, `g2` blocked, `g3` pending_review with
  the review code, exact source pin and unresolved mention. Blocked approval failed
  `GROUP_ANCHOR`; empty acknowledgment for `g3` failed `APPR_DIGEST_MISMATCH`;
  correct acknowledgment approved; `g1` admission produced one record, two
  relations, exact field evidence and operation anchors; `get_record`/`get_relation`
  returned source-linked evidence. Replay returned the same receipt with no new
  effects; a second admission operation returned `ADM_GROUP_ALREADY_ADMITTED` with no
  write. A summary-only edit of `g3` preserved its review code, invalidated one
  approval, kept `g1` terminal admitted, and required a fresh acknowledgment at
  revision 2; admission of revision-2 `g3` produced a distinct record identity.
- **Stale context.** Correcting the source after request preparation caused
  `request_proposal` to commit `not_sent/REQ_CONTEXT_STALE` and raise
  `REQ_CONTEXT_STALE`; the fixture was never called and no proposal was written.
- **Authority revocation.** Revoking the approver's current `review` grant caused
  admission by a separately authorized admitter to fail `AUTH_NOT_FOUND_OR_DENIED`
  with no admission effect; re-granting enabled admission. Revoking the admitter's
  `admit` grant denied both new admission and replay; re-granting enabled lawful
  replay of the original receipt.
- **Rollback/retry.** Injected late failure after effect assembly raised and rolled
  back records, relations, evidence, anchors, admission and operation/receipt rows;
  the approval stayed active and retry succeeded with no duplicate effects.
- **Reject/reopen on actual WP02 proposal.** Rejecting a review-coded group locked
  it (`GROUP_REJECTED_LOCKED` on edit), preserved a sibling approval, created a fresh
  generation on reopen while preserving the review code, and required a fresh
  acknowledgment for re-approval.
- **No duplicate effects/replay** are verified by table-count assertions and receipt
  equality.

## 5. Runnable developer demonstration

Test-only CLI harness: `product/tests/integration/demo_l1.py` (no production UI
redesign/packaging). It creates a fresh actual DEV store, installs the DS-10
synthetic catalog, creates synthetic candidates, captures the synthetic note, seeds
the existing DEV fixture route/authority seam, dispatches a deterministic synthetic
response, validates the actual WP02 proposal, presents the WP03 review batch,
demonstrates refusal of empty acknowledgment, approves with acknowledgment, admits
transactionally, and performs source-linked record/relation reads. The tested
automated run prints `DEMO_OK` and exits 0.

Exact launch instructions (from the repository root; use a fresh DEV root each run):

```powershell
$env:PYTHONPATH = "product"
python -X utf8 product/tests/integration/demo_l1.py --dev-root C:\Temp\prims-l1-demo-<unique>
```

Manual synthetic demonstration sequence (same harness, pauses between the eight
stages; press Enter after each):

```powershell
$env:PYTHONPATH = "product"
python -X utf8 product/tests/integration/demo_l1.py --dev-root C:\Temp\prims-l1-demo-<unique> --manual
```

Stages: (1) genesis/candidates → (2) capture → (3) context/request →
(4) deterministic dispatch/raw response → (5) actual WP02 validation/proposal →
(6) WP03 presentation and acknowledgment (including refused empty ack) →
(7) transactional admission → (8) source-linked query.

**Tk:** NOT_RUN — this headless session has no displayed Tk desktop; the tested CLI
equivalent above is the provided demonstration. No production GUI capability is
claimed.

## 6. Combined regression inventory and results

Executed on 2026-12-16 JST against the local integration candidate with fresh
synthetic stores/lab roots:

| Check | Result |
|---|---|
| WP01 baseline | **556 PASS** |
| WP02 baseline | **475 PASS** |
| WP03 baseline | **20 PASS** |
| Governance baseline | **55 PASS** |
| New integration tests | **13 PASS** |
| `scripts/context.py validate` | **OK: 30 requirements, 12 decisions, 19 tasks** (structural only) |
| `scripts/context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |
| `scripts/context.py check R1-I01` / `R1-I02` | exit 0, no holds |
| Actual hard-link alias-refusal test | **executed and PASS** on this host volume |

All **1106** pre-existing test entries are preserved (556 + 475 + 20 + 55), plus
**13** new integration tests. Hard-link status is a local-volume result only; no
cross-volume portability claim. Context validation is structural, not acceptance.

## 7. Changed paths, limitations and disposition

Integration commit `dcab5f15a4a7bc448d1198e9fa9510d809e55ea8` added only:

- `product/fixtures/integration/README.md`
- `product/fixtures/integration/catalog_l1_integration.json`
- `product/fixtures/integration/synthetic_note.json`
- `product/tests/integration/__init__.py`
- `product/tests/integration/demo_l1.py`
- `product/tests/integration/support.py`
- `product/tests/integration/test_demo_harness.py`
- `product/tests/integration/test_l1_end_to_end.py`
- `product/tests/integration/test_validator_equivalence.py`

The evidence file is added by the subsequent evidence commit. No production,
shared-interface, schema, source-branch or main file was edited.

**HOLD reasons:** the original F-6 finding could not be obtained/established; and
the finite differential matrix found a genuine missing-anchor classification mismatch
plus non-equivalent blocked-diagnostic paths. The exact minimal production/shared
validation change request is recorded in §3 and requires separate authority. No
universal validator equivalence is claimed from finite vectors.

**Publication:** the local `integration/r1-l1` candidate remains local; the remote
`integration/r1-l1` branch was deliberately **not** advanced (remote stays at
`0dcf830`) and main remains `382eb1af`. This is a HOLD evidence handoff, not
authorization for WP02/WP03 combined acceptance, I-2, provider/real data, L2 or
release. Preserve WP02 F-1–F-5, WP03 F-2–F-5 and all prior deferred obligations.

**Disposition: HOLD — local candidate and evidence preserved; F-6 and validator
diagnostic equivalence resolution required before final joint PASS/publication.**
