# Evidence — R1-L1-04-A01-RP02 (Bounded Validator Constraint Restoration)

**Status:** **HOLD — PROJECT CONTROL DECISION REQUIRED.**
**Authority:** R1-L1-04-A01-RP02, DSH Engineering, 2026-12-16 JST.
**Branch:** `integration/r1-l1` (local candidate only; remote branch not advanced).
**No independent acceptance or full WP02/WP03 equivalence is claimed.**

J-1 is repaired in the authorized file. J-2 and J-3 are restored in the authorized
`review.py` path, but actual WP02 still accepts the newly restored invalid cases
(NUL evidence text and a catalog relation without `evidence_status`). Exact
WP02/WP03 equivalence therefore requires the supplemental scope request in §7;
this candidate is retained locally as HOLD evidence.

## 1. Identities and starting state

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `70dd86b8cb911820d81aa55ef67e62b9d9c3fe07` (tree `7a8ce45fc49569ad74a78220ff3db57fc8bc2640`) |
| Authoritative Claim Blob | `599e8139a0fa4c8c6e93ac95831df491640ce86b` |
| Starting local and remote HEAD | `70a2d0acf3387decc7fb6b412535c5b3cf46db47` (tree `09b4ed5523d07897a6719ee02e5018f48e674b5f`) |
| RP01 implementation | `8178e6fce7fd82312f123fca0ab7118c67f925c3` |
| Original A01 HOLD candidate | `35e037ed681c3a1f1cc606faeb8bcb7b58938be2` |
| Governance-only main merge | `e2829687011fff2145d64ef788baacc3a3babc41` (parents `70a2d0a`, `70dd86b`; tree `bb423ac7f525648930b2a9140e27a2c56eb6638b`) |
| RP02 implementation | `0fcad9cf674122c57f2a385986f4777c7d1a5f18` (tree `b332cdcd47dc3a158232f05f25aa2ce0c50ce6cc`; parent `e282968`) |
| Remote `origin/integration/r1-l1` at handoff | `70a2d0acf3387decc7fb6b412535c5b3cf46db47` (not advanced) |
| Pinned `/7` | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Frozen interface | `wp01-i1/7` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

Verified before editing: clean worktree, exact local HEAD/tree, both remote refs
(`origin/integration/r1-l1 = 70a2d0a`, `origin/main = 70dd86b`) and claim blob.
The authorization parent main in the claim is `52c68b24...`; the latest
authoritative main `70dd86b` was merged normally (`--no-ff`) and changed only
`development/R1_IMPLEMENTATION_CLAIMS.json`; `git diff 70a2d0a e282968 -- product`
is empty. No source branch, main, Project or worktree was created/written.

## 2. Pre-repair reproduction on the exact RP01 candidate

Actual RP01 product bytes were used before any RP02 edit.

| Case | Observed before repair |
|---|---|
| J-1 cross-group proposal | WP02 `g2` blocked `GROUP_INDEPENDENCE` at `operations[0].subject`; shared adapter, WP03 validation and public edit returned `GROUP_INDEPENDENCE`; public approve and defer returned `GROUP_SEMANTIC` at `operations[0].subject`. No writes on refusal. |
| J-2 direct WP02 NUL reason/derivation | WP02 committed proposal `valid`, codes `[]`; shared adapter `valid`; public approve succeeded; admission then failed `STORE_CONSTRAINT` (`CHECK`). |
| J-2 WP03 edit label 4001 | Public edit succeeded (`proposal_revision: 2`); approval succeeded; admission failed `STORE_CONSTRAINT`. |
| J-2 direct WP02 text > 4000 | WP02 raw response was rejected at the wire limit: `request_consumed`/`rejected`, `RESP_STRUCTURE`, no proposal. (The wire string limit is 4000 code points; edits do not pass through that wire step.) |
| J-2 label NUL | WP02 committed `valid`; HOLD/RP01 WP03 accepted it. This pre-dates RP01 (HOLD used `require_text`, which does not reject NUL). |
| J-3 legal catalog relation without `evidence_status` | Catalog installation succeeded; WP02 committed `valid`, codes `[]`; shared adapter `valid`; public approve, defer and edit each raised raw `KeyError` at `review.py`'s `qualifiers["evidence_status"]` normalization, with no writes. |

## 3. Authorized implementation

Production change is exactly `product/prims/service/review.py`
(`51` insertions / `9` deletions in implementation commit `0fcad9c`).
Test-only additions are under `product/tests/integration/`. No WP02 production,
shared validator, `admission.py`, `receipts.py`, `intervals.py`, `core/values.py`,
Catalog Engine, schema, kernel, authority, facade, CLI/UI, source branch or main
was edited.

### J-1 — cross-group diagnostic context

Added one narrow private `_sibling_temp_ids(payload, group_key)` collector and
used it for both `decide_group` (approve and defer) and `edit_group`, deriving
exact sibling create-object temp IDs from the current persisted proposal
snapshot. Existing case-sensitive group-local resolution and authority checks
are unchanged.

Post-repair public behavior for the same cross-group proposal:

- WP02 persisted: `GROUP_INDEPENDENCE` at `operations[0].subject`.
- Shared adapter and WP03 validation: `GROUP_INDEPENDENCE` at `operations[0].subject`.
- Public approve, defer and edit: each `PrimsError` `GROUP_INDEPENDENCE` at
  `operations[0].subject`, with no table writes.

The former public-path matrix skip was removed. The 19-case differential matrix
now runs public approve, defer and edit for every case (57 public refusal paths),
asserts the exact primary `(code, path)` for each, and asserts unchanged
`proposal_revision`, `group_state`, `group_decision`, `approval` and
`group_admission` counts.

**Admission caller inspection:** `product/prims/service/admission.py:355` also
calls `review.validate_group_content(...)` without `other_temp_ids`. No edit was
made (unauthorized path). A valid persisted group cannot depend on a sibling temp
ID: WP02 would have marked any such reference `GROUP_INDEPENDENCE`/blocked, and
admission checks `validation_status != "valid"` before that call. Therefore the
omission is a latent structural inconsistency, not an observable required repair
for legal public states. It is reported rather than silently masked.

### J-2 — restored text and evidence constraints

After the shared WP02 validation and OD-2 gate, but before normalization, a
narrow private `_validate_l1_restored_constraints(group, catalog)` restores the
original HOLD mechanisms:

- `require_text(op["label"], "label", code="GROUP_SEMANTIC")` for create labels;
  refusal is `GROUP_SEMANTIC` at `operations[i].label`.
- `values.validate_field_evidence(entry, ...)` for every operation field-evidence
  entry; refusal is `GROUP_SEMANTIC` at `operations[i].field_evidence`.

Existing text semantics (4000-code-point limit, NUL rejection in evidence text,
and existing legal Unicode handling) are reused; no new text rule, truncation,
normalization, defaulting or evidence rewriting was introduced. Checks run per
operation in operation order, with label/evidence-status compatibility before
field-evidence text checks, matching the HOLD per-operation ordering while
retaining the shared WP02 primary classification for faults WP02 detects.

Verified behavior:

- Exact 4000-code-point Unicode (CJK `测`) label, evidence reason and evidence
  derivation are accepted. A direct WP02 proposal containing all three at 4000
  commits valid, approves, admits, and the public record view returns the exact
  label/evidence text. The 4000-label/4000-reason/4000-derivation case is also
  exercised by WP03 edit and preserves exact payload text.
- 4001-code-point label edit is refused `GROUP_SEMANTIC` at
  `operations[0].label`; 4001 reason/derivation edits are refused at
  `operations[0].field_evidence`. Each refusal leaves proposal revision 1 with no
  approval/decision/write. Direct WP02 4001 responses are rejected earlier at the
  wire limit (`RESP_STRUCTURE`, no proposal) for all three fields.
- Direct WP02 proposals with NUL in evidence reason or derivation commit `valid`
  with codes `[]`; the restored WP03 public approve, defer and edit all raise
  `GROUP_SEMANTIC` at `operations[0].field_evidence`. No table writes occur and
  the persisted NUL-bearing evidence is unchanged (no truncation/substitution).
- **Pre-existing label NUL:** after restoration, `require_text` still accepts a
  label containing NUL, exactly as on HOLD; a direct WP02 proposal with label
  NUL is valid and WP03 validation accepts it. This is documented as pre-existing
  admission-only behavior, not an RP01/RP02 regression and not claimed fixed.
  No incidental natural improvement was introduced.

### J-3 — typed refusal for missing `evidence_status` declaration

The restored constraint helper checks, before normalization, that the installed
relation catalog type declares `evidence_status` and that the wire relation
carries it. An incompatible relation is refused with `GROUP_SEMANTIC` at
`operations[i].qualifiers`. No `KeyError` catch, no synthesized/defaulted status,
and no change to catalog installation was added.

Verified behavior:

- Installation of the synthetic catalog relation without `evidence_status` still
  succeeds (legal installation preserved).
- WP02 commits the group `valid` with codes `[]`; the shared adapter also returns
  `valid`.
- Public approve, defer and edit each now raise `PrimsError` `GROUP_SEMANTIC` at
  `operations[1].qualifiers` (no raw `KeyError`), with no table writes and with
  no evidence_status added to the persisted group/qualifiers.

## 4. Retained RP01/VA behavior

All prior integration and WP03 controls pass unchanged, including VA-01 exact
`Tmp-M` creation/reference/admission/receipt, VA-02 same/distinct assertion
anchor and trusted/derived evidence, VA-03 operation-anchor classification,
VA-04 exact shared diagnostics/primary order, interval `interval_checks_unavailable`,
valid siblings/all-blocked settlement, F-1 conservative diagnostic inheritance,
digest/pins/base, acknowledgment, authority revocation, rollback/retry, replay
and duplicate refusal. Frozen schema/interface/receipt identity tests pass.
Historical evidence files were not modified.

## 5. Test inventory and results

Executed on the exact RP02 implementation tree (`0fcad9c`, tree `b332cdc...`) on
2026-12-16 JST with fresh synthetic stores/lab roots:

| Check | Result |
|---|---|
| WP01 | **556 PASS** |
| WP02 | **483 PASS** |
| WP03 | **20 PASS** |
| Governance | **55 PASS** |
| Integration | **21 PASS** (16 prior + 5 new) |
| `scripts/context.py validate` | **OK: 30 requirements, 12 decisions, 19 tasks** (structural only) |
| `DS-12 --phase final_r1_plan` | exit 0, `accepted`, no holds |
| `R1-I01` / `R1-I02` | exit 0, no holds (authorization not assessed) |
| Explicit hard-link alias refusal test | **PASS** on this host volume |
| CLI demonstration | **DEMO_OK**, exit 0; Tk **NOT_RUN** |
| Frozen interface/schema/receipt identity | **PASS** in integration suite |

All **1130** prior test IDs are preserved (556 WP01, 483 WP02, 20 WP03, 55
governance, 16 integration). Five new integration tests were added; no prior ID
was removed, renamed or weakened; no prior expected value was relaxed. The
existing 19-case differential matrix test was strengthened in place with public
approve/defer/edit checks for every case, including the previously skipped
cross-group row.

New integration tests:

1. `test_j1_cross_group_temp_context_is_consistent_for_public_paths`
2. `test_j2_edit_label_and_evidence_text_boundaries`
3. `test_j2_direct_wp02_text_boundaries_and_unicode_preservation`
4. `test_j2_nul_evidence_restored_and_residual_wp02_validity`
5. `test_j3_catalog_without_evidence_status_is_typed_refusal`

R01 reviewer's 53-case and 3348-mutation sweep scripts were not present in the
repository/workspace; they were not claimed as rerun. Coverage actually executed
is the 19-case real WP02/shared/WP03 differential matrix (57 public refusal paths
plus shared diagnostics), the five focused new tests, and all prior suites.

## 6. CLI demonstration and identities

Fresh-root command (repository root):

```powershell
$env:PYTHONPATH = "product"
python -X utf8 product/tests/integration/demo_l1.py --dev-root C:\Temp\prims-rp02-demo-<unique>
```

Manual eight-stage walkthrough remains available with `--manual`. Automated run
printed `DEMO_OK`, exit 0; receipt/source links and source-linked query were
present. **Tk: NOT_RUN** (headless session; no Tk mode claimed). The hard-link
test is a local-volume result only.

## 7. Residual WP02/WP03 discrepancy and supplemental authorization request

Restoring WP03 only does **not** establish WP02/WP03 equivalence for J-2/J-3.
The actual remaining discrepancies are:

| Restored control | Actual WP02 | Shared adapter | Restored WP03 |
|---|---|---|---|
| Evidence NUL in reason/derivation | proposal committed `valid`, codes `[]` | `valid` | public approve/defer/edit `GROUP_SEMANTIC` at `operations[0].field_evidence` |
| Relation catalog lacks `evidence_status` | proposal committed `valid`, codes `[]` (legal catalog install) | `valid` | public approve/defer/edit `GROUP_SEMANTIC` at `operations[1].qualifiers` |
| Direct raw text > 4000 code points | wire rejection `RESP_STRUCTURE` before group validation | n/a (no valid proposal) | WP03 edit `GROUP_SEMANTIC` at `operations[i].label`/`field_evidence` |
| Label NUL | proposal committed `valid` | `valid` | WP03 accepts, matching HOLD; admission-only pre-existing gap |

The NUL-evidence and missing-`evidence_status` rows are actual WP02-valid
states versus restored WP03 refusals; exact VA-04/joint-gate equivalence cannot
be achieved within the authorized `review.py`-only production scope because WP02
still accepts them.

**Smallest supplemental authorization requested:** permit WP02-side enforcement
of the same existing constraints so the shared WP02 validation and restored WP03
classification agree, minimally:

- allow `product/prims/ai/groups.py` (WP02 pure group validation) and
  `product/tests/wp02/` (plus any necessary WP02 test support) to enforce the
  existing label/evidence text semantics (the 4000-code-point and NUL rules) and
  require a relation's `evidence_status` declaration/presence with canonical
  `operations[i].label`, `operations[i].field_evidence` and
  `operations[i].qualifiers` locators; or
- if WP02 purity/import constraints make that impractical, authorize the narrow
  existing WP02 service validation adapter (`product/prims/service/request.py`)
  plus WP02 tests to apply the same checks before persistence.

No change to frozen `core/values.py`, Catalog Engine, schema, kernel, authority,
shared port interface or legal catalog installation is requested. This is a
scope request only; no supplemental edit was made. The raw-wire >4000 stage
difference (WP02 rejects at `RESP_STRUCTURE`, WP03 edits at group level) is
noted separately; direct WP02 cannot persist such a proposal.

## 8. Disposition and preserved obligations

**Disposition: HOLD — PROJECT CONTROL DECISION REQUIRED.** The authorized J-1/J-2/J-3
WP03 repairs are implemented and all implementer regressions/demos pass, but the
J-2 NUL-evidence and J-3 WP02-valid/WP03-refusal residuals require the
supplemental scope above for exact joint-gate equivalence. No remote advance was
made; local implementation and this evidence are retained. F-6, JOINT-01 and
JOINT-02 remain open until joint acceptance. Retain WP02 F-1–F-5, WP03 F-2–F-5,
R01 O-1 Foundation disposition, O-2 secondary-anchor reporting and O-3 duplicate
helper, all R01/RP02/VA tests and historical evidence. No automatic RP03, `/8`,
I-2, provider/real data, new dependency, spending, CLI/UI change or release.
