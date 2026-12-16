# Evidence — R1-L1-03-A01 (Synthetic L1 WP03 Review and Transactional Admission)

**Status:** implementation candidate, not accepted, not frozen, not integrated, not full WP03 acceptance.
**Authority:** Owner-approved R1-L1-03-A01, 2026-12-15 JST; DSH Engineering sole authorized WP03 writer.
**Branch:** `task/R1-L1-03-A01-review-admission`.
**Disposition:** **READY FOR TARGETED INDEPENDENT L1 WP03 ACCEPTANCE**.

## 1. Identities

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Common integration baseline | `411df4644cb0552a21c8fbfcb8aeeda90783abec` (tree `b4250fba70130bc987fc2950d791a9e87e40347f`) |
| Authoritative main merged (governance only) | `b7be86d7c593d47e84e6b50c8b2cd2512c23a3f4` (tree `e372eab356f90d81dec03aa69abc71160028a095`) |
| Governance-only merge commit | `cefc593a1e40e3d5cf0bd90d6a8021c452f9f45c` (tree `df4b798ff6062e85072156e7827996ca85407f97`) |
| Claim Blob verified | `a0f859be7046e16733b387cf2ebeacb64d611593` (`development/R1_IMPLEMENTATION_CLAIMS.json`; unchanged by implementation) |
| WP03 implementation commit | `e928ad6e5c0a68791362d41cad747bdcd37e4235` (tree `46cf2a8ded79b472a4855e1d8b55b5f5f0d0bf2b`) |
| Frozen interface | `wp01-i1/6` (unchanged) |
| Frozen schema digest | `sha256:e6a9181c23eaa9b5dbc423f4bcc7006aeb768ed34c6d9a31db2d2343cbce5591` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

The governance merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`; no
product bytes were incorporated from main by that merge. The completed CR branch
was preserved. No main, integration, or accepted source branch was written.

## 2. Scope and changed paths

Implementation commit `e928ad6e5c0a68791362d41cad747bdcd37e4235` changed only:

- `product/prims/service/review.py`
- `product/prims/service/admission.py`
- `product/prims/service/receipts.py`
- `product/prims/service/intervals.py`
- `product/tests/wp03/__init__.py`
- `product/tests/wp03/fixtures.py`
- `product/tests/wp03/test_review_admission.py`
- `product/fixtures/review/catalog_review_l1.json`

The evidence file is added by the subsequent evidence commit. No shared DDL, schema,
facade, core contract, kernel, authority, catalogue engine, or shared test support was
changed. No WP02 service was implemented. No dependency, provider/network call, real
data, host/ACL/global Git change, I-2, L2, or release work was included.

## 3. Implemented facade targets and decisions

The six existing facade delegate targets are implemented with their exact frozen
signatures and delegate through the existing service-call contract:

- `open_review(actor=..., domain_id=..., request_id=...)`
- `decide_group(GroupDecision)`
- `edit_group(GroupEdit)`
- `reject_group(GroupRejection)`
- `reopen_group(GroupReopen)`
- `admit_group(AdmissionRequest)`

Key decisions:

1. **Review batch evidence.** `open_review` returns the frozen required keys and, as
   additive persisted read detail required by this L1 checkpoint, the exact proposal
   source pin, each group's canonical `base`, exact `pins`, and persisted canonical
   group snapshot (`group`). The frozen required keys and `contracts.py` are unchanged.
2. **Source evidence.** Source pins are checked against the request/source revision,
   source text hash, context digest, and disclosed candidate snapshot. Unresolved
   mentions are returned exactly as persisted with source anchors checked against the
   pinned source and candidate IDs checked against the disclosed snapshot. No identity
   is chosen or fabricated.
3. **Approval binding.** Approvals store the exact DS-10 §5.2 binding, including
   revision, generation, group digest, context digest, authority-binding digest,
   source/catalog, PIN-01 `base` and pins, and the exact review-code acknowledgment set.
   `approval_digest` is recomputed under `prims.approval/1` over the immutable binding
   (excluding mutable status/approved_at). `ack_set_digest` follows DS-12 §9.1 under
   `prims.store.approval_ack/1` with sorted `{code,path,note}` entries.
4. **Human decisions.** Approve/defer bind exact proposal revision, generation, group
   ID, and group digest; stale values fail with `REV_STALE_GROUP`. Approve requires
   exactly the group's stored review-class codes; a mismatch fails with
   `APPR_DIGEST_MISMATCH`. Defer records a non-terminal decision without invalidating
   approvals. An admitted group is terminal for edit/decision/reject/reopen
   (`ADM_GROUP_ALREADY_ADMITTED`); a rejected group is locked (`GROUP_REJECTED_LOCKED`).
5. **Edit.** `edit_group` validates a new group legally through the installed catalogue,
   pinned source, trusted context, candidate snapshot, and exact anchors, then creates a
   new immutable proposal revision. The group set and keys are preserved; re-key or
   trusted-ID injection fails `GROUP_IDENTITY_MISMATCH`. All active unconsumed approvals
   of the proposal are invalidated in the same transaction before the new revision is
   inserted. Admitted groups remain terminal and frozen. Unresolved mentions are
   preserved; human confirmation of an exact authorized candidate is expressed only by
   a legal new group revision containing that exact pinned candidate. No separate
   resolved-identity lifecycle or positive pending implementation was added.
6. **Reject/reopen/defer state.** Rejection uses the kernel `review_reject` transaction;
   the existing schema trigger invalidates exactly the rejected group's active
   approvals atomically and the group is locked. A second operation ID for the same
   generation inserts no second rejection (historical no-op). Reopen is allowed only for
   a rejected non-admitted group and creates exactly one fresh `review_generation`;
   replaying it does not advance the generation or revive an approval. Historical
   rejections remain.
7. **Temporary IDs and pins.** Group validation resolves group-local temp IDs
   independently of declaration order; every temp must be created in the same group and
   every pinned pair must belong to the disclosed `request_candidate` snapshot. Logical
   navigation references are refused in L1 (`GROUP_SEMANTIC`). Base is derived from the
   exact pin rows using the shared PIN-01 helpers.
8. **Admission.** One dependency-closed group is admitted per authorized kernel
   `admission` operation. The operation transaction rechecks current authority, approver
   review authority, exact approval/status/generation/revision/digest, pins/base/ack set,
   source/catalog/context bindings, terminal/rejected state, group content, and pin
   availability. It writes records, immutable revisions, relations, field evidence,
   actor slots (when applicable), operation anchors, projection markers, terminal
   `group_admission`, and consumed approval atomically. The kernel builds and validates
   the `prims.admission.receipt/1` receipt from facts assembled from the rows actually
   persisted in that transaction. Records created from proposals leave the record actor
   explicitly unknown rather than fabricating a scientific actor identity.
9. **Replay/conflict/rollback.** Same operation ID and canonical payload replay returns
   the stored receipt after the kernel's current read+admit authority check, with no new
   effects. A second admission operation for an admitted group returns
   `ADM_GROUP_ALREADY_ADMITTED` without a write; same operation ID with a changed payload
   fails `ADM_OPERATION_CONFLICT`. Open integrity incidents in the admission scope hold
   the operation. Fault-injected late failure rolls back the entire operation, effects
   and receipt; retry after rollback succeeds.
10. **Fail-closed boundary.** `intervals.py` detects groups requiring unavailable
    interval or actual-use validation and raises `GROUP_SEMANTIC` with the safe locator
    `interval_checks_unavailable`. Positive `pending` edges and missing catalogue rules
    fail closed (`pending_not_supported` / catalogue semantic failure) at approval,
    edit, and admission. No interval tables, classifier, D-03/IV-T implementation,
    production catalogue lowering, or RD-01C positive pending was added.

## 4. Transaction boundaries and authority

- `open_review` is one current-authority read transaction; it authorizes the current
  domain-scoped `review` capability before reading content.
- Review writes use the existing kernel operation kinds (`review_approve`,
  `review_defer`, `review_edit`, `review_reject`, `review_reopen`); admission uses
  `admission`. Each writes exactly one operation transaction with its effects and
  kernel receipt/seal.
- The kernel guard deliberately withholds some immutable request/context/source columns
  and trusted-clock columns from these operation bodies. WP03 therefore performs a
  bounded current-authority read preflight for those immutable bindings (and the
  approver's current review authority), then rechecks current authority and all mutable
  state/approval/group bindings inside the write transaction. The facade's exclusive
  writer lock prevents an interleaving writer; the write transaction remains the sole
  author of effects, receipt, and commit seal.
- Replay is handled by the kernel operation replay path (current read + operation
  capability); review acknowledgements are re-read only after that check to reconstruct
  the response view.
- No network, provider, file, or real-data effect occurs inside any transaction.

## 5. Fixtures and evidence

Positive persisted-proposal fixtures are written through the actual kernel system
transactions (`request`, `dispatch`, raw `ingest`, final `ingest` with committed
outcome) and real operation receipts, with every schema trigger, guard, and Commit Seal
active. No trigger is disabled and no receipt is fabricated.

The negative fail-closed admission tests use explicitly labelled hostile schema-lawful
fixtures whose group content would not have passed normal WP03 review validation, plus a
schema-level seeded approval (also through a real `review_approve` kernel transaction)
so that admission itself—not merely approval—is shown to revalidate and refuse the
persisted state. These hostile fixtures are test-only adversarial inputs, not positive
product evidence.

## 6. Focused WP03 test inventory (15 PASS)

Module: `product/tests/wp03/test_review_admission.py` (synthetic stores and external
lab roots only):

1. `test_open_review_returns_exact_persisted_bindings_and_source_evidence`
2. `test_approval_binds_exact_revision_generation_digest_pins_and_ack_set`
3. `test_defer_preserves_existing_approvals_and_revision_clears_deferral`
4. `test_reject_locks_only_target_invalidates_its_approvals_and_reopen_is_fresh`
5. `test_admitted_group_is_terminal_and_edit_invalidates_all_unconsumed_approvals`
6. `test_admission_receipt_links_evidence_and_replay_conflict`
7. `test_admission_rolls_back_the_whole_group_and_retry_succeeds`
8. `test_admission_multi_revision_pins_and_base_list`
9. `test_group_operations_resolve_temp_ids_created_later_in_the_group`
10. `test_authority_revocation_and_replay_recheck`
11. `test_historical_receipt_digest_and_profile_are_preserved`
12. `test_unresolved_confirmation_through_legal_new_revision`
13. `test_dependency_closure_and_reference_failures_leave_no_revision`
14. `test_fail_closed_interval_and_actual_use_validation`
15. `test_fail_closed_pending_and_missing_catalog_rule`

Coverage includes: authorized open review and exact source evidence; unresolved
presentation and legal human confirmation; approve/defer/edit/reject/reopen; approval
invalidation scope and atomicity; exact revision/generation/digest/base/pin/ack binding;
current authority/revocation/replay authority; dependency closure and temp-ID resolution;
one-group atomic admission; receipt and persisted evidence-link equality; replay, stale
state, conflicts, rollback and duplicate prevention; fail-closed interval/pending/
missing-catalogue-rule cases; source-linked record and relation reads after admission.

## 7. Regression, validation and readiness

Executed on 2026-12-15 JST with fresh synthetic stores and external lab roots:

| Check | Result |
|---|---|
| Focused WP03 suite | **15 PASS, 0 FAIL** |
| Full WP01 suite (`PRIMS_LAB_ROOT` set outside the repository) | **550 PASS, 0 FAIL** |
| Full WP02 suite | **392 PASS, 0 FAIL** |
| Governance suite (repository root) | **55 PASS, 0 FAIL** |
| `scripts/context.py validate` | **OK: 30 requirements, 12 decisions, 19 tasks** (structural checks only) |
| `scripts/context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |
| `scripts/context.py check R1-I01` | exit 0, no holds |
| `scripts/context.py check R1-I02` | exit 0, no holds |

`R1-L1-03` is registered in `development/R1_IMPLEMENTATION_CLAIMS.json`, not as a
`tasks/registry.json` task ID; `context.py check R1-L1-03` therefore reports an unknown
task, while the applicable repository validation and dependency task checks above show
no holds. No independent review, integration acceptance, freeze, re-pin, or full WP03
acceptance is claimed.

Preserved identities verified by the focused suite: historical admission receipt digest
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`, frozen schema
digest `sha256:e6a9181c23eaa9b5dbc423f4bcc7006aeb768ed34c6d9a31db2d2343cbce5591`, receipt
profile `prims.admission.receipt/1`, and interface revision `wp01-i1/6`.

## 8. Limitations and deferred obligations

- Actual WP02-generated proposal integration is deferred to the subsequent controlled L1
  integration task. WP02 was not implemented or modified here.
- Interval/actual-use classification, IV-T/D-03/CR-L1-06 interval tables and full
  interval semantics, RD-01C positive pending edges/identity lifecycle, full calibration/
  actual-use duplicate checks, and production catalogue lowering are deferred and fail
  closed at this checkpoint.
- The frozen `review_generation` schema has no reason column: `reopen_group` validates
  and digest-binds its reason in the operation payload, while the historical rejection
  reason remains in `group_decision`; the reopen reason is not separately persisted.
- Logical navigation references (an existing ID without a revision) are refused in L1;
  only exact pinned candidate references and group-local temp references are admitted.
- The bounded current-authority preflight read described in §4 is required by the frozen
  kernel guard's column restrictions; it is not a second write transaction and does not
  relax the in-transaction checks.
- No full WP03, I-2, L2/RV-04, WP04, provider/network, real-data, backup/restore,
  migration, or release acceptance is claimed.

## 9. Handoff

**READY FOR TARGETED INDEPENDENT L1 WP03 ACCEPTANCE.**

Independent review should target this exact implementation commit and the evidence
commit that carries this file, re-run the focused WP03 suite, spot-check the transaction
and fail-closed boundaries, and verify the preserved historical identities. No further
implementation or repair cycle is authorized by this handoff; material contradictions or
review findings require the separate owner/coordinator process.
