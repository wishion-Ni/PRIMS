# R1-I01-A01-RP02 — Owner-authorized invariant-driven foundation repair after review R1-I01-R02

Status: **implementer claim, not accepted.** This supplement records the repair of the nine blocker groups of
independent review R1-I01-R02 (verdict *HOLD FOR BOUNDED I-1 REPAIR*). It does not accept, freeze or merge I-1,
and it starts no I-2 work. Everything here is synthetic: no research data, provider call, credential or host detail
is involved. The review artifacts and review worktree were read, never modified. Earlier evidence
([`EVIDENCE_R1-I01-A01.md`](EVIDENCE_R1-I01-A01.md), [`EVIDENCE_R1-I01-A01-RP01.md`](EVIDENCE_R1-I01-A01-RP01.md))
is preserved. This is the third critical candidate revision.

## 1. Identity

| Item | Value |
|---|---|
| Task | R1-I01-A01-RP02 (claim `R1-I01-A01`, repair authorization attempt RP02; Owner approval 2026-12-13 JST) |
| Authority | main / claim publication `4e6a4998f2d7078cb64075bab1a1d54526c6f046` (supersedes `b4ff07d` for authority checks only); not merged into this branch |
| Branch | `task/R1-I01-A01-foundation` (non-force continuation; `5024bd0` stays an ancestor) |
| Reviewed head / tree | `5024bd095dee5ab5c48d01d6b7eb3b4bfe5a0a57` / `9f674c077f4b8210697783cfc7bf523494e15e51` |
| Pins (unchanged) | registration baseline `9430790`; plan `402cc5b`; PIN-01 `9779309` |
| RP02 commits | `c46f985` store layer (R02-01/02/03/05/06/07); `244bea9` service and consumer contracts (R02-04/08/09); `70fb965` regressions and harnesses; `37e2086` envelope-scope re-key; then this evidence |
| Interface revision | **`wp01-i1/4`** (not frozen); changes from `wp01-i1/3` in §4 and the facade docstring |
| Schema | v1 — 51 STRICT tables (plus `sqlite_sequence`), 30 indexes, 244 triggers; digest **`sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`** (recomputed; supersedes `sha256:d3242144…`) |
| Runtime used | CPython 3.12.16 with bundled SQLite 3.54.1; one Windows 11 host |

Schema changes from `5024bd0`: no table, column, key, foreign key or index changed. One CHECK enumeration (WP01-local
operation kinds) gains `held_dispose` (§8). New rules sit in existing triggers:
- `writer_designation_transition`: `DESIGNATION_TXN`.
- `lineage_retirement_update`: `RETIREMENT_SUCCESSOR_SELF`.
- `operation_issuer_insert`: `ISSUER_MIGRATION_EVIDENCE`.
- the generated `commit_seal_insert`: `RETIREMENT_INCOMPLETE`, `LIFECYCLE_ROLE` and `MIGRATION_UNRECORDED`.

## 2. Invariant matrix

Each invariant names the boundary that enforces it and the deterministic cases in
`tests/wp01/test_repair_rp02.py`. Where a write could happen, negatives verify persisted state through a fresh
reopen, never a raised error alone.

| # | Invariant | Enforcement boundary | Negative cases | Positive cases |
|---|---|---|---|---|
| I1 | Fixed operation authority | `run_system_transaction`: capability = `SYSTEM_TXN_CAPABILITY[kind]` (`propose`). A different argument is refused before `BEGIN`. The grant is checked inside the transaction before the callback. | request/dispatch/ingest × `read`/`search`/`capture`/`admit` substituted; read-only actor with `propose` stated; callback never runs | all three kinds with `propose`, omitted or exact; durable after reopen |
| I2 | Current historical-evidence authority | Replay (`run_operation` lookup) and `get_operation`: current `read` **and** the kind's capability (plus Owner for Owner-only kinds) inside the read transaction before any lookup. Uniform denial with empty detail. | revoke `read`; revoke `admit`; revoke both (replay and lookup) | each restored grant returns the identical receipt; a capture-only actor still gets its first acknowledgment |
| I3 | Exclusive kernel transaction ownership | `kernel_guard.KernelGuard` (SQLite authorizer) has three modes: *kernel* (own statements), *body* (callbacks) and *outside*. The authorizer is reinstalled at each mode change, which expires prepared statements. Body mode refuses `TRANSACTION`/`SAVEPOINT`, `ATTACH`/`DETACH`/`PRAGMA` and schema changes. Every mode except *kernel* refuses `commit_log`/`commit_seal` writes. Callbacks get `KernelRows` with no `.connection`. Nested entry is refused by guard state (`NESTED_TRANSACTION`), not by `in_transaction`. A refusal the callback swallows still aborts. After the callback the kernel re-verifies that its own transaction is the open one. | comment- or line-comment-prefixed control; `SAVEPOINT`; `cursor.connection` and store-handle `commit`/`rollback`; store or cursor `executescript`; premature seal; `commit_log` rewrite; `PRAGMA`; `ATTACH`; dropping a guard trigger; rollback + nested facade entry; both primitives | callback exception rolls back cleanly; request → dispatch → ingest → capture in sequence |
| I4 | Truthful outcomes | `_commit` settles a `COMMIT` that raises by reading the store. Committed with its seal → result returned. Still open or absent → `OP_FAILED_NO_EFFECT` / `CAP_NOT_DURABLE` (`reconciliation_required: false`). Unreadable → `OP_UNKNOWN_OUTCOME` (`reconciliation_required: true`). Never retried. | error before `COMMIT` (system, operation, capture); unreadable store after `COMMIT` | error raised after an actual `COMMIT` → success, matching the durable row |
| I5 | Immutable operation/receipt binding | Admission payload validated with exact types before `BEGIN`: exact keys and scope; `prop`/`grp`/`appr` ids; `sha256:` digests; revisions are `int`, not `bool`, in 1..2^53. Digest and a private copy are taken **before** the callback. The receipt is compared to that snapshot with exact type and value. Local receipts must name their own kind, operation id, domain and commit sequence (`RECEIPT_BINDING`). | `True`/`False`/0/−1/2^53+1/1.0/`"1"` revisions; bad ids and digests; `bool` or 0 generation; bad approval id and group key; callback mutation of payload and copy | valid admission and replay; DS-10 receipt digest `85bcb69b…` and operation payload digest reproduce |
| I6 | Lifecycle/issuer consistency | DDL (§1): designation transitions only in lifecycle kinds (`retire` → quiescing/retired; recovery kinds otherwise). The seal requires retirement row ⇔ retired designation at that sequence ⇔ retired store role. No self-successor. An issuer and a `migrate` commit need an applied `schema_migration` row at that sequence matching `schema_version`. | designation change in `manual_create`/`capture`/`grant_issue`/`policy_revise`; retirement row alone (active or quiescing); retired without role; self-successor; issuer without evidence; empty `migrate` | genesis; legal two-stage retirement (then terminal); DC-04 suite; recorded `migrate` with an issuer on a staged copy |
| I7 | Authorized derived processing | `refresh_projection` stays genesis-Owner-only. Per domain it first requires current `read` + `search` there, before reading markers or content. Other domains stay pending and are not counted. | `read` revoked; `search` revoked; restricted; retired; `held` (online-dependent policy) | the authorized domain indexes; re-granted search indexes the pending row |
| I8 | Candidate completeness | Identifier probe `SELECT DISTINCT record_id … ORDER BY record_id LIMIT ?` (covering index, no temporary B-tree). | review dataset (four records, the first with four claims of one value) at limits 2/4/10 | exact id order, class, `matched_value`, truncation and completeness; plan check |
| I9 | Shared consumer contracts | `contracts.proposal_outcome`, `prims.store.held`, the candidate item fields and `contracts.candidate_page` (§4) | group faults never reject the envelope; re-key is envelope scope; unmatched hold is Owner-only; absent hold is a uniform denial; conflicting disposition replay | mixed groups store a proposal; synthetic consumer probe (§5) |

Not claimed: I3 is a transaction-ownership boundary for cooperating Python code, not a sandbox. A callback can
still reach module internals by deliberate reflection.

## 3. Dispositions

The defect on `5024bd0` and the repair were shown by the same script, `tests/wp01/rp02_probe.py`, run on the
reviewed tree (extracted from Git into the lab) and on the repair, using the review's datasets. Totals: **42 of 51
probes DEFECT** on `5024bd0`, **0 of 51** on the repair. The other 9 are legal paths or checks that hold on both trees.

| Group | DEFECT probes on `5024bd0` (of the group's probes) and what they showed | Repair | Regression class |
|---|---|---|---|
| R02-01 (P0) | 6 of 9: `read` passed as the capability, or a read-only actor, committed request/dispatch/ingest | I1 | `R0201SystemTransactionAuthority` |
| R02-02 (P0) | 12 of 15: comment `SAVEPOINT`/`ROLLBACK` ran. Seal then comment-`COMMIT`, `cursor.connection.commit()` or `executescript`, and rollback then nested entry, committed effects while reporting failure. So did an operation's cursor rollback followed by a child capture. | I3 | `R0202TransactionOwnership` |
| R02-03 | 2 of 2: an ingest committed, then was reported `OP_FAILED_NO_EFFECT` | I4 | `R0203TruthfulCommitOutcome` |
| R02-04 | 2 of 3: limit 2 → 1 item, not truncated; limit 4 → 2 items (limit 10 → 4 was already right) | I8 | `R0204IdentifierDeduplication` |
| R02-05 (P0) | 2 of 2: replay and `get_operation` returned receipts after `read` was revoked | I2 | `R0205HistoricalEvidenceAuthority` |
| R02-06 | 4 of 5: `bool`, zero and negative revisions admitted; callback mutation committed `grp_syn_different` | I5 | `R0206AdmissionBinding` |
| R02-07 | 3 of 4: recovery designation in an ordinary transaction; retirement row while active; partial retirement then self-successor | I6 | `R0207LifecycleAndIssuer` |
| R02-08 | 2 of 2: the Owner refresh projected a restricted domain and a domain without `read` | I7 | `R0208DomainAuthorizedProjection` |
| R02-09 | 9 of 9: five DS-10 group faults rejected the envelope; disposition promised a receipt and replay on `ingest`; held view lacked actor/match; candidate fields missing | I9 | `R0209ConsumerContracts`, `ConsumerProbe` |

The review's own probes, copied unchanged into the lab, were also run against the repair:
- `protocol`: every mode is refused, with no held or source row.
- `ddl`: the manual designation, still-active, self and self-partial cases are refused; legal retirement and legal
  pins are allowed.
- `consumer`: the five codes are `blocked`, and the disposition is `run_operation('held_dispose')`. Wrong, `bool`,
  zero and mutated bindings are refused. Replay and lookup are denied after `read` or `admit` is revoked.
- `projection`: refresh indexes 0 rows for the restricted and the retired domain (old run: 1 each).
- `owner`: refresh after a revocation indexes 0 (old run: 1); every other line is identical to the old run.
- `order`: limits 2/4/10 return 2/4/4 items; covering plans; all other lines are identical to the old run.

`syscheck`, `integrity` and `scope` stop at their first step, which the repair now refuses: an unbound local receipt
and a manual designation change. Lab copies that only adjust that step show:
- the read actor refused (`AUTH`/`SYSTEM_TXN_CAPABILITY`, nothing written);
- an issuer on an active primary refused (`COMMIT_DESIGNATION`);
- after-commit success matching the durable ingest;
- replay denied after `read` is revoked.

## 4. Interface revision `wp01-i1/4` (changes from `wp01-i1/3`)

- `operations.run_system_transaction(store, kind, *, actor_id, domain_id, body, capability=None)`: `capability` is
  optional and must equal the kind's fixed capability.
- Kernel callbacks: `ctx.conn` / system-callback `conn` return `KernelRows` (`fetchone`, `fetchall`, `fetchmany`,
  iteration, `rowcount`, `lastrowid`, `description`; no `connection`). Transaction control raises
  `STORE_CONSTRAINT` with rule `TRANSACTION_CONTROL`, `CONNECTION_CONTROL`, `SCHEMA_CONTROL`, `KERNEL_RESERVED` or
  `NESTED_TRANSACTION`. `Store.guard` is new.
- Outcomes: a `COMMIT` error is reported as committed, verified no effect (`reconciliation_required: false`) or
  `OP_UNKNOWN_OUTCOME` (`true`).
- `get_operation` and every replay need current `read` plus the kind's capability. Denial is uniform
  (`CAP_SCOPE_DENIED` on the capture path).
- Admission: exact-type validation and the pre-callback snapshot (I5). `TxnContext.payload` is the callback's
  private copy (admission only).
- Local receipts (`prims.store.local_receipt/1`, and the review kinds that use that physical profile) must carry
  `operation: {kind, operation_id}`, `domain_id` and `commit_seq` equal to their own. The physical local review
  receipt profile is retained with this explicit operation binding.
- `refresh_projection`: per-domain `read` + `search` (I7); the return value is still `{"indexed": n}`.
- Errors: `GROUP_SEMANTIC`, `GROUP_ANCHOR`, `GROUP_REF_UNAVAILABLE`, `GROUP_TRUSTED_CONTEXT` and `GROUP_SCOPE` are
  `blocked` (were `rejected`).
- `contracts.proposal_outcome(envelope_code, {group_id: [codes]})`:
  - an envelope code, including the envelope-scope `GROUP_IDENTITY_MISMATCH`, decides the response;
  - group codes block only their group, and warnings are advisory;
  - a proposal is stored when at least one group is valid; otherwise the result is `held/NO_REVIEWABLE_GROUP`.
- Held responses (`prims.store.held`):
  - `HeldView` = `{held_id, held_state: "held_persisted", reason_code, claimed_request_id | None,
    request_matched, requested_store_instance_id | None, current_store_instance_id, raw_sha256, raw_size,
    received_by, received_seq}`.
  - `received_*` come from the hold's `commit_log` row. Inspection stores persist nothing, so
    `held_non_persisted` stays an ingest outcome (`ValidationResult.outcome`), not a stored view.
  - `HeldDecision` = `{operation_id, actor, domain_id, held_id, decision: discard | fresh_capture, reason}`.
  - `DispositionAck` = `{held_id, decision, operation_id, receipt, replayed}`.
  - `held.view` needs current `read`. A hold whose claimed request is in the domain is visible there. A hold
    with no matched request is Owner-only. Anything else is the uniform denial.
  - `held.dispose` is the kernel operation `held_dispose` (`propose`), idempotent by `operation_id`, with an
    operation-bound local receipt; a replay needs current `read`. It never changes the held row or resends.
  - Facade `get_held`/`dispose_held` stay WP02 stubs whose registry entries now name these kernel calls.
- Candidates: each item adds `aliases` (sorted, active), `matched_value` (the stored value that matched) and
  `ambiguity_flags` (`multiple_matches`, `normalized_match`, `substring_only`). The exact current revision, label
  and aliases are read in the same read transaction. Coverage adds `searched_fields`.
  `contracts.candidate_page(result, query_id=…)` returns `prims.candidate_page/1` with exact item/coverage keys and
  `page.next_cursor: None` (paging deferred, truncation declared).

## 5. Mandatory synthetic consumer probe

`ConsumerProbe.test_wp02_wp03_style_consumer_on_the_kernel` uses the actual kernel and a synthetic route, with no
provider. It shows:
1. an authorized request → dispatch → ingest sequence;
2. a `read` capability and a read-only actor both refused;
3. comment-prefixed `COMMIT` refused (kernel-exclusive ownership);
4. exact candidate snapshot fields (`object_id`, current `revision`, `matched_value`);
5. held identity: a matched and an unmatched hold, with the receiving actor and sequence from `commit_log`;
   unmatched and absent holds are denied to a non-Owner;
6. disposition: idempotent replay, conflicting replay refused, held row unchanged;
7. a bound admission operation and receipt, with the DS-10 digest reproduced;
8. read-gated historical receipt access, denied while `read` is revoked and restored with it;
9. group-level outcome classification.

It ends with a clean `foreign_key_check` and `verify` on the reopened store.

## 6. Verification (this host)

| Check | Command | Result |
|---|---|---|
| WP01 suite | in `product/`: `python -X utf8 -m unittest discover -s tests/wp01 -t .` (with `PRIMS_LAB_ROOT`) | **469 passed**, 0 failed, 0 errors, 0 skipped (441 at `5024bd0` + 28 RP02) |
| Hard-link alias test | `test_review_regressions…test_hardlinked_database_alias_is_refused` | **ran and passed** on this host's lab volume. The review host skipped it with WinError 5, so this is not a portability claim. |
| Intermediate commit | `c46f985` tree (`c3bccee7`) extracted to the lab | 441 passed; 3 design-document fidelity tests `NOT_RUN` there only because the extraction lacks `architecture/` |
| Governance | `python scripts/context.py validate`; `python -m unittest discover -s tests` | OK (30 requirements, 12 decisions, 19 tasks); 55 passed |
| Historical vectors, PIN-01, DC-02, DC-04, CO-1 | part of the WP01 suite (`test_core_vectors`, `test_core_canonical`, `test_schema_dc02`, `test_schema_dc04`, `test_faults_co1`) | 20/20, 20/20, 31/31, 12/12, 26/26 passed |
| Schema digest and actual DDL | `python -m prims.cli schema-digest`; raw SQL against the DDL (`R0207…`, probe) | digest in §1; every rule hit by name |
| Reproductions | `rp02_probe.py` on `5024bd0` and on the repair | 42/51 DEFECT → 0/51 |
| Targeted growth | `rp01_growth.py`, `rp02_growth.py` (below) | bounded, as below |

Growth is measured in deterministic SQLite VM steps. The 100k/500k benchmarks were not repeated.
- **`rp01_growth.py` (projected, limit 20):**
  - store-size columns stay flat (identifier typed 6,400 at 1000 and 4000 unrelated);
  - the shared-value ratio is unchanged (identifier typed 6,400 → 24,400 for 4× shared rows);
  - de-duplication adds about 600 steps to the untyped identifier probe (900 → 1,500, constant).
- **De-duplication (`limit=2`):** 100 / 300 / 600 steps for 4 / 16 / 32 repeated claims on the first record
  (bounded by 32 identifiers per record, independent of store size). The old code took 200 and returned one item.
- **Projection refresh, all rounds:** 600 / 3,100 / 12,300 steps for 2 / 8 / 32 domains (old: 100 / 1,000 / 4,300).
  It stays linear in domains; the increase is the two authority checks per domain.
- **Capture kernel:** 2,318 VM steps per capture (old 2,193, +6%). Indicative wall time on this host is
  3.8–4.2 ms per capture against 2.0–2.1 ms. The difference is statement re-preparation after each authorizer
  reinstall, which correctness requires (§2 I3).

Changed assertions in existing tests, each keeping its invariant:
- `test_store_lifecycle.kernel_txn` (stands in for kernel procedures I-1 does not expose) now runs inside the
  kernel's private section. `raw_refused(…, guard=)` tests a DDL rule from inside that section. The retired-lineage
  loop first asserts that the same write is refused outside the kernel.
- `OperationScope` / `GetOperation`: a capture-only actor's own historical lookup and replay are now denied
  (`CAP_SCOPE_DENIED`, Owner decision R02-05). The original scoping assertions follow after granting `read`.
- The simulated policy revision helper returns an operation-bound local receipt.
- `test_repair_rp01`:
  - `PRAGMA`/`ATTACH` → `CONNECTION_CONTROL`;
  - a raw handle `COMMIT` → `TRANSACTION_CONTROL`, refused before it runs (the deferred FK stays the second line);
  - the successor test now asserts `RETIREMENT_SUCCESSOR_TXN` by name and completes its retirement legally;
  - interface revision `wp01-i1/4`.

No assertion was deleted, and no test was skipped.

## 7. Limitations and later obligations (recorded, not implemented)

- **Kernel guard scope:** it governs SQL through the store connection. It is not a Python sandbox, and asserted
  actors are still not authenticated identities (DS-09 §7.4).
- **Migration path:** the `migrate` issuer/evidence path is reachable only on a scratch staged copy. I-1 has no
  transaction that creates a staging lineage.
- **WP02:**
  - the `ai_egress`/route disclosure recheck at dispatch;
  - the request-keyed `get_held(domain_id, request_id)`: it needs an index on `held_response(claimed_request_id)`,
    a physical index only;
  - at most one disposition per held response would need a disposition record, which SC does not define. Today a
    second disposition needs a new `operation_id` and is recorded as a separate operation.
- **Deferred from the brief (unchanged):**
  - normalized label-key search; full pagination and Chinese two-character retrieval;
  - `effect_pending` visibility and settlement; optional F-09 guards;
  - approval/group digest recomputation; DC-03 recovery authority; LN-T recovery/successor paths; IV-T interval
    semantics;
  - complete WP02/WP03/WP05 services; 500k verification; all six release gates.
- **Still open from RP01 §7:** type-filtered equality cost on highly shared values; Owner transfer and revocation.

## 8. Decisions for owner review (bounded implementation decisions)

- `held_dispose` is a new **WP01-local physical operation kind**: one value added to the operation-kind CHECK,
  `propose` capability, `local` receipt profile. Like the existing local admin kinds, it changes no logical
  contract, key or foreign key. The alternative, keeping `run_system_transaction('ingest')`, cannot honour the
  receipt/replay contract.
- `HeldView.held_state` is only `held_persisted`. A non-persisted hold has no row to view and is reported by the
  ingest outcome.
- The projection authority applies to the Owner as well: the Owner needs `read` + `search` in a domain for its
  content to be indexed.
- Local receipts must bind their operation. This is now enforced for every local-profile kind, including the
  review kinds and test helpers.

## 9. Recommendation

**READY FOR TARGETED INDEPENDENT I-1 RE-REVIEW** of R02-01..R02-09 and the `wp01-i1/4` boundary. This is an
implementer claim: not self-accepted, I-1 not frozen, nothing merged to `main`, no I-2 work started, no provider,
real data, dependency or added expenditure. This was the third critical candidate revision. If independent
acceptance fails again, the approach should be reassessed rather than RP03 dispatched automatically.
