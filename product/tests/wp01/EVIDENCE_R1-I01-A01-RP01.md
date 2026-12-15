# R1-I01-A01-RP01 — bounded repair after independent I-1 review R1-I01-R01

> **Superseded in part by RP02.** This supplement records `5024bd0` (interface `wp01-i1/3`, schema digest
> `sha256:d3242144…`) and stays as historical evidence. The Owner-authorized repair after independent review
> R1-I01-R02 is recorded in [`EVIDENCE_R1-I01-A01-RP02.md`](EVIDENCE_R1-I01-A01-RP02.md): interface
> `wp01-i1/4`, a new schema digest, and new kernel rules that some §4/§6 statements here predate.

Status: **implementer claim, not accepted.** This supplement records the repair of the findings of the
independent review R1-I01-R01 (verdict *HOLD FOR BOUNDED I-1 REPAIR*). It does not accept, freeze or merge I-1,
and it starts no I-2 work. Everything here is synthetic: no research data, provider call, credential or host detail
is involved. The review artifacts were read, never modified.

## 1. Identity

| Item | Value |
|---|---|
| Task | R1-I01-A01-RP01 (repair of R1-I01-A01 after R1-I01-R01) |
| Branch | `task/R1-I01-A01-foundation` (non-force continuation; `0347e52` stays an ancestor) |
| Reviewed head / tree | `0347e523c190a89ea20f95e90fdcd2290652af1b` / `f7fd5e66a7c03a8cbd4ec0def6af3c3afbcfbbf2` |
| Pins (unchanged) | baseline `9430790`; plan `402cc5b`; PIN-01 `9779309`; main / claim publication `b4ff07d` |
| Interface revision | **`wp01-i1/3`** (not frozen); exact changes from `wp01-i1/2` in §5 and the facade docstring |
| Schema | v1 — 51 STRICT tables (plus `sqlite_sequence`), 30 indexes, **244 triggers**; digest **`sha256:d3242144d41315cab018fc82ba39245515f3442cdc155033dbf10eca52614c61`** (recomputed; supersedes `sha256:5e19236e…`) |
| Runtime used | CPython 3.12.16 with bundled SQLite 3.54.1; one Windows 11 host |

Schema changes from `0347e52`: five equality indexes gain a trailing `record_id` column (F-01); two new triggers
(`lineage_retirement_insert`, `operation_issuer_insert`) and new rules in `store_meta_update` and
`lineage_retirement_update` (F-04). No table, column, key or foreign key changed.

## 2. Findings and disposition

| Finding | Severity (review) | Disposition | Where |
|---|---|---|---|
| F-01 candidate completeness under filters | P1 | **Repaired** | `service/candidates.py`, five indexes in `store/schema.py` |
| F-02 typed I-1 interface, operation/receipt kernel, error registry | P1 | **Repaired** | `core/contracts.py` (new), `service/facade.py`, `store/operations.py`, `store/authority.py`, `store/integrity.py`, `store/schema.py`, `core/errors.py` |
| F-03 Store-wide Owner-only authority | P1 | **Repaired** | `store/authority.py`, `store/operations.py`, `store/admin.py`, `service/facade.py`, `service/query.py`, `cli/main.py` |
| F-04 structural transaction integrity | P1 | **Repaired** | `store/schema.py` (DDL triggers) |
| F-05 stale source results | — | **Repaired** | `service/query.py` |
| F-06 match-semantics labels | — | **Repaired** | `service/query.py`, `service/candidates.py` |
| F-07 normalized label key (R-20) | later | **Recorded** (§7) | — |
| F-08 `effect_pending` visibility/settlement | later | **Recorded** (§7) | — |
| F-09 optional BEFORE INSERT immutability guard | optional | **Not implemented; recorded** (§7) | — |
| F-10 approval/group digest recomputation with AK-T and recovery | later | **Recorded** (§7) | — |

## 3. Failing reproductions

`product/tests/wp01/rp01_probe.py` runs the same 17 probes against any tree (cwd = that tree's `product/`,
`PRIMS_LAB_ROOT` set; synthetic stores only, value-free output). The reviewed tree was extracted with
`git archive 0347e52 product` into the external synthetic lab.

| Probe | `0347e52` | repaired |
|---|---|---|
| F-04 issuer row inserted inside a `manual_create` transaction | DEFECT (accepted) | refused |
| F-04 unsealed `store_meta.store_role` change | DEFECT | refused |
| F-04 `store_role` changed under an unrelated (`manual_create`) transaction | DEFECT | refused |
| F-04 unsealed `store_meta.schema_version` change | DEFECT | refused |
| F-04 `schema_version` changed under an unrelated transaction | DEFECT | refused |
| F-03 non-Owner holding `setup_repair` creates a domain | DEFECT (created) | denied |
| F-03 non-Owner holding `setup_repair` creates an actor | DEFECT | denied |
| F-03 `status`/`verify` callable without any actor | DEFECT | actor required, Owner-only |
| F-05 superseded revision returned with no stale/current label | DEFECT | labelled `is_current: false`, exact revision |
| F-06 search item without match basis | DEFECT | `match_basis` |
| F-02 contract codes unregistered (REQ_CONTEXT_STALE, RESP_SCHEMA, GROUP_DUPLICATE_CANDIDATE, ADM_AUTHORITY_REVOKED) | DEFECT (4 of 4) | registered |
| F-02 admission/review kinds without a capability mapping | DEFECT | mapped |
| F-02 boundary stubs take `*args/**kwargs` | DEFECT | typed signatures |
| F-02 kernel has no admission receipt profile | DEFECT | profile + body validation |
| F-01 typed equality (identifier / alias / label), 600 specimens share the value, instruments past the 500th id | DEFECT ×3: 24 of 27 instruments returned, `truncated`/`scan_capped` clear | ×3 complete (19 of 19) |

Result: 17 of 17 probes reproduce on `0347e52`; 0 of 17 on the repaired tree. Earlier in the repair, the new
F-01 test class run against the unrepaired `candidates.py` also failed (12 failures, 2 errors) before the rewrite.

## 4. Repairs and regressions

All regressions are in `product/tests/wp01/test_repair_rp01.py` (40 tests, one class per finding).

**F-01 / F-06 candidates.** Domain, active/current and type filters are applied inside each equality query,
before its `LIMIT`. Each class is read in record-id order with limit+1 (identifier: one ordered probe per scheme,
merged; alias exact and normalized alias key: `DISTINCT` ids; label: current revisions via
`record_revision_label`). The strongest class wins; duplicates are dropped; the walk stops once stronger classes
fill the page plus one. Substring examination keeps the 500 snapshot bound (FTS hits plus the 500 newest pending
records, or a bounded scan of the first 500 records of the requested types). `truncated` (more matches than the
page) and `coverage.complete_within_scope` (false when a bound was hit) are separate; an empty page with
incomplete coverage is never reported as nonexistence. Each item states `match_class`, `matched_field` and
`match_basis` (`exact`, `normalized_key`). The label normalized key is listed in `coverage.unsupported_modes`
(F-07). Regressions cover all the cases the review listed: more than 500 rows sharing an identifier, exact alias
text, normalized alias key or label, each with a type filter, before and after projection; mixed classes,
duplicates and type filters; fewer than a page despite more matches; empty result with incomplete coverage; a
complete exact query with truthful truncation; and a hidden cross-domain twin that never surfaces. The hot-path
plan audit and deferred-FK index tests pass on the re-keyed indexes.

**F-04 structural integrity (DDL).**
- **Issuers:** `operation_issuer_insert` admits a row only when the commit at `created_seq` is `genesis` or
  `migrate`. The generic triggers already require that commit to be current and unsealed, and the existing
  rules still block update and delete. The initial issuer set is unchanged.
- **`store_meta`:** any change of `store_role`, `store_instance_id`, `current_lineage_id` or `schema_version`
  needs an open (unsealed) transaction of a lifecycle kind (`retire` or a recovery kind) (`STORE_META_TXN`).
  `primary → retired` needs a `retire` transaction and that transaction's `lineage_retirement` row
  (`STORE_META_RETIREMENT_UNRECORDED`). A schema advance needs a `migrate` transaction with its applied
  `schema_migration` row (`STORE_META_SCHEMA_UNRECORDED`).
- **`lineage_retirement`:**
  - A new row must come from its own `retire` operation, for the current lineage, with a cutoff before the
    commit and no successor yet.
  - A successor is bound once, by an open lifecycle transaction, later than the retirement itself.
- **Ordering:** the new rules are appended after the existing ones, so the earlier codes
  (`STORE_META_TERMINAL_ROLE`, `STORE_META_SCHEMA`, `REIDENTIFY_KIND`) keep firing first. Retirement stays
  terminal.
- **Regressions** (raw SQL on the actual DDL):
  - issuer insert outside genesis/migration, for six operation kinds and a system transaction;
  - issuer insert or replace after the sealed genesis commit;
  - a second operation scope through an unregistered issuer;
  - unsealed role, schema and isolation changes;
  - metadata changes under five unrelated kinds and under an incident transaction;
  - an unrecorded retirement or schema advance;
  - retirement rows bound to another operation, cutoff or successor;
  - an unsealed successor update on a retired store;
  - replay of the lifecycle sequence (every kind refused on the retired lineage; no re-stamping under the sealed
    retire seq).
- **Positive probes:** genesis and a legal two-transaction retirement. DC-02, DC-04, seal, lifecycle, CO-1 and FK
  suites pass unchanged.

**F-03 Owner-only Store-wide authority.**
- **Who the Owner is:** the actor of the store's genesis operation. `authority.store_owner` reads the first
  commit row and requires it to be `genesis`, with an operation of kind `genesis` whose actor agrees. Anything
  else holds with `OP_HELD`, stage `owner`.
- **What is Owner-only:**
  - `status`, `verify` and `refresh_projection` (facade and CLI) now take a required actor and accept only the
    Owner;
  - `create_actor`, `create_domain` and `install_catalog`, checked inside the transaction after the domain
    grant and before any label lookup, replay, count or effect;
  - `get_operation` for those kinds.
- **Unchanged:** `UNIQUE(label)` stays and still conflicts for the Owner. Domain-scoped administration
  (grants, policy) stays scoped to `setup_repair`.
- **Regressions** use a restricted actor holding capture/read/search/`setup_repair` in D1:
  - `status`/`verify`/projection refused, with one uniform denial across that actor, an unknown id, a
    malformed id and none;
  - hidden, nonexistent and visible labels and domains indistinguishable;
  - actor creation and catalog installation refused;
  - unauthorized replay, conflict and lookup reveal nothing;
  - a same-label "twin" actor holding `setup_repair` and a request field `owner: true` do not establish the
    Owner;
  - every CLI route (`status`, `verify`, `projection-refresh`, `domain-create`, `actor-create`,
    `operation-show`) denies uniformly, and the actor-less forms are usage errors;
  - an ambiguous or absent genesis record holds.
- **Owner paths** for all of these still work.

**F-02 typed interface and kernel.**
- **Typed stubs:**
  - `prims.core.contracts` defines the request and result types. The DS-10 fixture-backed ones are tested key
    for key against `fixtures/core/ds10`.
  - The facade stubs carry DS-09/DS-10 names with explicit typed signatures and keep raising
    `WP_NOT_IMPLEMENTED` with their owner.
  - `facade.INTERFACES` states, for each method: contract section, request/result types, error namespaces,
    authorizing capability, owning kernel primitive and transaction kind, replay rule, required
    identity/revision bindings, owner, and what stays unimplemented.
- **Kernel contracts:**
  - `operations.OPERATION_CONTRACTS` registers the accepted kinds, with capability taken from
    `authority.CAPABILITY_FOR_KIND`. That map now includes `admission → admit` and `review_* → review` (SC
    §4.2); nothing else is granted.
  - Unregistered kinds (genesis, I-2/WP05 lifecycle kinds) and overrides of capability, receipt kind or payload
    domain are refused before any transaction (`STORE_CONSTRAINT`, rules `OPERATION_*`).
- **Receipt profiles:** each kind carries a schema name and a separately defined digest domain;
  `integrity.verify` uses the digest domain.
- **Admission receipt:**
  - Supported through the real `run_operation`. The kernel validates the admission operation payload (exact
    keys, bound to this scope) and the receipt body: exact keys, schema, the kernel-assigned `receipt_id`,
    operation id, scope, `commit_seq`, payload digest, digest profile, group digest, proposal binding and commit
    instant. A mismatch is refused with `ADM_RECEIPT_INTEGRITY` and nothing is written.
  - The DS-10 fixture receipt digest reproduces exactly (`sha256:85bcb69b…`).
  - Replay and lookup are rechecked against current `admit` authority.
- **Transaction protocol:**
  - The kernel refuses to start inside any open transaction (`NESTED_TRANSACTION`).
  - Bodies receive a `KernelConnection` that refuses transaction control.
  - A raw `COMMIT` through the underlying handle fails on the deferred `commit_seal` foreign key, so no body
    commits its own rows.
  - The legal multi-stage flow is request → dispatch → ingest → operation, as four sealed sequential
    transactions.
- **Error registry:**
  - All 29 DS-09/DS-10 codes that were missing are now registered (65 → 94 codes) (the full set extracted from both contract
    documents is checked by the test), including `RESP_DOMAIN` and `NO_REVIEWABLE_GROUP`.
  - `GROUP_REF_NOT_IN_CONTEXT` stays unregistered by design.
  - New outcomes `blocked`, `warning` and `degraded` follow the DS-10 tables.
  - The registry is a read-only mapping with no registration function; redaction is unchanged.
- **No fake admission service:** the admission tests write no records; they exercise only the kernel receipt
  machinery.

**F-05 / F-06 source search.**
- **Items:** every item states the matched `revision`, the source's `current_revision`, `is_current` and
  `match_basis`. A hit from a superseded revision is labelled as that exact historical revision, never as the
  current one.
- **Coverage:** the new `coverage` object is incomplete while projection lags or the scan is capped. An
  unprojected source is reported as pending, not nonexistent.
- **Match basis:**
  - `exact_substring`: confirmed in the stored text;
  - `case_folded_index`: a derived trigram match, with no exact-symbol claim;
  - `exact_substring_scan`: short queries over current revisions.
- **What does not change:** exact-revision access. Authoritative text and digests are not normalized.
- **Cost:** the per-item check is one primary-key lookup each, bounded by the page; there is no pending scan.
- **Regressions:** before and after refresh, short scan, exact revision access, and folded vs exact.

## 5. Interface revision `wp01-i1/3` (changes from `wp01-i1/2`)

- **Owner-only actor argument:** `status(*, actor)`, `verify(*, actor)` and `refresh_projection(*, actor)`
  require an Owner actor. The CLI `status`, `verify` and `projection-refresh` take `--actor`.
- **Stub renames:**
  - `prepare_request` → `request_enrichment`, plus `build_context`;
  - `dispatch_request` → `request_proposal`, plus `cancel_enrichment` and `get_attempt`;
  - `ingest_response` → `store_raw_response` + `decode_response` + `validate_proposal`, plus `get_held` and
    `dispose_held`;
  - `review_edit` → `edit_group`;
  - `approve_group` and `defer_group` → `decide_group`, with `approve` or `defer`;
  - new `open_review`.
- **Typed signatures:** `reject_group`, `reopen_group` and `admit_group` keep their names. I-2 stubs take one
  `request` dict.
- **`find_candidates`:**
  - items add `match_basis`;
  - results add `coverage` {`scope`, `searched_fields`, `searched_modes`, `complete_within_scope`,
    `truncated`, `unsupported_modes`};
  - an empty `type_keys` list is rejected.
- **`search_sources`:** items add `current_revision`, `is_current` and `match_basis`; results add `coverage`.
- **Errors:** 29 new codes and three new outcomes (§4). `run_system_transaction` refuses unregistered kinds with
  a typed `STORE_CONSTRAINT`; it previously raised an `AssertionError`.

## 6. Verification (this host; commands from the repository root unless noted)

| Check | Command | Result |
|---|---|---|
| WP01 suite | in `product/`: `python -X utf8 -m unittest discover -s tests/wp01 -t .` (with `PRIMS_LAB_ROOT`) | **441 passed**, 0 failed, 0 errors, 0 skipped (401 at `0347e52` + 40 RP01) |
| Governance | `python scripts/context.py validate`; `python -m unittest discover -s tests` | OK (30 requirements, 12 decisions, 19 tasks); 55 passed |
| Historical and PIN-01 fixtures | part of the WP01 suite (`test_core_vectors`, `test_core_canonical`, `test_schema_dc02`) | pass |
| Schema digest / pragmas | `python -m prims.cli schema-digest`; pragma read-back tests (incl. `recursive_triggers`) | digest above; pass |
| Reproductions | `rp01_probe.py` on `0347e52` and on the repair | 17/17 defects → 0/17 |
| Bounded growth | `rp01_growth.py` (below) | as below |

Changed assertions in existing tests, each keeping its invariant:
- **Owner arguments** (mechanical): every `status`/`verify`/`refresh_projection` call now passes the store's
  Owner, via the `tests.support.owner_of` helper, or `--actor` for CLI calls.
- **`DomainCreate.test_needs_setup_repair_in_the_named_domain`:**
  - a non-Owner with `setup_repair` is now denied uniformly;
  - the Owner creates the domain;
  - the Owner still needs `setup_repair` in the named domain;
  - the other actor holds nothing in the new domain.
- **`GetOperation.test_lookup_is_scoped`:** a non-Owner's lookup of Store-wide kinds is now a uniform denial
  instead of `not_found`. This is stronger, and still reveals nothing.
- **`Idempotency.test_authority_is_rechecked_before_replay_or_conflict`:** the admin replay recheck now runs
  for the Owner, and a non-Owner is denied.
- **`SystemTransaction.test_rejects_operation_kinds`:** the error is typed instead of an `AssertionError`;
  still nothing runs or is written.
- **Error-family set:** extended in `test_codes_and_detail_allowlist`.
- **Stub tests:** call each stub with signature-conformant inputs.
- **No-reactivation test:** passes a request to the I-2 stubs.

No assertion was deleted, and no test was skipped.

**Bounded growth (deterministic SQLite VM steps per call, `limit=20`).** Rows: queries; columns: unrelated
records / records sharing the queried value (3 instruments share it too). Projected = steady state.

| Projected | 1000 / 600 | 4000 / 600 | 1000 / 2400 |
|---|---|---|---|
| identifier, untyped | 900 | 900 | 900 |
| identifier, `type=instrument` | 5,700 | 5,700 | 21,800 |
| exact alias, typed | 27,300 | 27,600 | 106,800 |
| normalized alias key, typed | 21,400 | 21,800 | 82,700 |
| label, typed | 30,200 | 31,300 | 117,100 |
| substring, typed | 24,700 | 25,000 | 96,800 |
| unrelated exact alias | 9,300 | 9,600 | 9,400 |
| `search_sources` (no hit) | 300 | 400 | 200 |

- **Store size:** every changed path is flat as unrelated records grow fourfold.
- **Shared values:** a type-filtered lookup grows with the number of rows sharing the exact value or phrase
  (about 3.8× for 4×). This is the price of applying the type filter before the limit, because the equality
  indexes carry no type (§7).
- **Untyped identifier probe:** the first growth run showed it walking every shared row (8,300 → 29,900 steps);
  it is now one probe per scheme, each with a limit, and constant.
- **Unprojected stores:** pending-path cost is linear in projection lag (1,603 vs 4,603 pending markers). That
  is the same bound the `201cea7` probe has; RP01 adds one primary-key join per pending marker for the type
  filter. Past 500 pending records, coverage is reported incomplete.

**Performance evidence status.**
- **Superseded:** the 10k/100k candidate and search latencies in the main evidence §5 were measured on
  superseded code for those paths. They are not re-run (per the RP01 instruction); the bounded replacement is
  the growth table above.
- **Not re-measured:** write and seed throughput. Changes on those paths are the trailing `record_id` column on
  five indexes, the spec validation in `run_operation` (constant) and the Owner check on Owner-only kinds.
- **Not run:** 100k and 500k.

## 7. Later obligations (recorded, not implemented)

- R-13: source search maximum 100 and paging (`next_cursor`) for search and candidates.
- R-20 / F-07: a normalized label key index (label key matching is examined-set only and declared in
  `unsupported_modes`).
- F-08: `effect_pending` visibility and settlement.
- F-09 (optional): a BEFORE INSERT immutability guard against `INSERT OR REPLACE` on immutable tables.
  - Not implemented in RP01: it would add one trigger per immutable table and needs per-table key handling
    (including `AUTOINCREMENT` keys).
  - `recursive_triggers` read-back stays mandatory, and connections with it off remain unsupported.
- F-10: approval and group digest recomputation with AK-T and recovery.
- Chinese 2-character retrieval quality before R1 usability acceptance; the 500k benchmark.
- I-2:
  - successor binding on a retired store: a retired lineage admits no commit, so the DDL rule exists but no
    I-1 transaction can bind a successor;
  - a positive `migrate`-path probe for issuer registration and schema advance (needs a staging lineage).
- Cost of type-filtered equality on highly shared values: bounding it by page size needs the type in the
  equality indexes, which is a key change and out of RP01 scope.
- Owner transfer and revocation: no contract exists. Asserted actors are not authenticated identities
  (DS-09 §7.4), so the Owner check is an application boundary, not store access control.

## 8. Decisions for owner review (bounded implementation decisions)

- `create_actor` and `install_catalog` are Owner-only, as Store-wide administration alongside `create_domain`.
  `refresh_projection` is Owner-only because its count spans domains.
- WP02 system transactions are authorized by `propose` (`SYSTEM_TXN_CAPABILITY`). Dispatch disclosure checks
  (`ai_egress`, route-bound) remain WP02's.
- Review transactions use the physical `local` receipt profile: no wire review-receipt schema exists (SC §8.1).
- New code outcomes follow DS-10 §4.2/§8 (`blocked`, `warning`, `degraded`, held/rejected for `REQ_`/`RESP_`).
  The outcomes of codes registered before RP01 are unchanged.
- Contract-derived request types (no DS fixture) are provisional key sets. An owning package changes them only
  through a new interface revision.

## 9. Recommendation

**READY FOR TARGETED INDEPENDENT I-1 RE-REVIEW** of F-01..F-06 and the `wp01-i1/3` boundary. This is an
implementer claim: not self-accepted, I-1 not frozen, nothing merged to `main`, no I-2 work started.
