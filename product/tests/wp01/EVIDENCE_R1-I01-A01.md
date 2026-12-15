# R1-I01-A01 — WP01 Foundation, I-1 candidate evidence

Status: **implementer claim, not accepted.** Internal verification (this document) does not replace the
independent critical review that WP01 requires before I-2 (R1 packages §2). I-1 is not frozen by this
document. Everything here is synthetic; no research data, provider call, credential or host detail is involved.

> **Superseded in part by RP01.** This document records the reviewed candidate `0347e52` (interface
> `wp01-i1/2`, schema digest `sha256:5e19236e…`) and stays as historical evidence. The bounded repair after
> independent review R1-I01-R01 is recorded in [`EVIDENCE_R1-I01-A01-RP01.md`](EVIDENCE_R1-I01-A01-RP01.md):
> interface `wp01-i1/3`, a new schema digest, and §5 candidate/search latencies that now describe superseded code.
> The Owner-authorized repair RP02 after review R1-I01-R02 is recorded in
> [`EVIDENCE_R1-I01-A01-RP02.md`](EVIDENCE_R1-I01-A01-RP02.md) (interface `wp01-i1/4`).

## 1. Identity

| Item | Value |
|---|---|
| Task / package | R1-I01-A01 / WP01 Foundation |
| Branch | `task/R1-I01-A01-foundation` |
| Branch base (baseline) | `9430790` |
| Pins | logical design `9538dd0`; engineering plan `402cc5b`; PIN-01 `9779309`; claim publication `b4ff07d` |
| Implementation head | `201cea7` (the evidence commit that adds this file sits on top of it) |
| Interface revision | `wp01-i1/2` (`product/prims/service/facade.py`; history in its docstring) |
| Schema | v1 — 51 STRICT tables (plus SQLite's `sqlite_sequence`), 30 indexes, 242 triggers; digest `sha256:5e19236e4fd858ebc98c400da92e922d0f6521ddf4452173ffa75bbfd8492091` |
| Runtime used | CPython 3.12.16 with bundled SQLite 3.54.1 (FTS5 trigram, JSON1, STRICT); one Windows 11 host |

The schema digest changed in `bad12bf` (six secondary indexes; no table, column, key, foreign key,
constraint or trigger change, so the claim's stop criterion on key/FK changes is not triggered); `201cea7`
changes no schema object. `wp01-i1/2` is unchanged by `bad12bf` and `201cea7`: no facade signature or result
shape changed. `wp01-i1/1` was
an unpublished local checkpoint; `wp01-i1/2` is the first published candidate for WP02/03/04/06 consumers.

Commits on the branch (oldest first): `880ab07` Stage A canonical core and fixtures; `d0421ff` trusted-context
fix; `97f730a` Stage B schema with DC-02/DC-04; `2642fba` Stage C/D store lifecycle, authority, capture,
records; `b866ee9` Stage E facade, CLI, test kit; `2d2ac69` Stage F kernel repairs; `3725f37` Stage F
service/journal/CLI repairs; `7bb2ce6` Stage F lifecycle/authority/fault/records suites; `06cfadd` Stage F
capture/Unicode and obligation suites; `d7a8e3c` SC §12 candidate coverage and interface `wp01-i1/2`;
`bad12bf` removal of the per-operation scans found by the M-01 baseline; `201cea7` bounded pending-marker
candidate probe found by the 100k baseline; plus the evidence commit. All changed
paths are inside the WP01 exclusive scope (`product/prims/{__init__.py,core,store,catalog/engine.py,cli}`,
`product/prims/service/{facade,capture,records,candidates,query}.py`, `product/tests/{support,wp01}`,
`product/fixtures/core`). No import from `experiments/ds12`.

## 2. What is implemented

- **Core** (`prims.core`): canonical JSON profile `prims.canonical/python-sorted-json/1` and domain-separated
  SHA-256 digests; typed errors (`PrimsError`, registered codes, allowlisted bounded detail with locator
  redaction); ids; exact text helpers (strict UTF-8, code-point anchors); RFC 3339 time (ASCII digits only);
  DS-10 value, unknown, evidence and time-expression validation; PIN-01 `base` derivation; bindings;
  sanitized JSONL diagnostics.
- **Store** (`prims.store`): SQLite schema v1 (counts above); deferred composite FKs; DC-02 exact
  request/group/approval pin binding; DC-04 issuer scope (no NULL-distinct uniqueness hazard); commit log with
  a per-transaction seal (§3.3); operation/receipt state machine; writer designation and lineage retirement;
  DEV-root placement; setup intent and reconcile; single-writer lock; connection policy with pragma
  read-back; open checks O-01..O-12; integrity (exact DDL and FTS object identity, pointer recomputation,
  incidents); in-transaction `authorize` with uniform denial; administration (actors, domains, grants,
  policy, catalog install).
- **Services** (`prims.service`): DS-09 capture (dict, JSON bytes, byte import), correction, CO-1 draft
  journal (§3.4); manual records with evidence, actor slots, aliases and identifier claims; candidates
  (§3.6); stream, source search (per-domain trigram FTS ≥ 3 code points, escaped bounded scan otherwise),
  asynchronous projection with per-marker FTS rowids.
- **Facade** `PrimsFacade` (`wp01-i1/2`) and the developer CLI (`python -m prims.cli`, one JSON document per
  call, stable exit codes, `--journal`, `--diag-file`).
- **Typed stubs** (`WP_NOT_IMPLEMENTED`, never a fake success): WP02 `prepare_request`, `dispatch_request`,
  `ingest_response`; WP03 `review_edit`, `approve_group`, `reject_group`, `defer_group`, `reopen_group`,
  `admit_group`; WP01 I-2 `create_relation`, `resolve_incident`, `migrate_store`; WP04 `attach_file`,
  `scientific_definitions`; WP05 `backup`, `restore_inspect`, `promote`, `export`. Capture attachments,
  bounded-offline and online-dependent authority policies and `ai_egress` grants are refused as not
  implemented.

## 3. Verification results (independently re-runnable)

WP01 suite, from `product/`, with `PRIMS_LAB_ROOT` set to an external synthetic lab directory:
`python -X utf8 -m unittest discover -s tests/wp01 -t .`

| Module | Tests | Scope |
|---|---|---|
| test_core_canonical | 20 | canonical profile, strict JSON, digests |
| test_core_values | 15 | DS-10 values, unknowns, evidence, time expressions |
| test_core_vectors | 20 | DS-10 §3.4 canonical vectors, §3.5 fixture digests (11 + 8), embedded links, V1-P13, V1-N29, fixture fidelity against the design documents |
| test_schema_structure | 46 | real DDL: strictness, FKs, immutability, writer admission, authority, pointers, operations, sources, evidence, request path |
| test_schema_dc02 | 31 | DC-02 pin binding positives and negatives on the real DDL (§3.2) |
| test_schema_dc04 | 12 | DC-04 issuer scope and NULL uniqueness on the real DDL (§3.2) |
| test_store_lifecycle | 44 | genesis, DEV placement, reconcile, open checks, lock, pragmas, modes, retirement |
| test_authority_operations | 57 | uniform denial matrix, idempotency, operation scope, grants, clock trust, receipts |
| test_faults_co1 | 26 | CO-1 journal file faults, journal against a store, real process kills |
| test_records_query_cli | 75 | catalog, manual records, evidence, actor slots, revisions, aliases, cross-domain, search, candidates, CLI |
| test_capture_unicode | 17 | exact text, limits, anchors, CK-1/DC-01, corrections, N-S01..N-S06 |
| test_review_regressions | 32 | one regression per confirmed review or baseline finding (§4) |
| test_obligations_scale | 6 | traceability, PT-T, B-F02 sweep, M-01..M-03 harness (smoke scale by default) |
| **Total** | **401** | **401 passed, 0 failed, 0 errors, 0 skipped** |

Final run on `201cea7` (this host): WP01 401 passed, 0 failed, 0 errors, 0 skipped. Governance (repository
root): `python scripts/context.py validate` → OK (30 requirements, 12 decisions, 19 tasks; structural checks
only, not readiness or approval); `python -m unittest discover -s tests` → 55 passed. The canonical DS-10
vectors and fixture digests (`test_core_vectors`) and the DC-02/DC-04 constraints on the real DDL are part of
the WP01 run. Pins `9538dd0`, `402cc5b`, `9779309` and `9430790` resolve and are ancestors of the branch; the claim
publication `b4ff07d` is the current `origin/main` and descends from the branch base `9430790` (it changes no
WP01 path).

Obligation traceability is executable: `test_obligations_scale.OBLIGATIONS` maps PT-T, EV-T, CK-1, CO-1,
DC-01/02/04, DS-10 vectors, V1-P13/N29, N-S01..N-S06, N-S15, N-S17 (capture/manual part), the EP §13.1
probes re-run on the real DDL (DP-1, PT-1, DC-1, CM-1, FE-3, OR-1, WD-1, AK-1), second-process refusal,
D-02, exact text, atomicity, the ported B-F02 regressions and the M-01..M-03 harness and scale regressions to
named tests, and fails if any named test disappears. `NOT_COVERED` lists what I-1 does not exercise (§7).

### 3.1 Fault injection exercised

| Fault | How | Expected and observed |
|---|---|---|
| Process killed after COMMIT, before acknowledgment | real child process killed | replay returns the identical receipt; one source |
| Process killed inside a transaction | real child process killed | no rows; replay commits once |
| Two processes racing one operation id | real processes | one source |
| Second process while the store is open | real process | `STORE_LOCKED`, admitted after close or kill |
| Busy SQLite writer | competing connection | `STORE_LOCKED` → journal retry → one commit |
| Disk full (genesis, capture, manual create) | `max_page_count` cap, never a real disk | typed failure, no partial rows, retry commits once / reconciles |
| Crash before database / inside genesis / after commit before descriptor | staged setup intent | reconcile with the same setup id; label mismatch refused |
| Torn journal draft or acknowledgment line | truncated append | torn line ignored, next append terminated first, replay converges |
| Damaged or garbage journal lines | byte corruption | ignored, never repaired |
| Corrupt database (not a database, damaged last page) | file corruption | typed `STORE_INTEGRITY_CHECK_FAILED` |
| Tampered DDL, extra FTS objects, missing projection table | raw edits | refused or held, never rebuilt silently |
| Raw writes bypassing services | direct SQL on the real DDL | refused by triggers/FKs (commit seal, kind binding, immutability, DC-02/DC-04) |

Not fault-injected: a COMMIT that reports an error after actually committing (resolved by an operation
lookup; reviewed, not simulated); real power loss; real disk exhaustion (forbidden).

### 3.2 DC-02 and DC-04 on the actual schema

All DC-02/DC-04 tests write raw rows through SQL against the real v1 DDL (no service layer), so every refusal
is a real SQLite constraint, trigger or deferred FK.

- **DC-02 (31 tests).** Positives: multi-revision group with approval and admission; empty pin set; the SQL
  `base` derivation equals the Python derivation over many shapes; distinct groups of one proposal pinning
  disjoint subsets. Negatives (each refused): a same-domain foreign-request pin under its own request and when
  declared with the foreign request; a cross-domain pin; an undisclosed revision of a disclosed object; a
  nonexistent revision; a group bound to a request other than its proposal's; group state for another
  proposal; a proposal for a request in another domain; non-canonical `base` forms; pins added after group
  state exists; pins without group state (fail at COMMIT); request candidates after the context sealed them;
  a context candidate set that differs from the candidate rows; substituted, incomplete, additional and
  borrowed approval pins; approval pins after approval; an acknowledgment set that differs from the review
  codes; an approval bound to another request; approval of a blocked group; validation status disagreeing
  with codes; a second active approval for a group; approval of a superseded proposal revision; a second
  consumption of an admission; consumption without a matching admission; admission by a non-admission
  operation.
- **DC-04 (12 tests).** The CHECK shape is present in the DDL; a NULL-issuer admission is refused, and
  repeated NULL-issuer attempts are refused each time; a capture with an issuer and an unregistered issuer are
  refused; duplicate same-scope `cli` operations, the same operation id with a changed payload and a duplicate
  capture scope are refused; the scope dimensions are distinct; wire values are kept; SQLite's NULL
  distinctness is demonstrated as a real hazard for a plain UNIQUE (which the schema does not rely on); the
  issuer registry is seeded with `cli` only.

### 3.3 Transaction-seal semantics

- Every write transaction appends its `commit_log` row first (`seq` = previous + 1) and writes
  `commit_seal(seq)` as its last row. `commit_log.seq` carries a deferred FK to `commit_seal`, so a transaction
  that does not seal fails at COMMIT and leaves nothing.
- The seal is refused while the transaction's operation is still `started` (`COMMIT_OPERATION_OPEN`): a
  single-transaction operation settles first — `completed` with its receipt, or `failed_no_effect`.
- `effect_pending` is a legitimate sealed state: an operation whose external effect is outstanding (WP04 file
  effects, I-2 recovery) commits durably as `effect_pending` and is settled later through its own lifecycle;
  receipts are issued only for `started`/`effect_pending` operations (R-03), and a settled operation rejects
  new effects (`OPERATION_SETTLED`).
- The previous commit must be sealed (`COMMIT_PREVIOUS_UNSEALED`) and no row may reference a sealed `seq`
  (`COMMIT_SEALED`), so rows cannot join an already committed transaction. The operation kind must equal the
  commit's transaction kind (`OPERATION_TXN_KIND`).
- If COMMIT reports an error, the operation is looked up; a completed operation with its receipt and the
  same operation key is returned as the result (TRA-05), otherwise the error is typed.
- Consequence found at scale (§4): the deferred seal FK keeps SQLite's deferred-violation counter non-zero for
  the whole transaction, so every row inserted inside it makes SQLite search the children of each deferred FK
  that references it. Those child columns are indexed (regression
  `ScaleRegressions.test_deferred_fk_children_are_indexed`). Parents written only by administrative
  operations (`actor`, `domain`, `domain_policy`, `lineage`) keep unindexed deferred children by choice: one
  search over `commit_log`/`operation` per such administrative operation (R-19).

### 3.4 CO-1 draft journal and credentials

- A draft (with its client-generated operation id) is appended and fsynced before submission; the
  acknowledgment is recorded after. Replay resubmits only unacknowledged drafts, in staging order, with the
  same operation id; a lost acknowledgment never duplicates a source. The journal is never authoritative: the
  store's operation lookup decides.
- A draft binding holds exactly `store_id`, `store_instance_id`, `lineage_id`, `domain_id` and `actor`, each a
  well-formed id. Any other key — for example a token — is refused (`VAL_INVALID`) before anything is
  written, so no credential can reach the journal (`test_binding_with_credential_is_not_persisted`). The
  request is parsed by the capture validator before staging: an unknown field such as an access token is
  refused and nothing is written (`test_request_with_credential_field_is_refused_before_anything_is_written`).
  A binding mismatch is never auto-submitted.
- The journal must live outside any source repository (`STORE_INSIDE_REPOSITORY`); every line is checked to
  read back within the journal bounds before it is written (`CAP_PAYLOAD_TOO_LARGE` otherwise); a torn final
  line is ignored and terminated before the next append; damaged lines are ignored, never repaired.
- Diagnostics (`--diag-file`) are sanitized JSONL: codes and lower-case names only, no source text, paths,
  ids or payloads; a diagnostics path inside a repository is skipped.

### 3.5 Capture clock and Unicode semantics

- **Clock (CK-1, DC-01, SC T-CAP).** `captured_at` is stored as asserted (RFC 3339, ASCII digits only);
  `recorded_seq` orders the stream, never capture time. Status is `device_clock` unless the client states
  `user_stated` or `unknown_offset` (interim request field `captured_at_status`; no offset is ever invented),
  the capture time is later than the store's recording time, or a device-clock capture is earlier than the
  newest device-clock capture of the domain — those are stored as `suspect`, never rejected or reordered.
  Only `device_clock` yields a trusted capture time. A correction keeps the channel and capture clock (R-08);
  a CLI retry reuses the stored capture time. Authority (DS-11): with an untrusted store clock, bounded grants
  are held (`OP_HELD`, stage `clock`); unbounded durable-local authority is unaffected by clock rollback.
- **Unicode.** Text is stored exactly as received: no NFC/NFKC, newline or BOM change; the digest is over the
  exact UTF-8 bytes. Byte import is strict UTF-8 (`CAP_UNSUPPORTED_ENCODING` otherwise; a leading BOM is kept as
  U+FEFF; CRLF kept). NUL and lone surrogates are refused, never stripped or replaced. The limit is 20,000
  Unicode scalar values on both transports, exercised at 20,000/20,001 for ASCII, CJK and astral characters.
  Anchors are code-point offsets (not UTF-16 units or bytes); previews truncate by code point. Identical text
  under different operation ids becomes distinct sources; look-alikes stay distinct. Case and compatibility
  folding exist only in the derived trigram index (R-14); candidate classes confirm every index hit by exact
  containment.

### 3.6 Candidate lookup completeness and coverage

| Class | Coverage |
|---|---|
| `identifier` | complete: equality on active claims, one indexed probe per scheme |
| `exact_alias` | complete for active alias text, the derived alias key (NFKC + casefold + collapsed spaces) and exact current-label equality (all indexed). Label *key* equality is checked only within the examined set below (R-20) |
| `substring`, mention ≥ 3 code points | trigram index hits (at most 500 examined) plus the 500 newest records still pending projection (read from the pending range `marker_seq > projected_through` only); each confirmed by exact containment in the current label or an active alias |
| `substring`, shorter mention | escaped bounded scan of 500 records by record id (label and active aliases) |

Results are ordered by class, then record id, never by similarity, and report `mode`, `truncated` and
`scan_capped`. **`scan_capped: true` means coverage was incomplete: an empty or short result is then not
evidence that no matching record exists.** This happens when more than 500 index hits exist, when more than
500 records are pending projection (older pending records are examined only after `refresh_projection`), or
for a short mention in a domain with more than 500 records. Equality classes are not capped by this rule.
Regressions: `ServiceRegressions.test_candidates_beyond_the_scan_cap_are_found` (560 records; exact label and
substring past the window, pending and projected) and the plan audit in §4.

## 4. Internal review, Stage F and baseline findings

An internal adversarial review (five dimensions, verifier pass), the Stage F suites and the M-01 baseline found
defects. Each was reproduced by a failing test before the product change, then fixed by the primary writer;
the regression stays in the suite.

| Finding | Severity | Disposition |
|---|---|---|
| CAN-01 / TRA-02 torn journal tail merged later appends | critical | fixed: tail terminated before append; typed unknown-draft |
| REL-01 `INSERT OR REPLACE` could delete through `NO_DELETE` | major | fixed: `recursive_triggers` on and read back |
| REL-03 rows could join an already committed transaction; commits without a settled operation | major | fixed: commit seal (§3.3) |
| REL-02/06 operation kind not bound to the commit / review rows to their operation | major | fixed: kind, domain and actor binding triggers |
| REL-04 stale approvals could stay active across reject/edit; admission currentness | major | fixed: forced invalidation and `ADMISSION_NOT_CURRENT` |
| REL-05, REL-07, REL-08, REL-09, REL-10 | major/minor | fixed: distinct context candidates, same-record claim evidence, no effects on `failed_no_effect`, policy pointer advance, receipts only for open operations |
| INT-01 / TRA-01 / AUT-04 projection refresh wrote on read-only, held or retired stores | major | fixed: writable store with identity and designation recheck |
| AUT-01 a hard-linked database alias got its own lock | major | fixed: store files must have one link and not be symbolic links |
| AUT-02 / TRA-06 clock rollback denied unbounded authority | major | fixed per DS-11 (§3.5) |
| AUT-03 policy revision reset status/expiry | major | fixed: unstated fields carry forward |
| AUT-06 / REL-11 FTS objects not compared exactly | minor | fixed: exact object identity |
| TRA-03/04/05/07 genesis and commit typing | major | fixed: typed with `setup_id`/`reconciliation_required`; label-checked reconcile; lookup after COMMIT error; unbindable values typed |
| CAN-02..CAN-08 capture validation | major/minor | fixed: anchors checked against text; channel/path, language, size and transport bounds; ASCII-only digits; catalog shapes |
| INT-02..INT-04, INT-06..INT-10 CLI and diagnostics | major/minor | fixed: retry reuses stored capture time; generated id kept on failure; UTF-8 output; diagnostics file; sanitizer and detail redaction; huge integers; input file errors |
| Stage F lifecycle: existing file target, repository at the store directory, corrupt database and disk-full untyped | major | fixed |
| Stage F authority: malformed ids on the capture path returned `VAL_INVALID`; unknown `offline_rule` stubbed | major/minor | fixed: uniform `CAP_SCOPE_DENIED`; `VAL_INVALID` |
| Stage F journal: credential in binding persisted; deep or at-limit drafts unreadable; replay order random | major | fixed (§3.4) |
| Stage F records/query: `unknowns.<slot>` evidence refused; stream max 100; candidate max not 50; scan cap 5000 | major/minor | fixed to DS-10 §2.3.1 / DS-09 §9 / SC §12 values |
| Stage F B-F02 sweep: untyped escapes (non-string channel, lone surrogate query, malformed operation kind) | major | fixed |
| Candidate lookup examined only the first 500 labels by id: exact labels and substrings past that window were never found | major | fixed in `d7a8e3c` per SC §12 (§3.6) |
| M-01: replay lookup filtered on a bound operation kind, which cannot satisfy the partial scope indexes, so every operation scanned `operation` | major | fixed in `bad12bf`: literal partial-index term |
| M-01: deferred seal FK plus unindexed `commit_log.operation_pk` — every operation insert searched `commit_log` | major | fixed in `bad12bf`: child index; rule test (§3.3) |
| M-01: projection deleted FTS rows by unindexed columns, so refresh was quadratic | major | fixed in `bad12bf`: rowids `marker_seq × 64 + slot`; re-projection deletes exactly the previous marker's slot range |
| M-01: per-record alias/identifier reads and the candidate identifier, alias and exact-label classes scanned their table or the whole domain | major | fixed in `bad12bf`: indexes, per-scheme skip-scan, UNION alias probe, label index |
| M-01: the short-mention alias substring scan was unbounded (SC §12 "bounded scan capped at 500") | minor | fixed in `bad12bf`: the same 500 records' labels and aliases |
| 100k: after `bad12bf` added `projection_marker_target`, the planner served the pending-record probe from it (it matches `GROUP BY target_id`), walking every record marker of the domain on every candidate call (~25 ms at 100k for every class) | major | fixed in `201cea7`: the probe names `projection_marker_domain`; the plan audit now flags any index search whose constraints are all low-cardinality equalities |
| INT-05 status/verify not domain-authorized | minor | open: documented as process-level diagnostics (R-12) |
| AUT-05 duplicate domain label reveals that a label exists | minor | open: SC §4 requires `UNIQUE(label)` (R-11); semantics unchanged pending owner decision |

The M-01 regressions are `ScaleRegressions.test_hot_path_statements_never_scan_growing_tables` (drives the
hot paths through a proxy that records every statement with its real bound parameters and checks each query
plan), `test_deferred_fk_children_are_indexed` and `test_reprojection_replaces_only_the_previous_rows_of_a_target`.
The first two fail on `d7a8e3c` (ten plan violations; two unindexed deferred children); the strengthened plan
audit also fails on `bad12bf` (exactly the pending-marker probe). The baselines that exposed them are listed
under §5 as superseded.

**Test defects corrected (not product changes):** falsy id fallbacks in request builders replaced by a
sentinel; a two-code-point query wrongly expected to use FTS; two tests that asserted projection refresh
succeeds on read-only/retired stores now assert the AUT-04 refusal; the pragma expectation gained
`recursive_triggers`; raw-refusal expectations where the commit seal now fires first; the unfinished-operation
test uses an `effect_pending` intent (a single-transaction operation can no longer commit while `started`);
the CAN-02 regression was refusing for an unrelated field and now uses a well-formed expression; authoring
errors in the new capture, obligation and scale suites (invalid time-expression keys, wrong acknowledgment
key, table aliases in query plans) were fixed before commit.

## 5. Performance baselines (M-01..M-03; V-05/V-06 harness)

Harness: `ScaleBaselines.test_m01_m02_m03_baseline`, run with `PRIMS_SCALE_RECORDS` set to 10000 and 100000
(the default suite run uses 200 as a smoke scale). Method: in-process facade calls on a synthetic corpus — n
captures (every 7th carries one of four planted tokens in rotation), then n manual records (one alias each;
each record also writes its manual source capture), then projection to completion; WAL with
`synchronous=FULL`; one transaction per operation; latencies are the median and maximum of 5 calls; "cold" is
the first calls after reopening the store (the OS file cache is not dropped); the `get_record` figure includes
the candidate lookup that finds the id; SQLite's default page cache. M-01..M-03 are baselines: no thresholds
are asserted. One Windows 11 host, CPython 3.12.16, SQLite 3.54.1.

| Measure | 10k (`bad12bf`) | 100k (`201cea7`) |
|---|---|---|
| Seed: captures, ops/s | 401.7 | 570.9 |
| Seed: manual records, ops/s | 156.5 | 249.3 |
| Projection to completion, s | 2.5 | 21.3 |
| M-01 candidate_exact_alias, cold ms (median / max) | 3.20 / 8.30 | 0.50 / 2.84 |
| M-01 candidate_exact_alias, warm ms (median / max) | 1.59 / 1.64 | 0.45 / 0.46 |
| M-01 candidate_substring, cold ms (median / max) | 1.49 / 3.60 | 0.42 / 1.17 |
| M-01 candidate_substring, warm ms (median / max) | 2.38 / 2.57 | 0.44 / 1.15 |
| M-01 candidate_unresolved, cold ms (median / max) | 0.99 / 1.43 | 0.06 / 0.12 |
| M-01 candidate_unresolved, warm ms (median / max) | 1.50 / 1.65 | 0.05 / 0.14 |
| M-01 get_record, cold ms (median / max) | 2.73 / 7.14 | 0.57 / 1.41 |
| M-01 get_record, warm ms (median / max) | 2.44 / 6.65 | 0.51 / 1.32 |
| M-01 stream_first_page, cold ms (median / max) | 0.22 / 1.37 | 0.15 / 0.97 |
| M-01 stream_first_page, warm ms (median / max) | 0.30 / 1.11 | 0.15 / 0.66 |
| M-01 stream_deep_page, cold ms (median / max) | 0.20 / 0.60 | 0.14 / 0.64 |
| M-01 stream_deep_page, warm ms (median / max) | 0.30 / 0.80 | 0.15 / 0.53 |
| M-02 source search ≥ 3 code points (氧化镓), ms | 0.28 / 0.81 | 0.17 / 0.90 |
| M-02 source search 2 code points (退火), ms | 0.86 / 1.06 | 3.87 / 4.01 |
| M-02 FTS size added by projection | 3969 pages, 16.3 MB | 39558 pages, 162.0 MB |
| M-02 氧化镓: first page true hits / planted (mode, truncated) | 100 / 358 (fts_trigram, true) | 100 / 3572 (fts_trigram, true) |
| M-02 β-Ga2O3: first page true hits / planted (mode, truncated) | 100 / 357 (fts_trigram, true) | 100 / 3571 (fts_trigram, true) |
| M-02 PL-325nm: first page true hits / planted (mode, truncated) | 100 / 357 (fts_trigram, true) | 100 / 3571 (fts_trigram, true) |
| M-02 退火: first page true hits / planted (mode, truncated) | 0 / 357 (bounded_scan, true) | 0 / 3572 (bounded_scan, true) |
| M-03 growth per 1k captures (DB + WAL) | 2.80 MB | 2.50 MB |
| M-03 growth per 1k manual records (DB + WAL) | 5.56 MB | 5.63 MB |
| M-03 WAL after seed / at close | 4.4 MB / 0 B | 4.4 MB / 0 B |
| M-03 database after close | 96 MB | 971 MB |

The 10k column was measured on `bad12bf` and not repeated: its seed, projection, M-02 and M-03 paths are
unchanged in `201cea7`, but its candidate and `get_record` figures predate the pending-probe fix (they include
a walk over the 10k record markers). The 100k column is the final implementation.

Superseded runs (kept as the evidence that exposed the §4 findings, not as performance evidence):

| Superseded run | Records ops/s | Projection s | Candidate median ms (exact alias / substring / unresolved) |
|---|---|---|---|
| 10k on `d7a8e3c` | 34.3 | 491.6 | 144.9 / 147.3 / 138.1 |
| 100k on `bad12bf` | 181.2 | 21.4 | 25.3 / 25.6 / 24.3 |

The `d7a8e3c` 10k run seeded records at 34 ops/s, projected for 492 s and answered candidates in about 140 ms;
its 100k run had seeded 73,630 of 100,000 records after about 4.8 h and was stopped. The `bad12bf` 100k run
showed every candidate class at about 25 ms, which led to `201cea7`.

Observations and limitations:
- **Scaling.** From 10k to 100k, candidate, record, stream and ≥ 3-code-point search latencies stay below
  1 ms (medians); projection is linear in the number of markers (300k markers in 21 s); growth per 1k
  operations is constant (M-03); the WAL is checkpointed to zero at close. Within the `bad12bf` 100k run the
  record rate did not fall as the store grew (about 144 ops/s at 24k–41k records, faster near 90k).
- **Seed throughput varies between runs on this host.** The two 100k runs execute identical seed code and
  measured 332 vs 571 captures/s and 181 vs 249 records/s (the slower run also had a read-only progress
  probe once a minute). Treat seed rates as indicative only.
- **M-02 recall.** Source search has no paging (interim maximum 100, R-13), so only the first page is
  observable: at both scales every ≥ 3-code-point query returned a full page of planted sources only, flagged
  `truncated`. The 2-code-point query examined the 500 newest current sources — at these scales the manual
  sources written by record creation — and found none of the planted notes, flagged `scan_capped`/`truncated`.
  That is the contract's bounded-scan semantics, **not evidence that no matching source exists**.
- **Bounded scans and the page cache (R-23).** Bounded scans read up to 501 rows by index order; with the
  default page cache their latency grows with the store until every probe misses: the 2-code-point source
  search took 0.86 ms at 10k and 3.87 ms at 100k; the short-mention candidate scan took 6.9 ms at 8k records
  with the default cache and 1.6 ms with a 256 MB cache (profiling run, same code). The work per call stays
  bounded.
- **FTS cost.** The trigram index added 16.3 MB at 10k and 162 MB at 100k (source text, manual sources,
  labels and aliases). A mention made of very common trigrams reads long posting lists; the harness's
  unresolved mention contains such trigrams and still measured 0.05 ms at 100k.
- **Not measured.** 500k (not started in this task); relation and admission growth (relations are I-2,
  admissions WP03); cold reads with a dropped OS cache; other hosts.

## 6. Interim decisions and open contract-level items for the owner / independent review

R-01 `commit_seal` table and deferred FK on `commit_log.seq` (additive schema; transaction closure; §3.3).
R-02 operation kind must equal the commit's transaction kind; review rows bound to their operation's kind,
domain and actor. R-03 receipts only for `started`/`effect_pending` operations; reconciliation of `unknown`
/`held` operations is I-2. R-04 reject/edit require invalidating active approvals in the same transaction.
R-05 issuer registry seeded with `cli` only (DC-04). R-06 replay is authorized by the operation's own
capability. R-07 client `captured_at_status` (`user_stated`, `unknown_offset`). R-08 a correction keeps the
channel and capture clock and may restate `event_time_expression`. R-09 a policy revision carries active
grants and unstated fields forward. R-10 the manual source is the canonical JSON of the entry. R-15 store
files that are hard or symbolic links are refused (`STORE_PROFILE_MISMATCH`). R-16 draft bindings are exactly
store/instance/lineage/domain/actor. R-17 candidate classes need exact containment, so a case-folded index
hit alone is not a candidate. R-18 six secondary indexes added in `bad12bf` (`record_alias_record`,
`identifier_claim_record`, `record_revision_label`, `projection_marker_target`, `commit_log_operation`,
`grant_operation`); the SC enumerates tables and the D-04 partial unique indexes but not secondary indexes.
R-19 deferred FK children of administrative-only parents stay unindexed (§3.3). R-22 two candidate queries
name their index (`INDEXED BY record_revision_label`, `INDEXED BY projection_marker_domain`) because the store
runs without `ANALYZE` statistics; SQLite refuses the statement if the index disappears. R-23 the connection
policy keeps SQLite's default page cache (about 2 MB); bounded scans then slow as the store grows (§5). R-21 projection FTS rowids
are `marker_seq × 64 + slot` (slot 0 text/label, then at most 32 aliases); re-projection relies on every
earlier marker of a target having been projected (`projected_through` only advances; I-1 has no projection
reset or rebuild path). Store re-identification only in recovery transactions; attachments, incidents,
relations and migration logic are I-2.

**Open contract-level items (semantics unchanged; owner decision needed):**
- **AUT-05 / R-11** — SC §4 requires domain `UNIQUE(label)`, so a `setup_repair` holder learns that a label
  exists when a duplicate is refused. Kept as specified.
- **INT-05 / R-12** — `status` and `verify` are process-level diagnostics of the lock holder, not
  domain-authorized reads.
- **R-13** — source search maximum 100 has no contract value (interim); its short-query scan reuses the SC
  §12 cap of 500 newest sources and reports `scan_capped`.
- **R-14** — trigram search folds case and compatibility look-alikes (for example U+00B5/U+03BC) in the
  derived index only (SC §1.10); queries of ≥ 3 code points match case-insensitively, shorter ones exactly.
- **R-20** — the SC defines a derived key for aliases (`alias_norm`) but none for labels, so label key
  equality is complete only within the examined set; exact label equality is complete.

## 7. NOT_RUN, not covered, limitations and review priorities

NOT_RUN in this checkpoint: the M-01 500k scale (not started); a 10k repeat on `201cea7` (§5); a COMMIT that errors after committing (reviewed, not
simulated); real power loss and real disk exhaustion; dropping the OS file cache for cold measurements;
other operating systems and SQLite builds; installed verification (WP06).

Not covered in I-1 (owned elsewhere or later): N-S07..N-S14, N-S16, N-S19 and the admission part of N-S17
(WP02/WP03); N-S18 and restore confinement (WP05); LN-1, IV-1, RA-1 decision functions (WP01 I-2 / WP03 /
WP05); relation scale and admission growth (relations are I-2, admissions WP03; captures and manual creates
measured as proxies); attachments, incidents, relations and migration (I-2).

Limitations: one host and one SQLite build; durability means "COMMIT returned with WAL and
`synchronous=FULL` on this host"; disk-full is simulated with `max_page_count`; the developer CLI is DEV-only;
M-01..M-03 are baselines without thresholds.

Suggested review priorities: (1) the commit seal, kind binding and their interaction with deferred FKs,
including the child-index rule; (2) DC-02/DC-04 constraints; (3) `authorize`, uniform denial and clock rules;
(4) the operation and receipt lifecycle, including the COMMIT-error lookup and `effect_pending`; (5) CO-1
journal durability and credential exclusion; (6) open checks and placement; (7) exact text, anchors and
search semantics (R-14, R-20) and candidate coverage under `scan_capped`; (8) the projection rowid scheme (R-21) and the index hints
(R-22).

## 8. Recommendation

**READY FOR INDEPENDENT I-1 IMPLEMENTATION REVIEW** — implementer claim. Not self-accepted; I-1 is not
frozen; no merge to `main`.
