# Evidence — R1-DATA-01A (Scientific Library Read Contract and Implementation)

**Status:** **READY FOR TARGETED READ CONTRACT ACCEPTANCE — R1-DATA-01A.**
**Authority:** R1-DATA-01A, DSH Engineering, 2026-12-17 JST.
**Publication branch:** `task/R1-DATA-01A-library-read`.
**B01-SC-01:** remains open; this is a read-only task.

This is a new internal read port and its tests only. It is not a public facade
implementation, a schema change, a UI change or a release. The future UI must
consume an approved public facade, not this internal service or private SQL.

## 1. Exact identities

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `199bfa54158c1205d6fda5bc482cd4ff5f732da6` (tree `b9601bba3e7531232eeacc93f67916f941d1d10a`) |
| Claim Blob | `9b650ecf8034e6d25bc488342617ad636309c206` |
| Claim | `R1-DATA-01A` |
| Product baseline | `79f580c10cf2559465de2ad25d6edec9ce3d66d5` (tree `d96afab67e93bbc9ea0979c09703d0ad78fb3692`) |
| Governance-only main merge | `837dcaf600fb1da4b3957dfcf47a4957312fac29` (tree `9cc620e5dc58784eb9e400333865eb06440b94a2`; parents `79f580c`, `199bfa5`) |
| Implementation commit | `b48853fa6326accde97eb14279f72da6bd5afa92` (tree `d4bf4f4d95f3e946409c897c4b16b2cf4e0911cc`; parent merge `837dcaf`) |
| Frozen interface | `wp01-i1/7`, commit `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |
| Implementation branch | `task/R1-DATA-01A-library-read` |

The merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
`git diff 79f580c 837dcaf -- product` is empty. No new worktree, schema,
index, migration, facade method, UI method, dependency, provider/network call,
real data, Qt change or release was introduced. The clean Engineering worktree
and historical branches were preserved.

## 2. Authorized files

New files only:

- `product/prims/service/library_query.py`
- `product/tests/wp01/test_library_query.py`
- `product/tests/wp01/EVIDENCE_R1-DATA-01A.md` (separate evidence commit)

No existing facade, `workspace_query.py`, schema, store, review, admission, AI,
UI, fixture, governance or previous test/evidence file was modified.

## 3. Supported library read contract

Construction: `LibraryReadPort(store)` where `store` is the existing open
`facade.store` handle. Every method opens one fresh `_authorized_read` read
transaction and requires the current `read` capability for the actor on the
named domain. Invalid/unauthorized refs and cross-domain refs raise the uniform
`AUTH_NOT_FOUND_OR_DENIED`; out-of-range parameters raise `QRY_INVALID`;
malformed admission receipts fail closed with `ADM_RECEIPT_INTEGRITY`.

All page maxima are **200**; default page size is **50**. Cursors are typed
dataclasses. A client must pass the returned cursor unchanged and refresh from
the start when it needs to observe changing state. `LibraryCoverage` reports
`complete`, `has_more`, `truncated` and an optional `reason`; no total count is
inferred from a page.

| Callable | Input / output | Behavior |
|---|---|---|
| `list_record_types(actor, domain_id, *, after: TypeCursor=None, limit=50) -> TypePage` | `TypeCursor(type_key)` | Active-catalog object types plus observed stored record types, ordered by `type_key`; returns `catalog_version`, `LibraryRecordType(type_key, kind, type_version, catalog_defined, active_catalog_type, observed_current_records)`. No hard-coded taxonomy. |
| `browse_records(actor, domain_id, *, type_key=None, after: RecordCursor=None, limit=50) -> RecordPage` | `RecordCursor(created_seq, record_id)` | Current scientific record heads ordered by `(created_seq, record_id)`. Optional type filter is validated against stored `type_def`; unknown type is `QRY_INVALID`; known empty type returns an empty complete page. Rows contain `record_id`, `kind`, `type_key`, `type_version`, `catalog_version`, human `label`, `current_revision`, `revision_kind`, `record_status`, `origin`, `recorded_utc`, `created_seq`, parsed persisted `attributes` and `unknowns` (with actor slots resolved). |
| `list_record_relations(actor, domain_id, record_id, *, direction="both", after: RelationCursor=None, limit=50) -> RelationPage` | `RelationCursor(created_seq, relation_id)` | One-hop current-relation discovery from the actual `relation`/`relation_revision` rows; no label/text inference. `direction` is `both`, `incoming` or `outgoing`; result direction is `incoming`, `outgoing` or `self`. Rows preserve relation identity/type/version/revision/current flag, subject/object mode, pinned/current revision, resolved current head, availability, labels/types, qualifiers, evidence status, intent, relation status, origin, recorded UTC and structured field evidence plus operation anchors. Missing endpoint records set `available=False` and make coverage partial rather than silently traversing or inventing a link. |
| `list_record_revisions(actor, domain_id, record_id, *, after: RevisionCursor=None, limit=50) -> RecordRevisionPage` | `RevisionCursor(revision)` | Exact revision history for an authorized record, ordered by revision. Each `LibraryRecordRevision` has `revision_id`, revision/current revision, `is_current`, type/catalog metadata, human label, persisted attributes/unknowns, revision kind/status, base/reason/origin/recorded UTC, and exact `source_references` containing source ID, exact referenced source revision, latest source revision and `is_latest_source_revision`. |
| `list_source_records(actor, domain_id, source_id, source_revision, *, after: SourceCursor=None, limit=50) -> SourceRecordPage` | `SourceCursor(target_id, target_revision)` | Reverse lookup from the **exact** source identity + revision through persisted `field_evidence` and `operation_anchor` references. Targets are deduplicated record/revision pairs; `LibrarySourceRecord` carries target revision, current revision, `is_current`, available flag, metadata/attributes/unknowns, exact matching field evidence and operation anchors, and hides no inaccessible target (unavailable targets make coverage partial). Page carries `source_latest_revision` and `source_is_current`. |
| `list_source_relations(actor, domain_id, source_id, source_revision, *, after: SourceCursor=None, limit=50) -> SourceRelationPage` | `SourceCursor(relation_id, relation_revision)` | Same exact source-revision reverse lookup for relation targets. Returns `LibraryRelation` rows at the referenced target revision with exact matching evidence/operation anchors; `direction=None` because no subject record was supplied. Page carries exact source revision/latest/current status. |
| `list_admission_history(actor, domain_id, *, group_id=None, after: AdmissionCursor=None, limit=50) -> AdmissionPage` | `AdmissionCursor(created_seq, receipt_id)` | Durable authorized admission history from `receipt` rows joined to the `admission` operation and optional `group_admission` filter. Each `LibraryAdmission` preserves receipt ID/schema/digest, operation ID, commit/created sequence, committed time, actor/domain, proposal/group/generation/approval binding, exact receipt record links, relation links, source links and unanchored evidence. No session-local receipt list is used; missing/malformed receipts are not reconstructed. |

### Shared typed evidence values

- `LibraryEvidence`: `path`, exact `source_id`/`source_revision`, `basis`,
  anchor start/end/quote/digest, context ref/value, certainty, epistemic status,
  derivation, reason, `evidence_origin`.
- `LibraryOperationAnchor`: path (`$operation` for records, `$assertion` for
  relations), exact source ID/revision, anchor start/end/quote/digest.
- `LibrarySourceRevisionRef`: exact source ID/revision, latest source revision,
  is-latest flag.
- `LibraryRelatedObject`: record ID, mode, pinned revision, resolved revision,
  current revision, current flag, label, type, kind, available flag.
- `LibraryCoverage`: `complete`, `has_more`, `truncated`, optional reason.
  `page_limited` explains a truncated page; `related_object_unavailable` or
  `target_unavailable` explains partial coverage without claiming a complete
  result.
- `LibraryAdmission*` link records preserve the exact receipt identities and
  source-link/anchor digests; no derived receipt fields are fabricated.

## 4. Empty, refused and bounded outcomes

- **Empty authorized result:** known vector/search with no matching rows returns
  `items=()`, `has_more=False`, `complete=True` (for example a known record type
  with no current records).
- **Unavailable/incomplete:** authorization denial raises
  `AUTH_NOT_FOUND_OR_DENIED`; malformed database/receipt content fails closed;
  relation/source pages report endpoint/target unavailability in coverage;
  truncated pages have `has_more=True`, `truncated=True`, `complete=False`.
- **Limits:** `limit` must be an integer 1..200; booleans, zero, negatives and
  >200 are refused with `QRY_INVALID`. Invalid cursor type/fields/identities and
  invalid direction are refused the same way.
- **Authorization:** every public method performs its own `_authorized_read`
  check; revocation between calls refuses the next call. Domain and record/source
  lookups are domain-scoped; cross-domain IDs are refused uniformly.
- **Read-only:** no INSERT/UPDATE/DELETE/CREATE/ALTER operation exists in the
  module; tests compare table counts, `total_changes`, schema version and commit
  log before/after read sequences.

## 5. Verification

New suite: `product/tests/wp01/test_library_query.py` — **7 tests**, all pass:

- object-type browsing, stable pagination, empty known type, unknown type and
  invalid limits;
- one-hop incoming/outgoing relationship discovery, direction,
  exact revision/evidence/operation anchors, bounded pagination and no
  label-based inference;
- exact source-revision reverse lookup for records and relations, pagination,
  correction to a later source revision, no conflation of revision 1 with
  revision 2, and source→record→related-object navigation;
- durable admission history after store reopen, exact receipt record/relation/
  source-link provenance, group filter, empty group result and pagination;
- current vs historical record revisions, attribute/label differences, revision
  source references showing original vs later source revision, and invalid
  revision cursor refusal;
- cross-domain record/source refusal, unauthorized actor refusal, read-grant
  revocation, invalid limit/cursor refusal and read-only fingerprints.

Combined regression on the DATA-01A implementation tree:

| Suite | Result |
|---|---:|
| WP01 (including 7 new library tests) | **576 PASS** |
| WP02 | **487 PASS** |
| WP03 | **20 PASS** |
| Integration | **25 PASS** |
| Governance | **55 PASS** |
| WP06 | **35 PASS** |
| **Total** | **1198 PASS** |

All **1191 baseline test IDs** are retained; **7** new test IDs were added. In
this environment there were **0 failures, 0 errors and 0 skips**. Frozen
interface `wp01-i1/7` and the schema/historical-receipt identity test pass.
`scripts/context.py validate` reports **30 requirements, 12 decisions, 19
tasks**; DS-12, R1-I01 and R1-I02 checks have no holds (authorization not
assessed). No broad Foundation audit was repeated.

## 6. Known limitations and gaps (truthful, no schema workaround)

- Admission history is indexed/authored through persisted admission receipts
  and the admission operation; **record- or relation-filtered admission lookup**
  is not provided because the receipt's record/relation links are canonical JSON
  and no indexed association exists. The global/page history with optional
  `group_id` filter is provided instead. A future schema change would be needed
  for indexed per-record admission lookup and is not done here.
- No unrestricted graph traversal; relationship discovery is one direct hop and
  source reverse lookup returns exact evidence targets only. Multi-hop graph
  browsing is not claimed.
- Relation discovery returns current relation revisions; source reverse lookup
  can target historical relation revisions referenced by evidence. A dedicated
  complete historical relation revision browser is not added.
- The internal port has no free-text search (the existing public query service
  remains authoritative for that) and no mutation/correction/supplement/approval
  invalidation path.
- `LibraryRecordSummary`/revision values include only persisted attributes and
  unknowns parsed from the existing record model; no inferred attributes,
  summaries, categories or relations are created.
- Coverage is page-local; no cross-page total or cross-restart admitted-object
  inventory is claimed. Missing or inaccessible targets are reported through
  availability/coverage, not fabricated.
- The existing B01-SC-01 P1 write-path defect remains open; this port is strictly
  read-only and does not repair or authorize writes.

## 7. Minimal proposed facade integration (not implemented here)

After this contract is adopted, the public facade can expose thin delegating
methods using the same typed contracts, instantiated as
`LibraryReadPort(self._store)` in service composition:

```text
PrimsFacade.list_record_types(actor, domain_id, after=None, limit=50) -> TypePage
PrimsFacade.browse_records(actor, domain_id, type_key=None, after=None, limit=50) -> RecordPage
PrimsFacade.list_record_relations(actor, domain_id, record_id, direction="both", after=None, limit=50) -> RelationPage
PrimsFacade.list_record_revisions(actor, domain_id, record_id, after=None, limit=50) -> RecordRevisionPage
PrimsFacade.list_source_records(actor, domain_id, source_id, source_revision, after=None, limit=50) -> SourceRecordPage
PrimsFacade.list_source_relations(actor, domain_id, source_id, source_revision, after=None, limit=50) -> SourceRelationPage
PrimsFacade.list_admission_history(actor, domain_id, group_id=None, after=None, limit=50) -> AdmissionPage
```

The facade should return the typed dataclasses (or a separately approved
serialization) without changing signatures, cursors, limits, authority checks or
coverage semantics. The future Qt UI must consume those facade methods and must
not import this internal module or issue private SQL. No facade or UI edit was
made under R1-DATA-01A.

**Disposition: READY FOR TARGETED READ CONTRACT ACCEPTANCE — R1-DATA-01A.**

Active implementation effort was approximately **10 minutes** of wall-clock
work (session clock 12:47–12:57 JST), including persistence-model inspection,
new read-port implementation, focused tests, combined regression and evidence.
