# R1-I01-A02-BD02-RP01 | Journal durability

## Candidate and authority

Codex Foundation implementer evidence for BD02-R01-01 only. Synthetic DEV stores.

| Revision | Git object |
|---|---|
| Reviewed parent | `a0ef01e9dbbdc86da3c42a0f8dc999b48eecdc55` |
| Parent tree | `c215a901d2ad455d95ed0fe654c6210f80d81ea1` |
| Main authority, read separately | `9c3a4a3d2340862059eecf5ee538c7171fbf7046` |
| Tested implementation and tests | `85f785bd0787d44c88560d11bb3f20ba9675a5b4` |
| Tested tree | `9449e90630cbf9901e87b0fd81ae2ebaec8af63c` |

The delivery is the direct child adding only this report on `task/R1-I01-A02-kernel-boundary`.
The handoff supplies that child's SHA and tree. The A02 repair authorization in
`development/R1_IMPLEMENTATION_CLAIMS.json` governs over the historical A01 task pointer.
No main merge. Interface `wp01-i1/5` remains unfrozen.

Independent BD02-R01 remains HOLD at the reviewed parent. It recorded 16 of 17 criteria
passing, T11 failing, 0 P0 and 1 P1. Its WP01 483 passes and one environment skip,
55 governance passes, 51 historical probe passes and 15 transaction cases remain
historical evidence. This candidate requires targeted independent BD02-R02.

## Original reproduction and repaired behavior

The parent submitted before it durably distinguished an attempt from an untouched draft.
A missing or torn unknown marker exposed a pending draft. The same external synthetic
harness ran on the parent and repaired client. Each row used a separate store, injected
the original COMMIT/readback error, ran the actual CLI, then launched a new Python
process for ordinary replay. Counts below come from separate SQLite connections.

| Actor and fault | Marker | Parent exit / replay count / source count | Repair exit / replay count / source count |
|---|---|---|---|
| Owner before-dark | normal | 6 / 0 / 0 → 0 | 6 / 0 / 0 → 0 |
| Owner before-dark | ENOSPC | 70 / 1 / 0 → 1 | 6 / 0 / 0 → 0 |
| Owner before-dark | short | 6 / 1 / 0 → 1 | 6 / 0 / 0 → 0 |
| Owner after-dark | normal | 6 / 0 / 1 → 1 | 6 / 0 / 1 → 1 |
| Owner after-dark | ENOSPC | 70 / 1 / 1 → 1 | 6 / 0 / 1 → 1 |
| Owner after-dark | short | 6 / 1 / 1 → 1 | 6 / 0 / 1 → 1 |
| Capture only before-dark | normal | 6 / 0 / 0 → 0 | 6 / 0 / 0 → 0 |
| Capture only before-dark | ENOSPC | 70 / 1 / 0 → 1 | 6 / 0 / 0 → 0 |
| Capture only before-dark | short | 6 / 1 / 0 → 1 | 6 / 0 / 0 → 0 |

For the two faulty capture-only cases, operation, receipt and seal counts each went
from 3 to 4 on the parent. All three stayed at 3 after repair. Exit 70 was CLI_INTERNAL.
Every repaired row preserved exit 6, OP_UNKNOWN_OUTCOME, the original operation ID,
draft ID and reconciliation requirement. The committed regression adds marker fsync
failure to all three groups and checks actual invocation of each fault.

## Transition contract

The file remains checksummed, bounded per JSONL record and append-only. A v2 draft
carries the original request and exact store, instance, lineage, domain and actor IDs.
Request actor and domain must agree with the binding. Capture is the fixed operation kind.
Only the Store can establish a commit or authorize access to its historical evidence.

| Event | Client action and restart rule |
|---|---|
| Stage | New v2 draft is pending. No Store call. Distinct operation IDs remain independent even for identical text. |
| Submit or explicit replay | Check eligibility under exclusive lock. Append a complete intent including LF, check the write count, fsync and compare bytes before calling capture. Unresolved intent means reconciliation_required. |
| Intent failure | Zero business calls. A readable intent requires reconciliation. If no intent was established the genuinely unsubmitted draft can still be submitted explicitly. |
| Unknown or interrupted callback | No ordinary replay. An extra unknown marker is diagnostic only. A failed marker cannot replace the original result. |
| Confirmed commit | Return the committed receipt even on journal failure. In that case report journal_persisted=false and reconciliation_required=true. The unresolved intent stays outside replay. |
| Verified no effect | Only a completed retry record restores eligibility. Failed persistence retains the original error code and requires reconciliation. Typed refusals requiring attention stay out of replay. |
| Reconcile | Match the open Store and caller binding. Use current authorized get_operation on the original scope. Matching completed evidence acknowledges the original. Exact not_found allows a separate explicit retry. Denial, mismatch, contradictory or insufficient evidence cannot enable submission. |

Draft, acknowledgment and retry publication use a checked one-byte LF after syncing
and reading back the checksummed body. A failed sync can leave the entire body visible.
The parser ignores unterminated bodies, and a later append invalidates the fragment
before separating it. The LF itself can be lost on storage failure, suppressing that
transition. Before any business call the intent sync covers the preceding LF as well.
The reader never truncates or repairs a damaged entry. The former arbitrary record
writer is private to the transition paths.

Legacy v1 drafts without an acknowledgment, including old pending and retry states,
require reconciliation because the earlier writer could have lost terminal evidence.
Existing acknowledgments do not authorize historical disclosure. An unresolved draft
blocks every sibling with its scoped operation ID. After absence, the original retry
takes precedence over pending siblings, including a changed payload staged earlier.
The authorized Store continues to enforce idempotency and changed-payload conflict.

Supported use is one local file with cooperating v2 writers. An OS lock covers each
mutation, including eligibility checks, callback and settlement, or lookup and recording.
Competing handles, reentry and a separate process were refused with STORE_LOCKED.
Diagnostic reads do not reserve work. No mixed-version writers, live file replacement,
separate journals for one submission, distributed locking or automatic resend.

## Fault and regression evidence

All rows below executed on the tested implementation. Test names in the first seven
rows refer to `test_journal_rp01.py`.

| Case | Result |
|---|---|
| test_original_dark_matrix | PASS, 12 combinations with separate CLI replay and reconciliation processes. Complete Store snapshots unchanged by replay. Capture-only lookup denied. |
| test_failed_intent_never_calls_business | PASS, ENOSPC, partial write, missing last byte, fsync error and false full count. Zero callbacks, unchanged rows, original request recovered. |
| test_exit_immediately_after_intent | PASS, child exited 19 before Store submission. Restart did no work. Authorized miss followed by separate same-ID submission succeeded. |
| test_known_commit_survives_lost_ack | PASS, five faults on both acknowledgment and reconciliation, including missing delimiter. Supplied and generated IDs, committed receipt, zero ordinary replay, exact recovery. |
| test_no_effect_requires_complete_retry_transition | PASS, five faults on both retry paths. No effect, no eligibility after failed publication or unrelated append. Explicit retry preserved the digest. |
| test_same_scope_duplicates_and_exclusive_use | PASS, binding mismatches, competing writers, duplicate exclusion, original retry, changed conflict and exact replay. One source. |
| test_legacy_and_inconclusive_evidence | PASS, legacy pending, retry and unknown, missing and contradictory lookup, lookup errors, authorized completion and absence. |
| BD-T11, BD-T09, CO-1 and new tests | 35/35 PASS. CO-1 children also exited inside a transaction and after commit before ack. Recovery now first asserts zero blind replay, then authorized lookup and exact receipt or explicit retry. |
| Original transaction outcomes | 15/15 PASS in BD-T09. Ingest, actor creation and capture each exercised before, after, before-dark, after-dark and log faults. |
| WP01 discovery | 491 run in 138.063 s, 490 passed, 0 failures or errors, 1 skip. All 484 historical names retained. Includes BD02, consumer, vectors, PIN-01, DC-02, DC-04, lifecycle, projection and query checks. |
| Historical rp02_probe.py | 51/51, 0 DEFECT. Output matched the preserved independent probe log. |
| Governance discovery | 55/55 PASS. |
| Context | Full R1-I01 build at parent, 399928 UTF-8 bytes, 21 fingerprints and Git blob identities verified. Validate passed for 30 requirements, 12 decisions and 19 tasks. Status and check show proposed, no prerequisite holds. |

CPython 3.12.16, SQLite 3.54.1. Recomputed physical schema
`sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
and historical admission receipt
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`.
BD-T14 checked actual schema on writable, read-only and writable reopen. No changes
to coordinator, authority, authorizer, receipt assembly, canonicalization, schema or fixtures.

## Limits and disposition

Hard-link creation independently returned PermissionError (WinError 5).
`test_hardlinked_database_alias_is_refused` was skipped, alias behavior NOT_RUN.
Actual child exits and fresh readers tested process recovery on Windows. Write, sync and
SQLite faults were injected. Physical power loss, storage firmware, directory persistence,
loss of previously synced data, hostile modification and other platforms were NOT_RUN.
No full 100k/500k benchmarks, installation, production data or provider operations.

All previous deferred obligations remain, including IV-T, DC-01, DC-03, CK-2, AK-T,
LN-T, I-2 recovery and migration, request-keyed held lookup, multiple dispositions,
route-bound egress, full approval and admission, scientific catalog lowering,
Chinese short queries, pagination, installed verification, RV-04 and all release gates.
No self-acceptance, interface freeze or integration. Further material failure goes to
Project Control for reassessment.
