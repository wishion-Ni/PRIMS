# R1-I01-A02-BD02 | Kernel boundary candidate

## B0 acceptance matrix fixed before product edits

Base 95827164c43621826852a8c0f6f5aa427f0db36d, tree 36566a487b1dac35644cdb967436c24f3095b174.
Owner dispatch and A02 reservation at main 1138c8f581680ff02bd8cbdce5b67c0d799f3cb1 supersede
the A01 packet pointer. Registration 9430790, engineering plan 402cc5b. Synthetic evidence only.
R03 remains independent historical evidence. New test names below are in test_bd02.py unless qualified.
Negative writes require a fresh connection or reopen comparing committed effects, operations, receipts
and seals. A missing interface alone or an unexecuted probe cannot satisfy a case.

| BD | R03 source or retained suite | Test and criterion |
|---|---|---|
| T01 | pc1other | test_t01 matched propose-only denied uniformly, no digest or effect |
| T02 | pc1other | test_t02 unmatched denied to non-owner and owner without read, authorized owner succeeds |
| T03 | pc1other | test_t03 matched read+propose, replay, changed conflict, separate ID, immutable hold and attempt, no resend |
| T04 | pc2 | test_t04 current read before history, changed payload and all representable states, capture and admission |
| T05 | pc2 | test_t05 first capture without read, restore read for exact replay, lookup and conflict |
| T06 | lifecycle | test_t06 both callbacks, close, reopen, lock and nesting, no inner or outer commit |
| T07 | lifecycle | test_t07 detached direct and iterated results, expired access, positive query |
| T08 | protocol, guardcases | test_t08 scoped effects and swallowed refusals, cached SQL, RP02 R0202 control, scripts and seal tests |
| T09 | outcomes | test_t09 ingest, actor_create, capture x before, after, before-dark, after-dark, log. One commit at most, truthful result and actual durable rows |
| T10 | outcomes | test_t10 begin through seal, read and rollback faults, reusable or isolated |
| T11 | outcomes and CO-1 | test_t11 unknown through facade, journal and CLI, original ID, authorized reconciliation only |
| T12 | admbind, bind | test_t12 sequence, instant, kind, domain and ID mutation cannot rebind |
| T13 | bind | test_t13 and RP01/RP02 admission cases, strict revision, nested payload, scope, digest and receipt ID |
| T14 | admbind | test_t14 four profiles, row identity, bytes, digest, authorized replay, verify and historical vector |
| T15 | consumer | test_repair_rp02.ConsumerProbe with synthetic request, dispatch, ingest, held, candidate, review and admission |
| T16 | new-rp02_probe | rp02_probe.py all 51 historical checks, zero defects |
| T17 | wp, gov, growth | full WP01 and governance, vectors, PIN-01, DC-02/04, CO-1, lifecycle, projection, query plans, targeted growth |

## Candidate and disposition

Tested code and tests at 5292403ad382828a1a3d45c781d0c44c195d5770,
tree 79f50beb821f3ec22c25435bbb693b8644d248df, single parent equal to the base above.
The direct child adding only this report is the delivery on
`task/R1-I01-A02-kernel-boundary`. The handoff records that child's SHA and tree.
The A01 branch remains at the base. No main merge. Implementer evidence only.
Interface `wp01-i1/5` replaces the unfrozen /4 candidate and remains unfrozen.

| Decision | Implemented rule |
|---|---|
| BD-O1 | Current read and propose for held disposition, plus genesis Owner for unmatched evidence. |
| BD-O2 | Central operation policy preserves the registered capability, administrative Owner checks and current read before historical state, digest comparison or receipt access. Lookup checks read before existence. Authorized conflicts remain specific. |
| BD-O3 | Scoped existence check permits a capture-only first write. Historical denial is distinguishable from that success. |
| BD-O4 | held_dispose retains operation-ID idempotency. Distinct IDs may record distinct dispositions without modifying the hold or resending. |
| BD-O5 | Unknown means reconcile the original ID and payload. No ordinary retry, replacement or automatic resend. |
| BD-O6 | Restricted effects and kernel-owned identity, unchanged wire profiles and physical schema. |

## Ownership and consumer contract

- The facade holds an opaque Store token. Close through the facade. The internal coordinator owns
  the live connection, writer lock, transaction state, seal, settlement and invalidation for operations,
  system writes and coordinated reads. Genesis stays separate. Nested entry, active close or reopen,
  SQL controls and out-of-scope effects are refused. A caught guard refusal cannot salvage a commit.
  The SQLite Authorizer remains active. Per-domain projection checks remain in force.
- Registered procedures still own domain-specific business SQL. This boundary assumes trusted
  procedures using the supported interface. It provides no arbitrary Python isolation.
  Use `run_operation(store, spec, body)` with a single context exposing seq, operation_pk,
  policy_revision, now/now_s, detached admission payload, marker, x and restricted conn.
  execute/executemany return detached rows with iteration and fetch methods. Statement access expires
  when the callback exits. No raw cursor, session, transaction control or Store lifecycle is supplied.
- WP02 uses `run_system_transaction` with a callback taking (db, seq, now). Request, dispatch and
  ingest require propose. External transmission still requires route-specific ai_egress and disclosure
  checks. The synthetic consumer includes an actual review_defer write. No provider is involved.
- Return effect facts only. Capture supplies source_id and revision, plus base_revision for correction.
  Manual supplies record_id, revision, revision_id, source_id and catalog_version. Local uses
  kind-specific fields, e.g. held_id and decision. WP03 admission supplies proposal, context_digest,
  authority_binding_digest, records, relations, source_links and unanchored_evidence.
  The kernel retains canonical bytes, scope, policy, profile, keys, sequence and time. It builds the
  wire receipt, checks effect bindings and verifies provable operation, commit and receipt relationships
  during retrieval and integrity checks. Kernel-only admission fixtures do not establish full admission.
- Settlement distinguishes committed (confirmed acknowledgment), verified_no_effect (applicable
  failure semantics) and unknown. Exceptional completion compares sealed commit identity and
  operation/receipt or request, attempt and held evidence. An unresolved session is isolated until
  close and reopen. OP_UNKNOWN_OUTCOME is nonretryable, with CLI exit 6. DraftJournal.reconcile
  and `journal-reconcile --draft-id` require authorized evidence. Only a matching completion
  acknowledges the draft. Confirmed absence allows the original submission again. Otherwise the draft
  remains pending and outside ordinary replay. CO-1 restart handling remains covered.

## Execution results

| Fixed cases | Implementer result |
|---|---|
| BD-T01, T02, T03 | PASS each. Matched and unmatched denials and positives, replay, conflict and retained evidence. |
| BD-T04, T05 | PASS each. Historical denials, authorized recovery and first-write distinction. |
| BD-T06, T07, T08 | PASS each. Both consumer types, scoped SQL, detached rows, expiration and refusal handling. |
| BD-T09, T10, T11 | PASS each. All 15 settlement combinations, cleanup or isolation and reconciliation through journal and CLI. |
| BD-T12, T13, T14 | PASS each. Identity and payload binding, four receipt profiles, historical digest and rehashed sequence mismatch detection. |
| BD-T15 | PASS. Synthetic ConsumerProbe including review and the bounded admission path. |
| BD-T16 | PASS. rp02_probe.py ran all 51 assertions with 0 DEFECT. |
| BD-T17 | Regression passed with one environment skip. Hard-link portability remains unverified. |

CPython 3.12.16 and SQLite 3.54.1. WP01 unittest discovery ran 484 cases, 483 passed
(468 retained and 15 new), zero failures or errors. The sole skip was
`test_hardlinked_database_alias_is_refused`. A separate synthetic hard-link creation returned
PermissionError (WinError 5). Alias refusal on this host is NOT_RUN. Governance discovery passed
55/55. Context validate passed (30 requirements, 12 decisions, 19 tasks). R1-I01 check showed
proposed with no prerequisite holds. Build produced 399955 UTF-8 bytes without truncation and
21 verified source fingerprints and blob identities. Readiness does not grant implementation authority.

Canonical tests and vectors, PIN-01, DC-02, DC-04, CO-1, lifecycle, candidate coverage, query
plans and projection regressions ran in WP01. No historical test names were dropped.
Physical schema v1 recomputed from unchanged DDL matches
`sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`.
Executing the actual DDL yielded 51 STRICT tables, 30 indexes and 244 triggers. Fresh synthetic
writable, read-only and writable reopen checks matched DDL and connection settings
(isolation_level None, foreign_keys 1, WAL, synchronous 2, trusted_schema 0, recursive_triggers 1).
STRICT, JSON and FTS5 trigram available. Historical admission receipt remains
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`.
Canonicalization, historical vectors, schema sources and pins unchanged.

### Test adaptations and limits

- Test support owns session observation and injected faults. Authority, capture Unicode, CO-1 child,
  scale, records/query/CLI, review, lifecycle, both repairs, both growth scripts and the RP02 probe
  use test-only access where needed. Lifecycle and transaction assertions still inspect durable state.
  Raw transaction faults are injected through test support. Missing methods do not count as refusals.
- RP01/RP02 callbacks now return facts, with protected-field tampering tested explicitly.
  System rollback uses a permitted ingest effect followed by an exception or duplicate instead of
  unrelated actor writes. The probe enforces its 51-case count. R0207 stages a copy with a genesis
  role trigger removed. T14 deliberately corrupts a fixture and restores its trigger. These staged
  checks are separate from the unchanged production DDL checks above.
- RP01 projected typed identifier cost stayed at 6400 VM steps for 1000 and 4000 unrelated rows,
  rising from 6400 to 24400 for 600 to 2400 shared matches. RP02 repeated claims at 4/16/32
  cost 100/300/600 steps and projection at 2/8/32 domains cost 600/3100/12300. The 200-capture
  sample averaged 2360 steps per capture against 2318 previously recorded. These are targeted
  observations only. Full 100k and 500k benchmarks, installation, physical power loss and production
  data checks were NOT_RUN.

Deferred unchanged — IV-T, DC-01, DC-03, LN-T, full I-2 recovery and migration, request-keyed
held lookup, multiple-disposition business semantics, route-bound egress, full admission,
approval/group digest recomputation, complete scientific catalog lowering, Chinese short queries,
pagination, 500k verification and all six release gates. Unimplemented service methods remain
unimplemented. No freeze, integration or acceptance. Independent BD02 acceptance is pending.
