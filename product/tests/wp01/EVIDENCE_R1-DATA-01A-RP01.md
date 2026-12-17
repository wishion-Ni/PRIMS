# Evidence — R1-DATA-01A-RP01 (Bounded Library Read Integrity and Pagination Repair)

**Status:** **READY FOR TARGETED INDEPENDENT R1-DATA-01A-R02.**
**Authority:** R1-DATA-01A-RP01, DSH Engineering, 2026-12-17 JST.
**Branch:** `task/R1-DATA-01A-library-read`.
**B01-SC-01:** remains open; this is a read-only repair.

This repair addresses only the three confirmed R1-DATA-01A-R01 findings. The
seven-method Library Read contract remains the target; Foundation was not
redesigned and the accepted L1 Joint Checkpoint was not reopened.

## 1. Exact identities

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `199bfa54158c1205d6fda5bc482cd4ff5f732da6` (tree `b9601bba3e7531232eeacc93f67916f941d1d10a`) |
| Claim Blob | `9b650ecf8034e6d25bc488342617ad636309c206` |
| Starting / independently reviewed candidate HEAD | `77fa6703155d6642f63540f6737cca4bc1e962be` (tree `7f87be66709711ea0af5f523925c5f5ad6718045`) |
| Previously tested implementation | `b48853fa6326accde97eb14279f72da6bd5afa92` (tree `d4bf4f4d95f3e946409c897c4b16b2cf4e0911cc`) |
| RP01 tested implementation | `8fff107cea9e954d8349f006e62ea1ba9de2b7eb` (tree `13156bbd60c0632506bee89d7117a0e6051b12a6`; parent `77fa670`) |
| RP01 evidence commit | direct child of `8fff107` on the existing branch (see published branch head) |
| Frozen interface pin | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Frozen `wp01-i1/7` schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |
| Branch URL | https://github.com/wishion-Ni/PRIMS/tree/task/R1-DATA-01A-library-read |

Authority was verified before editing: main, claim blob, reviewed candidate,
tree, frozen pin and existing branch matched the repair authority. The worktree
was clean at `77fa670`; the RP01 work is a normal non-force descendant on the
existing branch. No main merge, Claim edit, activity on another claim, or new
worktree was created.

## 2. Changed files and preservation

Modified:

- `product/prims/service/library_query.py`
- `product/tests/wp01/test_library_query.py`

New evidence:

- `product/tests/wp01/EVIDENCE_R1-DATA-01A-RP01.md`

No schema, schema digest, migration, index, store, Foundation, service
composition, public Facade, Qt/UI, fixture, claim, governance or release file
was changed. No second database, new dependency, scientific write path, or
unrestricted traversal was introduced. Original evidence files and all accepted
and historical branches remain untouched.

The seven existing library methods keep their names, signatures, page types,
scientific meaning, limits, authorization, and read-only behavior. Their typed
cursor dataclasses gained binding fields; continuation now requires a cursor
returned by the same query and authorized scope. This is the intentional
continuation repair required by the control decision. Existing same-query
pagination remains deterministic.

All **1,191 baseline test IDs** and the **seven existing Data-01A library test
IDs** are preserved. Eight new focused regression test IDs were added.

## 3. B-R01-01 closure — admission receipt integrity and authorization (P0)

Closed for the three persisted admission-history sources:

1. **Trusted persisted receipt verification.** Admission-history reads now call
   the existing trusted `prims.store.operations._stored` verification path for
   each matched operation rather than reparsing receipt JSON locally. That path
   verifies the operation state, commit/lineage binding, receipt digest, schema,
   operation payload binding, admission top-level fields, proposal shape, and
   committed instant. Digest checking alone is not treated as sufficient:
   additional checks follow.
2. **Admission-binding consistency.** Each receipt is checked against the
   persisted `group_admission` row (domain, group, approval, operation, proposal
   revision, review generation, commit sequence) and the persisted `approval`
   row (domain, proposal, revision, review generation, group, group key, group
   digest, context digest, authority binding digest, `consumed` status, and
   consuming operation).
3. **Strict nested field typing and required collections.** Receipt records,
   relations, source links and unanchored evidence must have exact expected
   shapes and typed values: record IDs/relation IDs with matching prefixes,
   nonempty unique temp IDs, revision exactly `1`, valid relation type keys,
   digest-form anchors, allowed target kinds, and complete required evidence
   collections. Unknown keys, duplicates, wrong types and missing/empty
   collections fail closed.
4. **Nested target authorization.** Every receipt record and relation must be
   the record/relation created by that admission operation in the authorized
   domain. The created-target sets must match the receipt exactly. Every source
   link and unanchored-evidence target must belong to the verified created-target
   set; the trusted `receipts.receipt_evidence_lists` builder is rerun from the
   persisted operation rows and its exact output must match the receipt's
   `source_links` and `unanchored_evidence`. Protected cross-domain targets fail.
5. **Sanitized fail-closed behavior.** Malformed, inconsistent, or unauthorized
   admission receipt content raises the same generic `ADM_RECEIPT_INTEGRITY`
   failure with no target, source, domain or actor identifier in the message or
   detail. No partially validated item is returned. Genuine historical receipts
   remain readable after reopen, later record revision and later source revision.

Focused tests in `AdmissionIntegrityTests`:

- digest mismatch and missing/empty required evidence collections fail closed;
- strict nested field typing with a recomputed valid receipt digest fails closed;
- admission/approval binding tamper with a recomputed digest fails closed;
- cross-domain record target and cross-domain source-link target tamper with
  recomputed digests fail closed, and diagnostics contain neither the protected
  record ID nor the protected domain ID;
- a genuine receipt remains readable after the admitted record is revised and
  the source is corrected later.

The synthetic tamper tests operate only on isolated external-DEV test stores and
restore the receipt immutability trigger after each deliberate corruption; no
persisted product or historical receipt was modified to make a test pass.

## 4. B-R01-02 closure — query-bound continuation cursors (P1)

Closed for all seven read methods.

Each cursor now carries its producing method, authorized actor, authorized
domain, and the effective filter tuple:

- `TypeCursor`: method/scope;
- `RecordCursor`: method/scope + `type_key`;
- `RelationCursor`: method/scope + `record_id` + `direction`;
- `RevisionCursor`: method/scope + `record_id`;
- `SourceCursor`: method/scope + `source_id` + `source_revision` (and distinct
  method names for source records versus source relations);
- `AdmissionCursor`: method/scope + `group_id`.

`_bind_cursor` compares every bound field, including exact value types, after
current authorization and before any query result is used. It rejects method,
actor, domain, filter, and unbound/manually constructed-cursor mismatches with
sanitized `QRY_INVALID` rather than returning a page that silently continues a
different query. The cursor fields retain defaults so the prior positional
construction signature remains syntactically compatible, but using an unbound
cursor is refused.

The focused `ContinuationBindingTests` case exercises all seven methods for
same-query continuation and for method/actor/domain/filter mismatches, including
the shared `SourceCursor` being used across source records and source relations.
All prior same-query pagination tests still pass.

## 5. B-R01-03 closure — bounded materialization (P1)

Closed for the two reported unbounded reads.

- **Source revision metadata:** `_source_revision_info` no longer fetches the
  complete source revision history. It executes only a bounded `max(revision)`
  aggregate and an exact-revision existence probe, preserving exact
  source-revision semantics, latest/current flags and authorization denial.
- **Record-type page:** `list_record_types` no longer loads all active catalog
  types and all observed type keys before slicing. It returns the active-catalog
  types and observed non-active extras through one keyset-ordered SQL page with
  `LIMIT limit+1`, preserving deterministic `type_key` order, catalog version,
  active/observed/catalog-defined flags and coverage.

Focused instrumentation tests (a recording connection wrapper on isolated
synthetic stores) verify:

- with 34 active catalog types (30 added synthetic types) and `limit=5`, the
  `catalog_object_type`-bearing page query fetched at most 6 rows;
- with 21 revisions of one source, every `source_capture` metadata query fetched
  at most 1 row during source-record and source-relation reverse lookup;
- the returned exact-revision records/relations, latest revision, ordering and
  coverage remain correct.

## 6. Verification outcomes

Focused library suite: **15 PASS** = 7 preserved existing tests + 8 new RP01
tests. The three new test classes are `AdmissionIntegrityTests`,
`ContinuationBindingTests` and `BoundedMaterializationTests`.

Final combined regression on the RP01 implementation tree:

| Suite | Result |
|---|---:|
| WP01 (including all 15 library tests) | **584 PASS** |
| WP02 | **487 PASS** |
| WP03 | **20 PASS** |
| Integration | **25 PASS** |
| Governance | **55 PASS** |
| WP06 | **35 PASS** |
| **Total** | **1206 PASS** |

There were **0 failures, 0 errors and 0 skips** in this environment. All 1,191
baseline IDs and the seven existing Data-01A IDs are preserved. The frozen
`wp01-i1/7` schema/interface and historical receipt identity test passes at pin
`0dcf830`; `scripts/context.py validate` reports 30 requirements, 12 decisions
and 19 tasks; DS-12, R1-I01 and R1-I02 checks have no holds (authorization not
assessed). Read-only fingerprints, reopen persistence and store unchanged-state
checks are covered by the preserved library tests and pass with the repair.

### NOT_RUN / environment limitations

- No real data, provider/network, production path, release, GUI/Qt launch or
  public Facade exposure was exercised; DATA-01B was not begun.
- No new schema/index/migration or Foundation change was attempted; no broad
  independent audit beyond the scoped repair and applicable regression was run.
- The adversarial receipt tests use isolated synthetic DEV stores and temporary
  trigger suspension/restoration to construct malformed receipts; they are test
  fault injection, not product behavior.

## 7. Contract compatibility and remaining limitations

- Method signatures, page dataclasses and scientific field meanings are
  unchanged. Cursor dataclasses now carry query/scope/filter binding; callers
  must pass the returned cursor unchanged. A future facade serialization must
  preserve those fields or sign/wrap them; no facade is exposed here.
- Admission history still has no record- or relation-filtered lookup because
  the receipt's target links are canonical JSON and no indexed record/relation
  association exists. The global/group-filtered durable receipt history is
  preserved; per-record admission history would require a future schema/index
  change and is not attempted.
- Relationship discovery remains one direct hop; no unrestricted graph
  traversal, free-text search, dedicated historical relation browser or
  scientific mutation/revision/correction/approval path was added.
- Coverage remains page-local; no cross-page total or cross-restart inventory
  is claimed. Unavailable relation/source targets remain represented by
  availability and partial coverage.
- B01-SC-01 remains open; this repair did not modify its write-path containment.

**Disposition: READY FOR TARGETED INDEPENDENT R1-DATA-01A-R02.**

Active repair effort was approximately **13 minutes** of wall-clock work
(session clock 13:37–13:50 JST), including authority verification, code/tests,
focused and combined regression, and this closure evidence.
