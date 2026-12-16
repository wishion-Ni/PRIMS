# Evidence — R1-L1-04-A01-RP01 (Bounded Validator Alignment)

**Status:** implementer gates PASS; **READY FOR TARGETED INDEPENDENT L1 JOINT ACCEPTANCE**.
**Authority:** R1-L1-04-A01-RP01, DSH Engineering, 2026-12-16 JST.
**Branch:** `integration/r1-l1` (normal descendant of the local A01 HOLD candidate and current authoritative main).
**No independent acceptance is claimed:** F-6, JOINT-01 and JOINT-02 remain open until targeted independent L1 joint acceptance.

## 1. Identities and starting state

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `52c68b24f6be0a837c6fac45beb78da1297b6b6c` |
| Claim Blob | `f82c4113f7fc8b09c1b1095deb467167d5619c28` |
| Local A01 HOLD candidate | `35e037ed681c3a1f1cc606faeb8bcb7b58938be2` (tree `0d6de39dae52bd65eede1f43445774149e7a7023`) |
| Merge current authoritative main (governance only) | `224ce4c57ff665ab1ba01b2c210e4f39e8f2e9b8` (parents `35e037e`, `52c68b2`; tree `bcbc89ea3923cbedcdcbc6d2b45fa62552e4e586`) |
| Implementation commit | `8178e6fce7fd82312f123fca0ab7118c67f925c3` (tree `d046ef28b56bcb3ce1ea0591ad09f7c93cdfa110`; parent `224ce4c`) |
| Remote `/7` baseline before RP01 publication | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Accepted WP02 | `af600a30abe423804a2d08c30d515b1564c6f7df` |
| Accepted WP03 | `5ca94154e228b90920ac36d1118a9d86d89294da` |
| Frozen interface | `wp01-i1/7` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

Before any RP01 production edit the workspace was clean at the governance merge,
local HEAD/tree were exact, accepted source ancestry was retained, and product
bytes were verified identical to the A01 HOLD candidate. The pre-repair probes
below therefore ran against HOLD product bytes with only the authoritative main
governance merge applied. No I-2, provider/network/real data, spending, dependency,
source-branch/main write, environment schema change or receipt-profile change was
performed.

## 2. Pre-repair reproduction (HOLD product, before RP01 edits)

Actual WP02 and WP03 implementations were run on the same synthetic proposal.

| Mismatch family / probe | WP02 | WP03 before repair |
|---|---|---|
| VA-01 `Tmp-M`: valid measure group renamed to `Tmp-M`, matching references | `valid`, no codes | refused `GROUP_SEMANTIC`, path `operations` |
| VA-02 relation operation anchor `Specimen BETA` vs distinct valid `$assertion` anchor `measured` | `valid`, no codes | refused `GROUP_ANCHOR`, path `operations.1` |
| VA-03 missing create-operation anchor | `GROUP_ANCHOR`, detail `missing_anchor`, path `operations[0].anchor` | refused `GROUP_SEMANTIC`, path `operations.0` |
| VA-03 missing relation-operation anchor | `GROUP_ANCHOR`, detail `missing_anchor`, path `operations[1].anchor` | refused `GROUP_SEMANTIC`, path `operations.1` |
| VA-03 malformed create anchor | `GROUP_ANCHOR`, path `operations[0].anchor` | refused `GROUP_ANCHOR`, path `operations.0` |
| VA-03 nonmatching create anchor | `GROUP_ANCHOR`, path `operations[0].anchor` | refused `GROUP_ANCHOR`, path `operations.0` |
| VA-04 pending relation | `GROUP_SEMANTIC`, detail `pending_without_declared_unresolved_participant`, path `operations[1].qualifiers` | refused `GROUP_SEMANTIC`, path `pending_not_supported` |
| VA-04 missing catalog object type | `GROUP_SEMANTIC`, detail `unknown_type`, path `operations[0].type` | refused `GROUP_SEMANTIC`, path `type` |
| VA-04 unknown attribute | `GROUP_SEMANTIC`, detail `unknown_attribute`, path `operations[0].attributes` | refused `GROUP_SEMANTIC`, path `attributes` |

These observations reproduce the four authorized families: case/temp-ID
divergence, assertion/operation anchor mismatch, operation-anchor classification
and structural locator divergence.

## 3. Contract mappings and production repair

Production changes are exactly three allowed paths, recorded by implementation
commit `8178e6fce7fd82312f123fca0ab7118c67f925c3`:

- `product/prims/ai/groups.py` (`+5`): VA-02 relation `$assertion` anchor equality.
- `product/prims/ai/l1_validation.py` (`+28`, new): private pure adapter that runs
  the actual WP02 `groups.validate_group` and, only for an otherwise-valid group,
  applies the existing `persisted.requires_unavailable_validation` OD-2 gate.
- `product/prims/service/review.py` (`+105`/`-252`): WP03 validation now reuses
  that actual shared WP02 validator plus the OD-2 gate; the divergent second
  validator and source-less semantic gate were removed. WP03 raises the shared
  validator's deterministic primary `(code, path)` for an API exposing one error.
  Valid-group normalization now preserves exact temp IDs, evidence, anchors and
  values for admission. Keep/review edits pass sibling temp IDs so cross-group
  references retain `GROUP_INDEPENDENCE`; both approve and defer decisions use the
  same shared validation path.

No change was made to request lifecycle/service, `admission.py`, `receipts.py`,
`intervals.py`, `core/values.py`, catalog engine, shared contracts, schema,
kernel, authority, facade, source branches or main.

### VA-01 — exact nonblank unique temp-ID strings

- WP02 accepts mixed-case/hyphenated nonblank strings such as `Tmp-M`; creation
  and references use the exact original value without case folding, trimming or
  normalization.
- WP03 no longer applies the shared `is_key` rule to temp IDs. It uses the actual
  WP02 validator for creation/reference/uniqueness/cross-group classification and
  carries the exact string through review, admission and receipt.
- Empty, whitespace-only, duplicate, unresolved/case-mismatched and cross-group
  references are refused with WP02's codes and locators. Permanent IDs, group
  keys, catalog keys and non-temp references keep their existing constraints.
- Actual `Tmp-M` proposal → review → admission → receipt was exercised (section 5).

### VA-02 — relation `$assertion` anchor equality

- In `groups.py`, when relation `$assertion` evidence carries an anchor and the
  operation carries an anchor, differing values add `GROUP_ANCHOR` at the WP02
  structural evidence locator `operations[i].field_evidence` with detail
  `assertion_anchor_mismatch`. Both anchors are preserved as supplied; evidence
  is never rewritten or discarded.
- The rule applies when both anchors are individually valid source fragments. It
  does not require separate attribute/qualifier evidence to equal the operation
  anchor, and it retains lawful trusted-context and derived evidence without an
  anchor. Positive same-anchor, distinct-anchor, trusted-context, derived and
  separate qualifier-evidence controls pass.

### VA-03 — operation anchor classification at `operations[i].anchor`

- WP02 already classified absent, malformed or nonmatching operation anchors as
  `GROUP_ANCHOR` at `operations[i].anchor` for both `create_object` and
  `add_relation`. That behavior is retained.
- WP03 now reports the same code/path through the shared validator. The WP03
  operation shape check treats `anchor` as an optional wire key, matching the
  envelope contract, so a missing anchor is no longer misclassified as a shape
  or generic semantic fault. Existing precedence and other error classes are
  retained in the shared validator's fixed check order.

### VA-04 — exact shared diagnostics and deterministic primary selection

- WP02 and WP03 now run the same pure `groups.validate_group` result; WP03 also
  applies the same OD-2 gate (`interval_checks_unavailable` locator retained).
- Integration tests compare the exact deduplicated `(class, code, path)` list from
  the shared adapter against the actual WP02 persisted diagnostics, and verify
  WP03's deterministic primary code/path (including public `edit_group` errors).
- No path renaming or finding suppression is used to manufacture equivalence.
- Interval/actual-use refusal remains `GROUP_SEMANTIC` at
  `interval_checks_unavailable`; valid siblings/all-blocked settlement and
  existing review-code inheritance are preserved.

## 4. Repaired finite differential matrix

Each row is an actual WP02-generated proposal. The shared adapter's exact
deduplicated diagnostics equal the WP02 persisted `(class, code, path)` list and
the WP03 primary error; the public WP03 edit path was also checked for every row
except the cross-group row (whose public refusal is exercised through `Tmp-M`).
All rows PASS.

| Case | WP02 = shared = WP03 primary |
|---|---|
| `blocked_anchor` | `GROUP_ANCHOR` / `operations[0].anchor` |
| `pending` | `GROUP_SEMANTIC` / `operations[1].qualifiers` |
| `missing_type` | `GROUP_SEMANTIC` / `operations[0].type` |
| `bad_attribute` | `GROUP_SEMANTIC` / `operations[0].attributes` |
| `missing_evidence` | `GROUP_SEMANTIC` / `operations[0].field_evidence` |
| `undisclosed_pin` | `GROUP_REF_UNAVAILABLE` / `operations[1].object` |
| `trusted_context` | `GROUP_TRUSTED_CONTEXT` / `operations[0].attributes` |
| `duplicate_temp` | `GROUP_TEMP_DUPLICATE` / `operations[3].temp_id` |
| `missing_anchor` | `GROUP_ANCHOR` / `operations[0].anchor` |
| `missing_relation_anchor` | `GROUP_ANCHOR` / `operations[1].anchor` |
| `bad_quote_create_anchor` | `GROUP_ANCHOR` / `operations[0].anchor` |
| `malformed_create_anchor` | `GROUP_ANCHOR` / `operations[0].anchor` |
| `bad_quote_relation_anchor` | `GROUP_ANCHOR` / `operations[1].anchor` |
| `malformed_relation_anchor` | `GROUP_ANCHOR` / `operations[1].anchor` |
| `distinct_assertion_anchor` | `GROUP_ANCHOR` / `operations[1].field_evidence` |
| `empty_temp_id` | `GROUP_SEMANTIC` / `operations[0].temp_id` |
| `whitespace_temp_id` | `GROUP_SEMANTIC` / `operations[0].temp_id` |
| `temp_case_mismatch` | `GROUP_SEMANTIC` / `operations[1].subject` |
| `cross_group_temp` | `GROUP_INDEPENDENCE` / `operations[0].subject` |

Additional exact controls: interval/actual-use block has WP02/shared/WP03
`GROUP_SEMANTIC` at `interval_checks_unavailable`; unknown type, pending,
catalog/attribute, unavailable pin and trusted-context controls match exactly;
multiple simultaneous findings preserve the shared deterministic primary
(`GROUP_SEMANTIC` at `operations[0].label` before the missing anchor, unknown type
and subsequent relation findings); an all-blocked proposal commits
`held_persisted`/`all_blocked` with `NO_REVIEWABLE_GROUP`, no proposal row and no
reviewable group, while valid siblings remain independently reviewable.

## 5. Actual WP02 → WP03 end-to-end results

All prior A01 end-to-end controls remain PASS: valid/blocked/review
classification, group digest/pins/base identity, unresolved mentions,
acknowledgment enforcement, stale context, authority revocation,
rollback/retry, reject/reopen, replay/no-duplicate-effects and F-1 diagnostic
inheritance.

New actual `Tmp-M` path exercised in the integration suite:

- WP02 committed a proposal whose object temp ID and relation references are
  exactly `Tmp-M`; no codes; exact group digest, pins, base and shared validation
  (`valid`, no diagnostics).
- WP03 `open_review` presented the exact `Tmp-M` value and `pending_review`.
- Approval and transactional admission produced one receipt record with
  `temp_id: "Tmp-M"`; the admitted relation's subject resolved to that record ID.
- Editing a sibling group to reference the other group's `Tmp-M` failed closed with
  `GROUP_INDEPENDENCE` at `operations[0].subject`.
- Invalid empty/whitespace/duplicate/unresolved/case-mismatched temp IDs are
  refused with the exact WP02 diagnostics in the matrix.

VA-02 actual controls: same-anchor proposal valid; distinct valid anchors blocked
`GROUP_ANCHOR` at `operations[1].field_evidence` with both anchors preserved in
the persisted payload and exact source slices; trusted-context and derived
evidence without anchors remain valid; separate attribute/qualifier evidence
anchors remain independent. The raw canonical DS-10 CF01 fixture, whose two
relation assertion anchors differ from their operation anchors, is blocked under
the new L1 rule at both `field_evidence` locators; the canonical fixture bytes
were not modified. Test-only `tests/wp02/wp02_support/builders.cf01_proposal`
aligns those anchors in memory for unrelated CF01 semantics, and a focused test
uses the raw fixture for the negative VA-02 control.

## 6. Runnable developer demonstration

The existing CLI harness is unchanged and was rerun successfully after repair.

From the repository root, with a fresh DEV root each run:

```powershell
$env:PYTHONPATH = "product"
python -X utf8 product/tests/integration/demo_l1.py --dev-root C:\Temp\prims-l1-demo-<unique>
```

Manual synthetic walkthrough (same eight stages; press Enter between stages):

```powershell
$env:PYTHONPATH = "product"
python -X utf8 product/tests/integration/demo_l1.py --dev-root C:\Temp\prims-l1-demo-<unique> --manual
```

Observed automated result: `DEMO_OK`, exit 0; genesis/candidates, capture, context/
request, deterministic dispatch, actual WP02 validation, WP03 review and
acknowledgment, transactional admission (receipt records/relations/source links)
and source-linked query all executed; `g1` and `g3` were approved.

**Tk:** NOT_RUN — headless session; the CLI harness is the tested demonstration.
No production GUI capability is claimed.

## 7. Combined regression inventory

Executed on 2026-12-16 JST against implementation commit `8178e6f...` with fresh
synthetic stores/lab roots:

| Check | Result |
|---|---|
| WP01 baseline | **556 PASS** |
| WP02 baseline + new alignment controls | **483 PASS** (475 prior + 8 new) |
| WP03 baseline | **20 PASS** |
| Governance baseline | **55 PASS** |
| Integration baseline + new controls | **16 PASS** (13 prior + 3 new) |
| `scripts/context.py validate` | **OK: 30 requirements, 12 decisions, 19 tasks** (structural only) |
| `scripts/context.py check DS-12 --phase final_r1_plan` | exit 0, `accepted`, no holds |
| `scripts/context.py check R1-I01` / `R1-I02` | exit 0, no holds (authorization not assessed) |
| Explicit actual hard-link alias refusal test | **PASS** on this host volume |
| CLI demonstration | **DEMO_OK**, exit 0 |

All **1119** pre-existing test IDs are preserved: 556 WP01 + 475 WP02 + 20 WP03 +
55 governance + 13 integration. There are **11** new tests (8 WP02 alignment
controls and 3 integration VA controls), for **1130** total executed tests.
No test ID was removed, renamed or weakened. The three changed WP03 expectations
are corrections to the old divergent/incomplete locators (`pending_not_supported`
→ `operations[1].qualifiers`; `type` → `operations[0].type`; plus unresolved
in-group temp expected `GROUP_SEMANTIC` rather than the old coarse
`GROUP_INDEPENDENCE`, with cross-group refusals still `GROUP_INDEPENDENCE`).

Frozen interface `wp01-i1/7`, frozen schema digest
`sha256:c1ab510bb...` and historical admission receipt digest
`sha256:85bcb69b...` are verified by the existing integration identity test in
the passing integration suite.

## 8. Limitations, preserved obligations and disposition

- Finite accepted fixtures and authorized controls demonstrate bounded
  WP02/WP03 alignment; no universal equivalence claim is made.
- This is implementer evidence only. F-6, JOINT-01 and JOINT-02 remain open until
  targeted independent L1 joint acceptance.
- Preserve WP02 F-1–F-5, WP03 F-2–F-5 and all deferred obligations. No automatic
  RP02, `/8`, main/source-branch write, I-2, provider/network/real data, new
  dependency, spending or product release is authorized or claimed.
- Tk is NOT_RUN (headless); context validation is structural, not acceptance;
  hard-link status is a local-volume result only.
- Remote `origin/integration/r1-l1` remains at baseline `0dcf830` until this
  candidate is committed and published as a normal non-force descendant. The
  published tip and remote readback are recorded in the handoff after this
  evidence file is committed.

**Disposition: READY FOR TARGETED INDEPENDENT L1 JOINT ACCEPTANCE.**
