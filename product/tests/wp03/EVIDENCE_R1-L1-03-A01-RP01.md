# Evidence — R1-L1-03-A01-RP01 (F-1 Conservative Diagnostic Inheritance and /7 Compatibility)

**Status:** implementation candidate, not accepted, not frozen, not integrated, not full WP03 acceptance.
**Authority:** active `repair_authorization` for R1-L1-03-A01-RP01, 2026-12-16 JST; DSH Engineering.
**Branch:** `task/R1-L1-03-A01-review-admission`.
**Disposition:** **READY FOR INCREMENTAL INDEPENDENT WP03-R02**.

## 1. Identities

| Item | Identity |
|---|---|
| Reviewed WP03 candidate | `6d9e4cf24e19a665bc374e2711da1da98c65f337` (tree `3585794daffb689cf1b84ac3046c7947017974b2`) |
| New frozen /7 baseline | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Authoritative main merged | `18eab7700188fd5221634659d122d5e537247f95` |
| Exact /7 merge commit | `f9eeaec5b637d18169ac79f3562b8b266a95c669` (tree `095d2b4ed4e558729bef3d6c2025e73069324db3`) |
| Authoritative main merge commit | `006f80de0c0ed014c1459d4d5069ea5a969514b0` (tree `3781277056d7e020c85be83070130626f536af33`) |
| RP01 implementation commit | `41c71aa616e442cadaa1dd6feebd087536fc5aba` (tree `a0e56a5ea9e3f6c408cf6dac337f22e76b8fdb68`) |
| Frozen interface | `wp01-i1/7` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

The merges were normal non-force merges. The reviewed WP03 product bytes
(`review.py`, `admission.py`, `receipts.py`, `intervals.py`, WP03 tests/fixtures)
were verified byte-identical to the reviewed `/6` candidate immediately before the
F-1 repair. The `/7` merge added the frozen WP01/WP02 product changes; only the
necessary `/7` identity expectations in the WP03 identity test were updated.

## 2. F-1 reproduction on the exact `/6` candidate

Both original F-1 controls were reproduced on exact reviewed candidate
`6d9e4cf24e19a665bc374e2711da1da98c65f337` before the repair:

1. **Review-code stripping.** A lawful persisted group with
   `GROUP_DUPLICATE_CANDIDATE` review code was opened (`codes =
   [{'code': 'GROUP_DUPLICATE_CANDIDATE', 'path': 'operations.0'}]`), edited with
   a summary-only change, and reopened. The revision-2 group returned `codes = []`
   and `pending_review`; an empty acknowledgment approve succeeded and admission
   produced one record.
2. **Blocked-state promotion.** A persisted blocked group (stored block
   `GROUP_SEMANTIC` at `operations.0`, state `blocked`) was summary-only edited.
   The revision-2 group returned `pending_review` with `codes = []`; an empty
   acknowledgment approve succeeded and admission produced one record.

Both confirm the F-1 defect: `edit_group` cleared review/block diagnostics and
upgraded validity solely because payload bytes changed, without equivalent
revalidation.

## 3. F-1 repair

Implemented only in `product/prims/service/review.py` within `edit_group`:

- The edited group's persisted validation status and complete stored diagnostic
  list are read before effects.
- If the group's `operations` are canonically unchanged (summary-only or otherwise
  nonmaterial), the exact stored codes and validation status are inherited onto the
  new revision. Required acknowledgments and blocked state cannot disappear.
- If operations change (material edit) while the group carries any stored
  diagnostic, the edit fails closed with `GROUP_SEMANTIC` and safe locator
  `diagnostic_revalidation_unavailable`, before any approval invalidation or
  proposal revision write. The current partial WP03 validator is not treated as
  an equivalent revalidation of the original WP02 diagnostic predicates.
- Clean groups (no stored diagnostics) retain the existing validation path and
  lawful edits remain available. Existing fail-closed interval, pending, catalog,
  anchor, reference, identity and dependency checks are unchanged.
- Sibling groups keep their stored codes/status/pins; proposal-wide unconsumed
  approval invalidation, terminal admitted/rejected behavior, exact
  revision/generation/base binding, replay and rollback behavior are preserved.
- No new complete validator, no shared interface/DDL/authority/kernel change, and
  no change to `admission.py`, `receipts.py` or `intervals.py`.

## 4. Focused tests (20 PASS)

The 15 previous WP03 test IDs are preserved. Five new F-1 tests were added to
`product/tests/wp03/test_review_admission.py`:

- `test_summary_only_edit_preserves_review_code_and_requires_fresh_ack`
- `test_blocked_summary_only_edit_preserves_blocking_and_cannot_be_admitted`
- `test_material_edit_of_diagnosed_group_fails_closed_without_effect`
- `test_clean_group_material_edit_remains_lawful_and_preserves_sibling_block`
- `test_sibling_review_diagnostics_survive_other_group_summary_edit_and_replay`

These cover: summary-only retention of review codes; empty acknowledgment refusal;
correct fresh acknowledgment and admission; blocked summary edits never promoting;
material edits of diagnosed groups failing closed without revision/invalidation;
clean edits remaining lawful; sibling diagnostics/pins/base preserved; proposal-wide
approval invalidation; and edit replay/rollback behavior. `S01d`/`S01e` relevant
diagnostic-inheritance controls are covered by these cases.

## 5. Regression and readiness

Executed on 2026-12-16 JST with fresh synthetic stores and external lab roots:

| Check | Result |
|---|---|
| Focused WP03 suite | **20 PASS, 0 FAIL** |
| Full WP01 suite (`PRIMS_LAB_ROOT` outside repository) | **556 PASS, 0 FAIL** |
| Full WP02 suite | **392 PASS, 0 FAIL** |
| Governance suite | **55 PASS, 0 FAIL** |
| `scripts/context.py validate` | **OK: 30 requirements, 12 decisions, 19 tasks** (structural checks only) |
| `scripts/context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |
| `scripts/context.py check R1-I01` | exit 0, no holds |
| `scripts/context.py check R1-I02` | exit 0, no holds |
| Hard-link alias-refusal test | executed and **PASS** on this host volume |

Hard-link status is a local-volume result only; cross-volume portability remains
unproven. `R1-L1-03` remains a claim in `development/R1_IMPLEMENTATION_CLAIMS.json`
rather than a `tasks/registry.json` task ID.

## 6. Changed paths and limitations

RP01 implementation commit `41c71aa616e442cadaa1dd6feebd087536fc5aba` changed only:

- `product/prims/service/review.py`
- `product/tests/wp03/test_review_admission.py`

The evidence file is added by the subsequent evidence commit. No other production
or shared path changed under RP01. `/7` merges preserved all previously reviewed
WP03 bytes before the repair.

Retained limitations:

- F-2–F-5 remain deferred by Owner decision.
- F-1 material edits of groups carrying stored diagnostics are conservatively
  rejected because equivalent revalidation is unavailable; summary-only edits
  preserve diagnostics and blocked state.
- Validator equivalence/shared-validator evidence remains mandatory before combined
  WP02/WP03 acceptance.
- Actual WP02-generated proposal integration, full interval/actual-use/D-03/IV-T,
  RD-01C positive pending, production catalog lowering, I-2, provider/real data,
  new dependencies/spend and release remain deferred and unauthorized.
- No automatic further repair, integration, acceptance or release is claimed.

## 7. Handoff

**READY FOR INCREMENTAL INDEPENDENT WP03-R02.**

Independent review should target exact merges `f9eeaec` and `006f80d`, implementation
commit `41c71aa`, and the evidence commit carrying this file, retaining the five
prior service passes and historical evidence while verifying F-1 closure, `/7`
compatibility and the focused/regression results above.
