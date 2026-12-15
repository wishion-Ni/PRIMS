# Evidence — R1-I01-L1-CR-A01 (Bounded L1 Interface Revision, `wp01-i1/6`)

**Status:** implementation candidate, not accepted, not frozen, not re-pinned.
**Authorization:** R1-I01-L1-CR-A01 (CR-L1-01..05 only), 2026-12-15 JST.
**Branch:** `task/R1-I01-L1-CR01-05` (authorized publication branch).

## 1. Identities

| Item | Identity |
|---|---|
| Starting integration baseline | `e06873f1738158e3f06c6416a7e2a4ed19414d6c` (tree `809e77a8772d362e849fa0090865a558c88c33e4`) |
| Authoritative main merged (governance only) | `16908d88a6b985f4fe2b8f3cf0caa5a3345acf3b` |
| Governance merge commit | `9e1ee0d3f76b62e4ea24a492917569d66cb7caeb` (tree `74f6ee1c66507d7c7d8bd6d010fcf8d037f2fe3c`) |
| Implementation commit | `1ea4253362e153d1f112ccf2c63f95165466d555` (tree `518ea01680c78a2de1c0e6b1249ec1abd6782315`) |
| Claim blob verified at start | `5d7af144f004c7569805964304e3ec19fc3efb23` |
| Interface candidate | **`wp01-i1/6`** (unfrozen) |
| Previously frozen interface | **`wp01-i1/5`** (unchanged; no re-pin) |

Only the authorized `CR-L1-01`–`CR-L1-05` service/store/contract changes and
their WP01 tests/evidence are present. No WP02 `prims.ai` bytes, WP03 service
implementation, WP04 merge, Foundation architecture, provider/network,
real data, dependencies, host/global configuration, migration framework,
freeze/re-pin, or main/integration merge is included.

## 2. CR implementation matrix

| CR | Implementation | Targeted coverage |
|---|---|---|
| CR-L1-01 | `PrimsFacade` now delegates the 16 existing WP02/WP03 methods to `prims.service.request`, `prims.service.review` and `prims.service.admission` by exact function name. Absent target module/function still raises typed `NotImplementedYet` with the registry owner/checkpoint; internal import/implementation exceptions propagate. `get_held` forwards `request_id`; `prims.store.held.view_for_request` provides the explicit request-to-held lookup and denies missing, foreign, unmatched or ambiguous requests. `dispose_held` continues to use the existing store held disposition mechanism through its owner target. | `FacadeDelegationTests` (16 delegation calls, absent modules/functions, internal errors), `HeldRequestMappingTests` (unique match, no request-as-held-id substitution, unmatched and ambiguous denial). |
| CR-L1-02 | Added immutable `request_outcome` table bound to exact request, attempt, domain, store instance and lineage, with finite approved outcome/error-code values, commit provenance and atomic state/transaction checks. `not_sent` is dispatch-only; `rejected`/`held`/`committed` are ingest-only and require a stored raw response; `committed` requires the proposal. Trigger refuses overwrite/duplicate outcomes; generated immutable/no-delete/sequence triggers apply. Dispatch/ingest kernel effect scopes include only the new insert; dispatch's blanket INSERT restriction now permits only `request_outcome`. | `OutcomeTableSchemaTests` (all four outcomes, premature/mismatched/duplicate/immutable refusals, exact binding, committed proposal requirement, error-code finiteness), `KernelEffectPermissionTests` (dispatch/ingest insert allowlist and no update/other inserts). |
| CR-L1-03 | `ContextSource.captured_at` is optional by omission through a typed base/subclass (`total=False` extension); no null, fabricated timestamp or canonical disclosure-byte change was introduced. `ReviewBatch` now carries `unresolved` and the accepted `UnresolvedMention` shape (`mention`, `anchor`, `reason`, `candidate_ids`). Added the bounded `INTERVAL_CHECKS_UNAVAILABLE` safe locator for future WP03 fail-closed handling. | `ContractL1Tests`; WP02 `test_context_builder` CK-2 and historical context/vector tests remain green. |
| CR-L1-04 | Removed the blanket `DECISION_ACTIVE_APPROVAL` rejection abort. A scoped `group_decision_reject_approvals` trigger invalidates only active approvals of the rejected group in the same transaction. `review_reject` effect scope includes `approval` for the trigger; direct callback approval INSERT/UPDATE remains denied. Unrelated groups and consumed approvals are not touched. | `ReviewRejectKernelTests` (real authorized `run_operation('review_approve')` then `review_reject`), `ReviewInvalidationScopeTests` (two groups; only rejected group's active approval changes), updated REL-04 regression and trigger-drop expectation. |
| CR-L1-05 | Added `facade.get_relation(actor, domain_id, relation_id, revision=None)` and `records.relation_view`/`get_relation`, preserving read authorization, exact historical revision and scope. Record/relation views now expose exact accepted field-evidence anchors (`start`, `end`, `quote`, `digest`) and operation anchors when persisted; absent anchors remain absent/empty, never invented. | `RelationReadTests` (historical/current revision, exact anchors, pinned subject/object, unauthorized/foreign/missing denial, absent anchor evidence/operation anchors). |

## 3. Public contract and interface changes

- `INTERFACE_REVISION` and contracts docstring: `wp01-i1/6`.
- The 16 WP02/WP03 facade methods are now facade-implemented delegation
  methods; their target modules are still absent in this candidate and the
  runtime result remains typed `NotImplementedYet` until WP02/WP03 implement
  them. No business logic was added to WP01.
- `get_held` interface registry documents the explicit unique
  `request_id -> held_id` lookup via `prims.store.held.view_for_request`.
- `reject_group` interface registry documents same-transaction invalidation
  of the rejected group's active approvals.
- `ContextSource.captured_at` moved from required to optional (omitted when
  unavailable), `ReviewBatch.unresolved` added, `UnresolvedMention` added as
  the accepted shape, and `INTERVAL_CHECKS_UNAVAILABLE` added.
- `get_relation` added; record/relation evidence views gained additive
  `basis`, exact `anchor`/`anchor_digest`, context fields when stored, and
  `operation_anchors`.

No new competing error registry or unrelated public contract was added.

## 4. Schema identity and exact DDL delta

Historical frozen `/5` physical identity:
`sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
(51 STRICT tables, 30 indexes, 244 triggers).

Candidate `/6` physical identity:
`sha256:5d6b1e0f0e9d474731d85dea5ad4a0858ecd6cddb1940acd35f7a95c8fb2279c`
(52 STRICT tables, 31 indexes, 249 triggers).

`SCHEMA_VERSION` remains `1`; the frozen `/5` digest remains historical and
is not silently accepted. A store carrying the old digest is refused by the
existing fail-closed open check (`STORE_SCHEMA_UNSUPPORTED`, stage `ddl`)
without modifying the store. Only freshly created synthetic stores can carry
the new identity. No I-2 migration framework, in-place migration or old-store
rewrite was added.

Exact additions/changes:

1. New table `request_outcome`:

```sql
CREATE TABLE request_outcome (
  request_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('not_sent','rejected','held','committed')),
  error_code TEXT CHECK (error_code IS NULL OR error_code IN ('REQ_CONTEXT_STALE','REQ_BINDING','REQ_SOURCE','RESP_STRUCTURE','RESP_SCHEMA','RESP_SOURCE_INTEGRITY','RESP_DOMAIN','NO_REVIEWABLE_GROUP','REC_OLD_LINEAGE','REC_ATTEMPT_NOT_FOUND')),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (request_id, attempt_id),
  FOREIGN KEY (domain_id, request_id) REFERENCES proposal_request(domain_id, request_id),
  FOREIGN KEY (attempt_id) REFERENCES request_attempt(attempt_id),
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id),
  CHECK ((outcome = 'committed') = (error_code IS NULL))
) STRICT
```

2. New index:
   `CREATE INDEX held_response_claimed_request ON held_response(claimed_request_id)`
   (supports the explicit request-keyed held lookup).
3. New triggers:
   - `request_outcome_insert`: exact request/attempt/domain/instance/lineage
     binding, commit provenance, dispatch/ingest transaction-kind split,
     attempt state/raw-response requirement, duplicate refusal, and committed
     proposal requirement.
   - generated `request_outcome_no_delete`, `request_outcome_immutable`,
     `request_outcome_created_seq`.
   - `group_decision_reject_approvals`: scoped active-approval invalidation
     after a rejected group decision.
4. Removed abort clause from `group_decision_insert`:
   `DECISION_ACTIVE_APPROVAL` no longer blocks rejection; the scoped trigger
   above performs the required invalidation atomically.

Historical admission receipt digest remains
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`.
Historical canonical vectors, PIN-01 semantics, DC-02/DC-04, authority,
transaction, receipt and Journal behavior are unchanged.

## 5. Verification

Executed on 2026-12-15 JST with the managed Python runtime, UTF-8 explicit,
and fresh synthetic lab roots outside the worktree.

| Check | Result |
|---|---|
| New focused L1 tests (`tests.wp01.test_l1_revision`) | **20 PASS, 0 FAIL, 0 ERROR, 0 SKIP** |
| Full WP01 suite (`python -m unittest discover -s tests/wp01 -t .`) | **523 PASS, 0 FAIL, 0 ERROR, 0 SKIP** |
| Full WP02 suite (`product/tests/wp02/run_tests.py`) | **392 PASS** |
| Governance suite (`python -m unittest discover -s tests`) | **55 PASS** |
| Context structural validation | **OK: 30 requirements, 12 decisions, 19 tasks** |
| Schema digest | `sha256:5d6b1e0f0e9d474731d85dea5ad4a0858ecd6cddb1940acd35f7a95c8fb2279c` |
| Admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` (unchanged) |
| Old `/5` digest fail-closed test | Passed (`STORE_SCHEMA_UNSUPPORTED`, stage `ddl`, bytes unchanged) |

The WP01 total includes the new 20-test L1 module; baseline was 503 passing
tests. Historical evidence files were not modified.

## 6. Changed paths

- `product/prims/core/contracts.py`
- `product/prims/service/facade.py`
- `product/prims/service/records.py`
- `product/prims/store/held.py`
- `product/prims/store/kernel_guard.py`
- `product/prims/store/schema.py`
- `product/tests/wp01/test_bd02.py`
- `product/tests/wp01/test_repair_rp01.py`
- `product/tests/wp01/test_review_regressions.py`
- `product/tests/wp01/test_l1_revision.py`
- `product/tests/wp01/EVIDENCE_R1-I01-L1-CR-A01.md`

Historical test expectations were changed only where the authorized L1
revision necessarily changes them: the interface revision assertion (`/6`),
the schema digest oracle (old `/5` digest recorded in the comment), and the
REL-04 rejection expectation (auto-invalidation and the replacement trigger
as the forcing rule).

## 7. Deferred obligations and limits

- CR-L1-06 interval tables, D-03/IV-T actual interval semantics and any
  interval/actual-use enforcement remain deferred; the future WP03 service
  must fail closed with `GROUP_SEMANTIC` and the safe locator
  `interval_checks_unavailable`. No interval validation was skipped or
  silently weakened.
- WP02/WP03 service implementations remain absent. Their future code must use
  the new table, delegation targets, held lookup, unresolved shape and
  rejection/approval path per the approved L1 mapping; this candidate does not
  implement those services.
- OD-1 unresolved mentions remain top-level source-grounded payload data.
  Human confirmation through `edit_group`/a new proposal revision and no
  independent resolved-mention lifecycle remain future WP03 behavior.
- RD-05 durable mapping is provided by `request_outcome`; the future WP02
  implementation must create outcomes only at the approved final stages and
  must return `request_consumed` for late/duplicate responses without adding
  a new terminal row.
- No freeze, re-pin, full WP02/WP03 acceptance, L2/RV-04, product merge,
  I-2 migration, real data, provider activation or release is claimed.

## 8. Handoff

**Recommendation: READY FOR TARGETED INDEPENDENT I-1 REVISION REVIEW.**
The frozen `wp01-i1/5` and historical evidence remain unchanged. This is an
unfrozen `wp01-i1/6` candidate on the authorized task branch only; remote
publication/readback is verified after this evidence commit and reported in
the task handoff.
