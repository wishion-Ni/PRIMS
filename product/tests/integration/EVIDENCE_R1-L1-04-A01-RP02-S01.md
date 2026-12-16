# Evidence — R1-L1-04-A01-RP02-S01 (Shared Validator Constraint Completion)

**Status:** **READY FOR TARGETED INDEPENDENT L1 JOINT RE-REVIEW — R1-L1-04-R02 (COMBINED RP02 + S01).**
**Authority:** R1-L1-04-A01-RP02-S01, DSH Engineering, 2026-12-16 JST.
**Branch:** `integration/r1-l1` (combined RP02 + S01 local candidate, published as a normal non-force descendant of the RP01 remote tip).
**No Owner L1 acceptance is claimed:** F-6 and JOINT-01 are technically resolved and await formal joint closure; JOINT-02 remains open until independent review.

## 1. Identities

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `7a59d923666a8b255d87166360bbc9fc7d7c5879` (tree `0247a82555192dfc317b865a5ca6cdb3fbec8838`) |
| Authoritative Claim Blob | `484236c8728cecf715a9a720e7310412638f4666` |
| Starting local RP02 evidence tip | `5d22bb2f016d36d573b4635ec69ddb124bebb356` (tree `0fa8794f307e50e2ab5383e6fd8bffbd59917191`) |
| Retained RP02 implementation | `0fcad9cf674122c57f2a385986f4777c7d1a5f18` (tree `b332cdcd47dc3a158232f05f25aa2ce0c50ce6cc`) |
| Previous governance-only merge | `e2829687011fff2145d64ef788baacc3a3babc41` |
| S01 governance-only main merge | `1af6807f7f68e746c083811fef82a556790ce7c4` (parents `5d22bb2`, `7a59d92`; tree `380219b9972ab4d14b0adf0e7f21cbef9ffd44df`) |
| S01 implementation | `026bbb24379cfa5aa9aed18670b6a999fb009c17` (tree `9ef3a6488ffd9311a2defb209611be239a88e6f6`; parent `1af6807`) |
| Expected remote integration tip | `70a2d0acf3387decc7fb6b412535c5b3cf46db47` (tree `09b4ed5523d07897a6719ee02e5018f48e674b5f`) |
| Pinned `/7` | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Frozen interface | `wp01-i1/7` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

Verified before editing: clean worktree, exact local starting HEAD/tree, preserved RP01/RP02 ancestry, remote
`origin/integration/r1-l1 = 70a2d0a` and `origin/main = 7a59d92`, and claim blob. The governance-only
merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`; `git diff 5d22bb2 1af6807 -- product` is empty.
No reset, rebase, force, new Project/worktree, main write or source-branch write was used.

## 2. Pre-S01 reproduction on the exact RP02 HOLD candidate

Actual WP02 and WP03 public paths were exercised before S01 edits:

| Case | Observed on RP02 candidate |
|---|---|
| J-2 NUL evidence reason/derivation | WP02 committed proposal `valid`, codes `[]`; shared adapter `valid`; WP03 public approve/defer/edit refused `GROUP_SEMANTIC` at `operations[0].field_evidence`. |
| J-2A label NUL | WP02 committed proposal `valid`, codes `[]`; shared adapter `valid`; WP03 public approve succeeded and public edit succeeded (`proposal_revision: 2`). This was the pre-existing HOLD admission-only defect. |
| J-3 relation catalog without `evidence_status` | Legal catalog installation succeeded; WP02 committed proposal `valid`, codes `[]`; shared adapter `valid`; WP03 public approve/defer/edit refused `GROUP_SEMANTIC` at `operations[1].qualifiers`. |

## 3. S01 implementation

S01 production change is exactly:

- `product/prims/ai/groups.py` (`+17/−1`): pure shared text/evidence predicates.
- `product/prims/service/request.py` (`+2`): only `CatalogEnginePort.check_relation()`.

`product/prims/service/review.py` was not changed by S01; the completed RP02 J-1 repair and WP03
defensive constraints remain intact. Other production paths, including ports/pipeline/l1_validation/
wire/envelope limits, admission, receipts, intervals, frozen `core/text.py`/`core/values.py`, Catalog
Engine, schema, kernel, authority, facade and CLI/UI were not modified.

### J-2 — shared text and evidence completion

`groups.py` now uses the existing pure `V1_LIMITS.string_code_points` (4000) and a local pure scalar/NUL
predicate (`_field_text_ok`) at the existing predicate points:

- **Labels:** the existing empty/whitespace `empty_label` predicate is preserved; nonblank labels that
  exceed 4000 code points, contain NUL, or are non-scalar now add `GROUP_SEMANTIC` at
  `operations[i].label` with detail `label_text_field`.
- **Evidence reason/derivation:** the existing nonblank/type check is preserved; values that exceed
  4000 code points, contain NUL, or are non-scalar now add `GROUP_SEMANTIC` at
  `operations[i].field_evidence` with detail `evidence_text_field`.
- Pure dependency boundaries are retained: only the existing relative pure `.limits` constant is
  imported; no `core`, `store`, `service`, `catalog` or new external import was introduced. No
  truncation, normalization, substitution or evidence rewriting occurs. Legal CJK/Unicode text and
  exact evidence content are preserved.

Stage behavior is intentionally distinct and verified:

- A 4001-code-point direct raw response remains `RESP_STRUCTURE` at the existing wire limit, with no
  proposal.
- A WP03 edit exceeding 4000 code points is refused `GROUP_SEMANTIC` without a write.
- A direct WP02 proposal carrying NUL in evidence reason/derivation is now a WP02 group block
  (`GROUP_SEMANTIC` at `operations[i].field_evidence`), matching shared and WP03 classification.
- Non-scalar text is rejected by the shared group predicate; wire/canonical edit stages retain their
  existing earlier `CANON_SURROGATE` refusal rather than being forced into a group-stage error.

### J-2A — label NUL

The shared label predicate now rejects NUL at `operations[i].label` with `GROUP_SEMANTIC` before
approval or admission preparation. This is documented separately as the Owner-authorized repair of
the pre-existing HOLD defect; it is not an RP01 regression. Frozen `require_text()` and source-capture
semantics were not changed. Valid CJK/Unicode labels remain accepted and exact.

### J-3 — shared relation compatibility

`CatalogEnginePort.check_relation()` now appends the existing safe
`Problem("GROUP_SEMANTIC", "qualifiers", "qualifier_missing")` when the applicable relation catalog
profile lacks the `evidence_status` declaration. The existing supplied-qualifier validation remains in
place. Existing checks and deterministic ordering are preserved; the new check is appended after the
existing relation checks. It uses the existing Problem mapping to the structural locator
`operations[i].qualifiers`, never synthesizes/defaults an evidence status, does not catch arbitrary
exceptions, and does not change legal catalog installation. Both WP02 and WP03 shared validation now
recognize the incompatibility.

Post-S01 verified behavior:

| Case | WP02 | Shared | WP03 public approve/defer/edit |
|---|---|---|---|
| Evidence NUL reason/derivation with valid sibling | g2 blocked `GROUP_SEMANTIC` `operations[0].field_evidence` | same | same, no writes |
| Label NUL with valid sibling | g2 blocked `GROUP_SEMANTIC` `operations[0].label` | same | same, no writes |
| Clean edit to label NUL | N/A | rejected | `GROUP_SEMANTIC` `operations[0].label`, no write |
| Catalog missing `evidence_status` (declaration absent, supplied absent) | g2 blocked `GROUP_SEMANTIC` `operations[1].qualifiers` | same | same, no writes |
| Catalog missing declaration, supplied present | blocked `GROUP_SEMANTIC` `operations[1].qualifiers` | same | shared path |
| Normal catalog, supplied `evidence_status` missing | blocked `GROUP_SEMANTIC` `operations[1].qualifiers` | same | shared path |
| Label/reason/derivation 4000 CJK | accepted, exact text retained through record/admission | valid | accepts edit; exact payload/record text |
| Label/reason/derivation 4001 edit | N/A | rejected | `GROUP_SEMANTIC` at `operations[i].label` / `field_evidence`, no write |
| Label/reason/derivation 4001 direct raw | wire `RESP_STRUCTURE`, no proposal | N/A | N/A |

## 4. Mixed valid/blocked and all-blocked settlement

Actual mixed proposals and all-blocked responses were exercised for each new blocking family
(J-2 reason NUL, J-2 derivation NUL, J-2A label NUL, J-3 catalog-missing evidence_status):

- Mixed valid sibling + invalid group: WP02 commits `proposal_committed`/`partially_blocked`; the invalid
  group persists its exact block diagnostic; the valid sibling remains `pending_review`, is approved,
  admitted, and produces the exact receipt schema, source links, one record and the expected relation
  count (2 normal-catalog / 1 custom-catalog sibling). The invalid group has no admission row, and its
  persisted diagnostics and blocked state remain unchanged after valid-sibling admission.
- All-blocked response: settles `held_persisted`/`all_blocked`, with `NO_REVIEWABLE_GROUP`, no proposal,
  no `group_admission`/operation-anchor/relation scientific effects, durable request raw bytes and
  held-response bytes, and a durable held outcome (`held_id` present). Candidate records remain the
  two pre-existing synthetic candidate records.
- No otherwise-unreachable persisted state was manufactured: mixed proposals and blocked groups are
  produced by the actual WP02 public path; WP03 public review/approve/defer/edit are exercised on the
  resulting reachable groups. WP03 edit-only 4001/NUL controls use a reachable clean proposal.

## 5. Retained completed behavior

J-1 is retained: `_sibling_temp_ids()` reconstructs sibling temp IDs from the persisted snapshot for
approve, defer and edit; the strengthened 19-case matrix and its **57 public refusal paths** still pass.
The admission caller still omits sibling temp IDs and was not edited; a cross-group-invalid group
cannot reach admission as a lawful valid approved group, so the reported legal-state reachability
argument remains verified.

VA-01 through VA-04, CF01 raw fixture behavior, interval `interval_checks_unavailable`, valid
sibling/all-blocked settlement, F-1 conservative material-edit refusal, approval/acknowledgment,
authority-before-content, pinned/base/digest identity, rollback/retry/replay/duplicate prevention,
receipt/source links, frozen schema/interface and historical receipt digest controls all remain
passing. Original RP02 HOLD evidence and all historical evidence files were not rewritten.

## 6. Regression inventory

Executed on exact implementation tree `026bbb2` (tree `9ef3a648...`) on 2026-12-16 JST with fresh
synthetic stores/lab roots:

| Suite | Result |
|---|---:|
| WP01 | **556 PASS** |
| WP02 | **487 PASS** (483 prior + 4 new) |
| WP03 | **20 PASS** |
| Governance | **55 PASS** |
| Integration | **25 PASS** (21 prior + 4 new) |
| Total | **1143 PASS** |

All **1135** prior test IDs are preserved. Eight new tests were added:

- WP02: `test_relation_catalog_must_declare_evidence_status` and the three methods in
  `test_rp02_s01_text_constraints.py`.
- Integration: `test_j2a_label_nul_shared_and_public_paths`,
  `test_j3_missing_supplied_status_and_legal_catalog_controls`,
  `test_s01_mixed_sibling_and_all_blocked_settlement`, and
  `test_s01_combined_faults_primary_order`.

Two existing RP02 integration tests had expectations closed by S01 while retaining their test IDs:
`test_j2_nul_evidence_restored_and_residual_wp02_validity` now asserts the closed shared/WP02/WP03
refusal (mixed valid sibling) instead of the old WP02-valid residual, and
`test_j3_catalog_without_evidence_status_is_typed_refusal` now asserts the closed mixed/shared
classification instead of the old WP02-valid residual. The old pre-existing label-NUL acceptance subcase
was replaced by the new explicit J-2A test. No prior test ID was removed, renamed or weakened, and no
prior safety assertion was relaxed.

Additional checks:

| Check | Result |
|---|---|
| `scripts/context.py validate` | **OK: 30 requirements, 12 decisions, 19 tasks** (structural only) |
| `scripts/context.py check DS-12 --phase final_r1_plan` | exit 0, `accepted`, no holds |
| `scripts/context.py check R1-I01` / `R1-I02` | exit 0, no holds (authorization not assessed) |
| Actual hard-link alias refusal test | **PASS** on this host volume |
| Fresh CLI demonstration | **DEMO_OK**, exit 0 |
| Tk | **NOT_RUN** (headless) |
| Frozen schema/interface/historical receipt identity | **PASS** |

The R01 reviewer's 53-case and 3348-mutation scripts were not present in the repository/workspace and
were not claimed as rerun. Actual focused coverage consists of the retained 19-case/57-public-path
matrix, the new boundaries/mixed-settlement/combined-fault tests, WP02 pure predicate controls and all
prior suites; no universal equivalence claim is made.

## 7. Limitations and disposition

Finite synthetic controls; no real provider/data, new dependencies, spending, I-2, L2, `/8`, schema or
shared-interface change, host/ACL/global configuration, release, or new Foundation audit was used.
Tk is NOT_RUN; hard-link status is local-volume only; context validation is structural. O-1, O-2 and
O-3 remain out of scope and retained. WP02 F-1–F-5, WP03 F-2–F-5 and all prior deferred obligations
remain. F-6/JOINT-01 await formal joint closure; JOINT-02 remains open until independent acceptance.

**Disposition: READY FOR TARGETED INDEPENDENT L1 JOINT RE-REVIEW — R1-L1-04-R02 (COMBINED RP02 + S01).**
