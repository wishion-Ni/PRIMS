# R1-I01-L1-CR07-A01 — implementer evidence

Matched `held/REQ_CONTEXT_STALE` terminal outcome; candidate interface `wp01-i1/7`, **unfrozen**. Implementer evidence
only: not independently reviewed, accepted, frozen, re-pinned or integrated. `/6` remains the only frozen active pin.

## 1. Identities

| Item | Value |
|---|---|
| Claim | `R1-I01-L1-CR07-A01`, main `4a36c6d4841f854898f03f2d21bbe33b355a447e` (claims blob `f8812fb22759065e60d6893594018f11a4bad60d`) |
| Baseline (`/6`) | `411df4644cb0552a21c8fbfcb8aeeda90783abec`, tree `b4250fba70130bc987fc2950d791a9e87e40347f` |
| Governance merge | `475de8fd6b0348eb8f22069ee00874a94436d596`, tree `a6d65fd53ba67cd38b2606dc443777daf77e779d`; only the claims file differs from the baseline; `product` tree unchanged (`2f182d160fb9f374413f72f665a594ff7663e865`) |
| Implementation | `5e4e735bf3d94a3509380ec0031e9ce0e7ffbb18`, tree `59e7e75748c7de85f1fa88946f1d314d1f2646d1` |
| `/6` schema digest | `sha256:e6a9181c23eaa9b5dbc423f4bcc7006aeb768ed34c6d9a31db2d2343cbce5591` |
| `/7` schema digest (recomputed) | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |

The final HEAD adds only this file.

## 2. Change

- `schema.py`: the `held` branch of the `request_outcome` CHECK gains `REQ_CONTEXT_STALE`, plus current-interface wording.
- `facade.py`: `INTERFACE_REVISION` and current-interface wording. Historical revision entries are unchanged.
- No signature, contract shape, trigger, Commit Seal, guard, authority, route or receipt change.

## 3. Required behaviour and evidence

Tests are in `test_l1_outcome_consistency` unless stated. "Kernel path" means `run_system_transaction` on a DEV store.

| Requirement | Evidence |
|---|---|
| Settlement on the kernel path: prior raw commit, linked same-commit hold, equal reason and raw bytes/digest, no proposal, held lookup | `StaleContextSettlementTests.test_stale_response_is_held_consumed_and_linked` |
| Duplicate, rejected or committed result after settlement refused; store verifies after reopen | same test; DDL level in `OutcomeMatrixTests.test_matched_stale_context_hold_is_terminal` |
| Complete rollback when the held evidence does not match | `test_failed_stale_settlement_rolls_back_completely` |
| Actor without `propose` denied, no rows | `test_stale_settlement_needs_current_authority` |
| Pre-dispatch staleness remains `not_sent/REQ_CONTEXT_STALE`, no hold | `test_predispatch_staleness_remains_not_sent` |
| Exact approved matrix: every outcome/code pair, with and without `held_id` | `OutcomeMatrixTests.test_outcome_code_matrix_is_exactly_the_approved_one` |
| Store recording the `/6` digest refused without mutation | `test_l1_revision.SchemaIdentityTests`; also a manual check in which a store created by the `/6` code was refused by `/7` (`STORE_SCHEMA_UNSUPPORTED`, files unchanged) |
| Receipt vectors unchanged | `test_bd02` `test_t14` |

Negative control: with the `/6` CHECK restored in a scratch copy, four of the six new tests fail, as does the digest
oracle `test_t14`. The authority and pre-dispatch tests pass on both, as expected for preserved behaviour.

These tests settle with the code directly. Detecting that a source or catalog is stale is WP02 service logic and is not
implemented or demonstrated here.

## 4. Complete regression (on the implementation commit, clean worktree)

Python 3.12.16, Windows, synthetic stores outside any Git checkout.

| Check | Result |
|---|---|
| WP01 | 556 run, 556 passed, 0 skipped. All 550 baseline test IDs present, six added |
| WP02 | 392 run, 392 passed, 0 skipped |
| Governance | 55 run, 55 passed |
| Hard-link alias refusal | executed, passed |
| `context.py validate` | exit 0 |
| `context.py check R1-I01` | exit 0, no holds |
| `context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |

## 5. Test edits to existing cases

- The refused-pair list drops `held/REQ_CONTEXT_STALE`, now legal, and gains it for `rejected` and `committed`.
- The interface revision and schema digest oracles are updated; the `/6` digest joins the refused historical digests.
- The `settle_not_sent` test helper takes an optional reason; its default is unchanged.

## 6. Notes and remaining obligations

- The `contracts.py` module docstring still names `wp01-i1/6`. That file is outside the claim's allowed paths, so it was
  left unchanged. It is wording only.
- An earlier draft, `task/R1-I01-L1-stale-held-outcome` at `2de62432fe4d16871b2d1cf99f5ba06b22dd8e38`, was published
  before this claim was visible. It edits `contracts.py`, which the claim does not allow. It is superseded and must not
  be reviewed or integrated.
- Next: incremental independent review CR07-R01, then separate Owner decisions on freezing `/7` and re-pinning WP02/WP03.
- `/6` stores must be recreated; no migration is provided.
- R1-L1-02-A01 remains blocked and unimplemented. No WP02, I-2, L2, RV-04 or release claim is made.
