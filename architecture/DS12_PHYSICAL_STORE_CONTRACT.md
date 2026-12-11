# DS-12 physical store contract — R1 candidate (DS-12-P01)

Status: **candidate planning contract for bounded engineering plan review. Not accepted, not implemented, not a frozen schema.** It realizes the accepted logical contracts at `9538dd03c712c257542000ca0a70e083682a7138` on the stack proposed in `DS12_TECHNOLOGY_DECISION.md` (SQLite, STRICT tables). It changes no accepted specialist contract. Where a logical contract leaves a choice to DS-12, the choice is marked **[D-nn]**; where the logical text itself is ambiguous, the item is marked **[PIN-nn]** and must be closed with the named owner before the dependent package freezes its interface (`DS12_R1_ENGINEERING_PLAN.md` §8). Exploration DDL in `experiments/ds12/prims_ds12/schema.py` is evidence, not this contract; exploration stores are not migrated (DS-10 §0, DS-09 §0).

Single owner: the WP01 package owns this physical schema, its migrations and the common service interfaces (`development/R1_IMPLEMENTATION_PACKAGES.md`). Other packages request changes; they never write DDL.

## 1. Design rules

1. **One typed hybrid relational kernel** (ADR-0006; SCIENTIFIC_STORAGE_ALTERNATIVES option E; projection §1): stable record identity + immutable revisions + catalog-validated attributes + typed qualified relations + source capture/admission + dataset/artifact/location + derived indexes. DS-04/05/07 kinds are rows of the common kernel, not separate databases or tables per noun (DS-04 §2: "boundary slices of one typed kernel").
2. **Typed columns** for identity, domain, kind/type/version, revision chain, status, actor, timestamps of record, operation scope, digests and every reference. **Catalog-validated JSON** only for domain attributes and relation qualifiers whose shape the versioned catalog declares (DS02_CORE_MODEL §3). Every JSON column has `CHECK (json_valid(col))` and is validated by the shared validator before insert; there is no free-form JSON.
3. **References are rows, never JSON.** Every reference from one record to another is a `relation_revision` row with foreign keys. Attributes hold only scalar, text, enum, `Qty`, `TimeExpr` and `Unknown` values. This keeps FK integrity everywhere and matches DS-10 V1, where endpoint slots are typed edges.
4. **Immutability by trigger.** Rows marked *immutable* have `BEFORE UPDATE` and `BEFORE DELETE` triggers that abort. Rows marked *lifecycle-mutable* allow `UPDATE` of their named status columns only, through a trigger that enforces the allowed transitions. R1 has no delete path for authoritative rows (§12).
5. **Explicit unknowns.** A required-but-unknown slot is the typed `Unknown {unknown:true, reason}` value in attributes, or a `NULL` column paired with a non-null `*_unknown_reason` column under a `CHECK` that exactly one is present. Missing ≠ unknown ≠ not applicable ≠ zero.
6. **No forbidden mechanisms:** no EAV, graph store, event-sourcing log, workflow or policy engine, generic schema DSL, model-generated SQL, or table per scientific noun. Specialized tables exist only where a stated integrity rule needs them (exclusive intervals, idempotency, approvals, receipts, file evidence).
7. **Every row carries** `domain_id` where it holds domain content, and `created_seq` → `commit_log(seq)`. Every execution row of the AI/admission path also carries `store_instance_id` and `lineage_id` (DS-10 §7; DS-09 §8.1).
8. **Identifiers:** opaque, prefixed, random 128-bit (UUIDv4 text form with a kind prefix) [D-01]; uniqueness enforced, collision rejected, never derived from name, path, time or hash (DS02_IDENTITY §1).
9. **Text:** UTF-8, stored exactly as received; no Unicode normalization of originals. Normalized forms exist only in derived search columns (§10).
10. **Canonical bytes and digests:** `prims.canonical/python-sorted-json/1` and `digest(domain, value)` exactly as DS-10 §3.1–3.2. Digests are stored as `sha256:<hex>` text.

## 2. State classes

| Class | Meaning | Examples | Recovery rule |
|---|---|---|---|
| **Authoritative** | Only source of a fact; included in backup; never rebuilt | `source_capture`, `record_revision`, `relation_revision`, `field_evidence`, `operation`, `receipt`, `approval`, `group_admission`, `effect_intent`, file evidence, store identity | Restored, verified, never regenerated |
| **Authoritative pointer** | Maintained in the same transaction as the authoritative rows it summarizes, and verifiable from them | `record.current_revision`, `proposal.current_revision`, `domain.current_policy_revision` | Verified on restore by recomputation; a mismatch is an integrity incident |
| **Derived in-transaction** | Integrity index rebuilt from authoritative rows; written in the same transaction so constraints can be checked | `exclusive_interval`, `record_time_index` | Rebuildable; rebuild must match before writes resume |
| **Derived asynchronous** | Projections with markers and coverage; failure never rolls back authoritative writes | per-domain FTS tables, `projection_state`, `backup_catalog` | Dropped and rebuilt; queries report coverage |
| **Transient** | Never persisted as fact | unsaved draft text, candidate ranking, picker/plan preview before confirmation, UI selection, open file handles | Lost on exit; UI must never call it saved (DS-09 I-S03) |

Outside the database: the store **descriptor** (identity + writer designation copy) and the **setup intent** file in the store root; managed bytes under the store's managed directory; backup generations on the destination; provider secrets in the per-user protected location (never in the store).

## 3. Store identity, lineage and writer ownership

### 3.1 Tables

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `store_meta` | PK `singleton=1` | `store_id`, `store_instance_id`, `current_lineage_id` → `lineage`, `store_role` ∈ {`primary`,`restore_inspection`,`recovery_candidate`,`retired`,`recovery_isolated`}, `schema_version`, `canonical_profile`, `digest_profile`, `created_utc` | `CHECK singleton=1` | Authoritative (role/lineage lifecycle-mutable only through §14 transactions) |
| `lineage` | PK `lineage_id`; FK `parent_lineage_id` → `lineage` (nullable) | `store_id`, `store_instance_id`, `writer_generation` (advisory int), `origin_kind` ∈ {`genesis`,`handoff`,`disaster_replacement`,`restore_inspection`,`promotion`,`migration`}, `origin_operation_id`, `parent_commit_seq` (nullable), `parent_snapshot_digest` (nullable), `created_utc` | genesis ⇔ parent NULL; unknown ancestry stays NULL with `ancestry_unknown_reason` | Authoritative, immutable |
| `writer_designation` | PK `lineage_id` → `lineage` | `designation_state` ∈ {`staging`,`ready`,`active`,`quiescing`,`retired`,`recovery_isolated`,`blocked`}, `state_seq`, `retired_cutoff_seq` (nullable), `retirement_operation_id` (nullable) | transitions by trigger: staging→ready→active→quiescing→retired; any→recovery_isolated/blocked; never retired→active | Authoritative, lifecycle-mutable |
| `commit_log` | PK `seq` INTEGER AUTOINCREMENT; FK `lineage_id` | `txn_kind`, `operation_ref` (nullable), `actor_id` (nullable), `policy_revision` (nullable), `committed_utc` | monotonic within lineage | Authoritative, immutable |

### 3.2 Rules

- StoreID = continuity of the logical store; StoreInstanceID = this deployment/copy; lineage = one per distinct succession/recovery operation, reused on retry of the same operation; `writer_generation` is advisory, never a uniqueness or freshness proof (DS11_LOCAL_STORE_WRITER §2).
- **Open check (every start):** descriptor identity = `store_meta` identity; `writer_designation.designation_state='active'` for `current_lineage_id`; `schema_version` supported; OS exclusion acquired on the canonical store path (sidecar lock held for process lifetime) before any write. Any mismatch → open read-only or hold; never auto-repair.
- **Writer admission:** the service validates instance and current lineage inside the exclusive admission on every mutating transaction (`BEGIN IMMEDIATE`, then compare `store_meta` to the process's opened identity). A retired or isolated designation refuses all ordinary writes across restarts.
- **Not claimed:** anti-clone, distributed fencing or automatic failover (accepted ADR-0008).

## 4. Domain authorization enforcement

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `actor` | PK `actor_id` | `actor_kind` ∈ {`person`,`software`,`unknown_external`}, `display_label`, `created_seq` | label not unique | Authoritative, immutable (label changes = new alias row in `actor_alias`) |
| `domain` | PK `domain_id`; FK `current_policy_revision` → `domain_policy` | `label`, `domain_ordinal` INTEGER, `domain_status` ∈ {`active`,`restricted`,`retired`}, `created_seq` | `UNIQUE(label)`, `UNIQUE(domain_ordinal)` | Authoritative; status and pointer lifecycle-mutable |
| `domain_policy` | PK (`domain_id`,`policy_revision`) | `authority_source` ∈ {`owner_local`,`external_reference`}, `external_reference` (nullable, no secrets), `offline_rule` ∈ {`durable_local`,`bounded_offline`,`online_dependent`}, `valid_from_utc`, `valid_to_utc` (nullable = no stated expiry, not "indefinite"), `supersedes_revision`, `created_seq` | revision increments by 1 | Authoritative, immutable |
| `grant_` | PK `grant_id`; FK (`domain_id`,`policy_revision`); FK `grantee_actor_id` → `actor`; FK `route_id` → `route` (nullable) | `capability` ∈ {`capture`,`read`,`search`,`propose`,`review`,`admit`,`correct`,`manage_files`,`backup`,`restore`,`export`,`ai_egress`,`setup_repair`}, `grant_status` ∈ {`active`,`revoked`,`superseded`}, `valid_to_utc` (nullable), `created_seq`, `status_seq` | partial `UNIQUE(domain_id, grantee_actor_id, capability, IFNULL(route_id,'')) WHERE grant_status='active'`; `ai_egress` requires `route_id` | Authoritative, lifecycle-mutable (status only) |

Enforcement contract:

- One function, `authorize(actor, domain, capability, target, purpose/route)`, called **inside the same transaction** as the write it guards (and before any query computes matches, counts or snippets). It reads only `domain`, `domain_policy`, `grant_` and `store_meta.store_role`. It is a fixed table lookup with a fixed capability enum: not a policy engine (DS11_AUTHORITY_DOMAINS §3 "simple domain-level allowlists").
- Unknown and unauthorized are indistinguishable outward (`not_found_or_denied` family; DS-10 §4.4, DS-09 I-S08).
- Capabilities `review` and `admit` are separate rows even when one owner holds both (DS-09 §7.4). Admission rechecks the admitter's `admit`, the approver's current `review` and the approval's status (§9).
- `ai_egress` is per route and is rechecked at dispatch (§8). `restore` authority is taken from current independent evidence, never from grants inside the restored copy (§14).
- Actor identity is asserted within one OS account; the store file is not access-controlled; no in-app security boundary is claimed (DS-10 §1, DS-09 §7.4). DEV stores carry `domain_policy.authority_source='owner_local'` with a store-level `dev_profile` flag in `store_meta` [D-02]; a DEV-flagged store refuses to open a path registered as a real-use store and vice versa (DS02_VERSION_AUTHORITY §10.2).

## 5. Catalog, object identity and immutable revisions

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `catalog_version` | PK `catalog_version` | `catalog_digest` (`prims.catalog/1`), `status` ∈ {`active`,`superseded`}, `created_seq` | — | Authoritative, immutable except status |
| `type_def` | PK (`type_key`,`type_version`); FK `catalog_version` | `kind` (core category enum, §5.1), `field_schema` JSON (validated against the catalog meta-schema), `relation_profile` JSON, `display_hints` JSON, `created_seq` | `CHECK json_valid` | Authoritative, immutable |
| `relation_type_def` | PK (`rel_type`,`rel_version`); FK `catalog_version` | `subject_kinds`, `object_kinds` (JSON enum lists), `allowed_ref_modes` ∈ {`pinned`,`logical`,`both`}, `qualifier_schema` JSON, `conflict_family` (nullable, §7.3), `acyclic` 0/1, `inverse_label` | — | Authoritative, immutable |
| `record` | PK `record_id`; FK `domain_id`; FK (`record_id`,`current_revision`) → `record_revision` (deferrable) | `kind`, `type_key`, `created_seq`, `current_revision` | `UNIQUE(record_id)` collision rejected | Identity authoritative; `current_revision` authoritative pointer |
| `record_revision` | PK (`record_id`,`revision`); FK `record_id`; FK (`type_key`,`type_version`) → `type_def`; FK (`record_id`,`base_revision`) self (nullable) | `revision_id` (opaque), `label`, `attributes` JSON, `revision_kind` ∈ {`initial`,`correction`,`status_change`}, `record_status` ∈ {`admitted`,`superseded`,`withdrawn`}, `reason` (nullable for initial), `actor_id` or `actor_unknown_reason`, `origin` ∈ {`manual`,`admission`,`import`,`migration`}, `operation_pk` → `operation`, `recorded_utc`, `created_seq` | `UNIQUE(revision_id)`; `CHECK((revision=1)=(base_revision IS NULL))`; `CHECK(revision=base_revision+1)` when not initial | Authoritative, immutable |
| `record_alias` | PK `alias_id`; FK `record_id` | `alias_text` (original), `alias_norm` (derived), `language` (nullable), `context` (nullable), `source_link_id` (nullable), `alias_status`, `created_seq` | not unique (labels and aliases repeat: DS02_IDENTITY I01) | Authoritative (status mutable) |
| `identifier_claim` | PK `claim_id`; FK `record_id` | `scheme`, `issuer_namespace`, `scope`, `original_value`, `normalized_value`, `verification_status` ∈ {`unverified`,`verified`,`rejected`}, `claim_status` ∈ {`active`,`superseded`}, `source_link_id`, `created_seq` | partial `UNIQUE(scheme, issuer_namespace, scope, normalized_value) WHERE verification_status='verified' AND claim_status='active'` → collision surfaces as `GROUP_IDENTITY_CONFLICT`/`ADM_IDENTITY_CONFLICT`, never an overwrite | Authoritative |
| `identity_resolution` | PK `resolution_id`; FKs `record_a`, `record_b` | `resolution_kind` ∈ {`equivalent`,`different`,`split_from`}, `resolution_status` ∈ {`proposed`,`confirmed`,`revoked`}, `evidence_link_id`, `supersedes`, `created_seq` | manual only in R1; no physical merge | Authoritative |

### 5.1 Kind enumeration (closed list, extended only by migration)

DS-02 core: `assertion`, `claim`, `dataset`, `selection`, `note_derived`, `generic`. DS-04: `material`, `specimen`, `specimen_state`, `plan`, `attempt`, `event`, `observation`, `batch`, `configuration_use_binding`. DS-05: `instrument`, `component`, `structure_group`, `installation_epoch`, `configuration_template`, `configuration_revision`, `calibration`, `adjustment`, `verification`, `incident`, `instrument_state`. DS-07: `analysis_attempt`, `analysis_input_binding`, `derived_value`, `figure`, `manuscript_work`, `manuscript_version`, `evidence_link`, `evidence_package`. A new scientific type (e.g. a synthetic consumable-lot extension, PROJECT_SCOPE) is a new `type_def` row in a new `catalog_version`, not a schema migration, unless it needs a new kind or integrity table.

### 5.2 Revision rules

- A correction inserts `record_revision(revision=n+1, base_revision=n, revision_kind='correction')` and moves `record.current_revision` in the same transaction after an expected-base compare (`ADM_STALE_BASE` on mismatch). Mutation-base CAS applies only here, never to historical pins (DS-10 §2.3).
- A real-world change is a **new record** linked by a `supersedes` relation, not a revision: e.g. configuration state C2 → C3 is two `configuration_revision` records; correcting C2 is `C2 r2` (DS-04 §4, DS-05 §3.6). Template version, configuration-state `record_id` and envelope revision are three distinct identities [CS-1, §7].
- `record_status` lifecycle changes (superseded/withdrawn) are new revisions with `revision_kind='status_change'`; history is never overwritten.

## 6. Typed qualified relations, field-level provenance, explicit unknowns

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `relation` | PK `relation_id`; FK `domain_id`; FK (`relation_id`,`current_revision`) | `rel_type`, `created_seq`, `current_revision` | — | Identity authoritative; pointer |
| `relation_revision` | PK (`relation_id`,`revision`); FK (`rel_type`,`rel_version`); FK `subject_record_id`, `object_record_id` → `record`; FK (`subject_record_id`,`subject_revision`), (`object_record_id`,`object_revision`) → `record_revision` (enforced when not NULL) | `subject_mode`, `object_mode` ∈ {`pinned`,`logical`}, `role` (nullable), `intent` ∈ {`actual`,`planned`} (nullable), `evidence_status` ∈ {`stated`,`inferred`,`pending`}, `qualifiers` JSON, `relation_status` ∈ {`admitted`,`superseded`,`withdrawn`}, `base_revision`, `operation_pk`, `created_seq` | `CHECK((subject_mode='pinned')=(subject_revision IS NOT NULL))` (same for object); **no** uniqueness on endpoint tuples (DS02_RELATION_MODEL L01); cross-domain endpoint rejected by service unless an explicit cross-domain grant exists (none in R1) | Authoritative, immutable |
| `field_evidence` | PK (`target_table`,`target_id`,`target_revision`,`path`) | `basis` ∈ {`anchor`,`trusted_context`,`derived`,`manual_entry`,`unknown`}, `certainty`, `epistemic_status`, `source_id`,`source_revision` (nullable), `anchor_start`,`anchor_end` (code points, nullable), `anchor_digest` (`prims.review.anchor/1`, nullable), `context_ref` (nullable), `derivation` (nullable), `reason` (nullable), `receipt_id` (nullable for manual), `created_seq` | `CHECK(anchor_start < anchor_end)`; FK (`source_id`,`source_revision`) → `source_capture`; `target_table` ∈ {`record_revision`,`relation_revision`} | Authoritative, immutable |

Rules:

- **Per-field evidence** is one row per admitted path (`attributes.<name>`, `qualifiers.<name>`, `unknowns.<slot>`, `$assertion`) — the physical form of DS-04 `field_provenance` / DS-10 `field_evidence`. The receipt's `source_links` and `unanchored_evidence` lists (DS-10 §5.5) are generated from these rows and must match them exactly; a mismatch is `ADM_RECEIPT_INTEGRITY` (§11).
- Index `field_evidence(source_id, source_revision)` serves the source-linked query "what came from this note".
- Manual entry writes `basis='manual_entry'` rows so manual and AI admissions share one provenance model (DS-09 I-S05).
- Inverse relations, attempt-side binding lists, DS-05 `configuration_used_by_binding` / `calibration_valid_for_binding` and DS-07 `analysis_used` are **queries or views**, never writable rows. A direct `attempt_used_configuration` write is a schema violation: no such `rel_type` exists in the catalog (DS-04 N14, DS-05 §5).

## 7. Exclusive intervals, actual-use binding and the cross-revision overlap key

| Table | Keys / FKs | Required fields | Checks | Class |
|---|---|---|---|---|
| `exclusive_interval` | PK (`family`,`owner_record_id`); FK `owner_record_id` → `record`; FK (`owner_record_id`,`owner_revision`) → `record_revision` | `family` ∈ {`actual_use`,`installation_position`,`specimen_state_aspect`}, `key_a`, `key_b`, `key_c` (stable record IDs / role / aspect), `start_lo`,`start_hi`,`end_lo`,`end_hi` (UTC microseconds, nullable = unbounded/unknown), `zone_frame` (`utc` or `src:<source_id>` for same-source unknown zone), `boundary_evidence_start`,`boundary_evidence_end` (0/1), `active` (0/1), `overlap_ack_approval_id` (nullable) | index (`family`,`key_a`,`key_b`,`key_c`,`active`) | Derived in-transaction |

- **Conflict key (DS-04 §3.9, DS-10 §2.7):** for `actual_use`, `key_a` = stable attempt `record_id`, `key_b` = stable instrument `record_id`, `key_c` = role. It is **independent of the pinned attempt revision**, so a new attempt revision does not reset it (D4-P18/N18). The row is keyed by the binding's own `record_id`; a binding correction (`revision_of`) replaces that row's bounds in the same transaction; a `superseded`/`withdrawn` binding sets `active=0`.
- **Interval algebra [D-03]** (closes DS-10 §12 "residual interval algebra" for R1 within the settled rules): each endpoint is a possible range `[lo, hi]` derived from `TimeExpr` precision without inventing finer precision (minute literal `11:30` → `[11:30:00.000000, 11:30:59.999999]`). Intervals are half-open. For two active rows with the same key:
  - *definitely disjoint* if `a.end_hi <= b.start_lo` or `b.end_hi <= a.start_lo`, or the shared boundary is anchored on both sides by `boundary_evidence` (the common transition is established: DS-10 §2.3.1), in which case `end = start` exactly;
  - *definitely overlapping* if `a.start_hi < b.end_lo` and `b.start_hi < a.end_lo` → `GROUP_ACTUAL_USE_CONFLICT` / D4-N13, no write;
  - otherwise *overlap unknown* → `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`: a review candidate, admissible only with an approval that explicitly acknowledges it (§9 `approval_ack`), recorded in `overlap_ack_approval_id`.
  - Unknown zone: endpoints are comparable only within the same `zone_frame`; otherwise widen each by ±14 h before classifying (conservative: more unknowns, never a false disjoint).
- The cf01 group (DS-10 §2.8: C2/C3 sharing printed `11:30`) therefore classifies as *overlap unknown* and remains so; V1-P11 (zero calibration edges admissible) does not change this (§16).
- **Calibration validity** is computed at query/admission time from `valid_from`/`valid_to`, range and correction state, never stored on the binding (DS-05 §3.7, §5). `calibration_refs` is an optional relation set; absence asserts nothing (V1-P11/P12/N28).
- `record_time_index` (derived in-transaction): (`record_id`,`revision`,`slot`) → `lo_utc`,`hi_utc`,`precision`,`zone_frame`; serves date-range retrieval (A2-02) and as-of queries.

## 8. Immutable raw capture, durable capture identity and the AI request path

### 8.1 Operations and receipts (all idempotent mutations)

| Table | Keys / FKs | Required fields | Uniqueness | Class |
|---|---|---|---|---|
| `operation` | PK `operation_pk` (internal int); scope columns | `store_instance_id`, `lineage_id`, `domain_id`, `issuer` (`ui`,`cli`,`import`), `actor_id`, `operation_kind` ∈ {`capture`,`correct_capture`,`manual_create`,`manual_revise`,`approve_group`,`edit_group`,`reject_group`,`reopen_group`,`defer_group`,`admit_group`,`commit_intake`,`checkpoint`,`backup`,`restore_inspect`,`promote`,`migrate`}, `operation_id` (client-generated), `payload_digest`, `receipt_id`, `created_seq` | `UNIQUE(store_instance_id, lineage_id, domain_id, issuer, actor_id, operation_kind, operation_id)` | Authoritative, immutable |
| `receipt` | PK `receipt_id`; FK `operation_pk` | `receipt_kind`, `receipt_schema` (e.g. `prims.admission.receipt/1`), `receipt_canonical` TEXT (canonical JSON), `receipt_digest`, `commit_seq` | `UNIQUE(operation_pk)` | Authoritative, immutable |

Same scope + same `payload_digest` → return the stored receipt after a current-authority check; same scope + different digest → `CAP_OPERATION_CONFLICT` / `ADM_OPERATION_CONFLICT`, no write (DS-09 §3.3, DS-10 §5.3). The capture scope matches DS-09 §3.3 `(store_instance_id, lineage_id, domain_id, actor, "capture")`; `issuer` is fixed per kind where the logical contract omits it [D-04].

### 8.2 Source capture

| Table | Keys / FKs | Required fields | Checks | Class |
|---|---|---|---|---|
| `source_capture` | PK (`source_id`,`revision`); FK `domain_id`; FK `operation_pk`; FK (`source_id`,`base_revision`) self | `channel` ∈ {`quick_note`,`manual_entry`,`import`,`conversation_source`}, `original_text` (≤ 20,000 scalars), `text_sha256`, `language` (nullable), `encoding`='utf-8', `normalization`='none', `captured_at` (RFC 3339 with offset), `captured_literal`, `event_time_expr` JSON (TimeExpr, nullable), `declared_context` JSON (nullable; "never inferred"), `actor_id` or `actor_unknown_reason`, `correction_reason` (for revision>1), `recorded_utc`, `created_seq` | `CHECK(length(original_text) <= 20000)`; revision rule as §5 | Authoritative, immutable |
| `source_attachment` | PK (`source_id`,`revision`,`ordinal`); FKs to source, `location_id`, (`artifact_id`,`artifact_revision`) nullable | `availability` ∈ {`retained`,`referenced`,`unavailable`,`unknown`}, `bytes_retained` 0/1 | `bytes_retained=1` requires a finalized `managed_object` | Authoritative, immutable |

Transaction **T-CAP**: `authorize(capture)` → operation lookup → insert `source_capture` + attachments + `operation` + `receipt` + projection marker → commit; acknowledgement says `durability:"committed"` only after commit returns (DS-09 §3.3). Identical text with a different operation ID is a new source; text equality is never deduplication.

### 8.3 Route, request, context, attempt, held response

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `route` | PK `route_id` | `transport_kind` ∈ {`https_adapter`,`manual_bridge`,`dev_fixture`}, `recipient` (nullable for fixture), `purpose`, `prompt_template_version`, `entitlement_ref`, `cost_approval_ref`, `disclosure_approval_ref` (opaque references to owner records kept outside the public repository), `route_status` ∈ {`proposed`,`approved`,`suspended`,`retired`}, `approved_by`, `status_seq` | `dev_fixture` only in DEV-flagged stores | Authoritative, lifecycle-mutable |
| `proposal_request` | PK `request_id`; FKs `domain_id`, (`source_id`,`source_revision`), `route_id`, `catalog_version`, `requested_by` → `actor` | `text_sha256`, `catalog_digest`, `context_digest` (`prims.request.context/1`), `authority_binding_digest` (`prims.request.authority/1`), authority preimage columns: `recipient`, `policy_revision`, `prompt_template_version`, `disclosure_scope` JSON (list of field paths), `store_instance_id`, `lineage_id`, `created_seq` | — | Authoritative, immutable |
| `request_context` | PK `request_id` | `context_canonical` BLOB (exact disclosed bytes), `context_digest` | digest recomputable | Authoritative, immutable |
| `request_candidate` | PK (`request_id`,`object_id`,`object_revision`); FK (`object_id`,`object_revision`) → `record_revision` | `match_class` ∈ {`identifier`,`exact_alias`,`scoped_context`,`substring`} | multiple revisions of one object allowed (DS-10 §6.2) | Authoritative, immutable |
| `request_attempt` | PK `attempt_id`; FK `request_id` UNIQUE (V1 1:1) | `attempt_state` ∈ {`prepared`,`dispatched`,`response_received`,`not_sent`,`timeout`,`unknown`,`cancelled`}, `deadline_utc`, `state_seq`, `raw_sha256` (nullable), `raw_bytes` (nullable), `store_instance_id`, `lineage_id` | transition trigger: prepared→{dispatched,not_sent,cancelled}; dispatched→{response_received,timeout,unknown,cancelled}; terminal otherwise | Authoritative, lifecycle-mutable |
| `held_response` | PK `held_id` | `claimed_request_id` (only when attributable), `reason_code`, `requested_instance`, `current_instance`, `raw_sha256`, `raw_bytes`, `created_seq` | inspection stores persist nothing (`held_non_persisted`) | Authoritative, immutable |

Transactions: **T-REQ** (request + context + candidates + attempt `prepared`, after `authorize(propose)` and `authorize(ai_egress, route)`); **T-DISPATCH** (recheck authority and route status, `prepared→dispatched`, commit **before** bytes leave); transport outside any transaction; **T-INGEST** (lineage check before parse; strict parse/validate outside the transaction; then `dispatched→response_received` + proposal rows, or a `held_response`, in one transaction). A crash after `dispatched` leaves `unknown`; there is no automatic resend (§13 of the plan).

## 9. Proposal, stable group, review generation, approval and atomic admission

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `proposal` | PK `proposal_id`; FK `request_id` UNIQUE | `current_revision`, `created_seq` | one proposal per request | Identity + pointer |
| `proposal_revision` | PK (`proposal_id`,`revision`) | `payload_canonical` TEXT (≤ 64 KiB), `payload_digest` (`prims.proposal.payload/1`), `origin` ∈ {`model_response`,`review_edit`}, `edited_group_id` (nullable), `actor_id`, `base_revision`, `created_seq` | `CHECK json_valid`; revision rule as §5 | Authoritative, immutable |
| `proposal_group` | PK `group_id`; FK `proposal_id` | `group_key`, `created_seq` | `UNIQUE(proposal_id, group_key)`; immutable mapping (re-key → `GROUP_IDENTITY_MISMATCH`); groups created only at revision 1 | Authoritative, immutable |
| `group_state` | PK (`group_id`,`proposal_revision`) | `group_digest` (`prims.review.group/1`), `validation_status` ∈ {`valid`,`blocked`}, `codes` JSON (enum list), `created_seq` | — | Authoritative, immutable |
| `group_pin` | PK (`group_id`,`proposal_revision`,`object_id`,`object_revision`) | — | subset of `request_candidate` pairs | Authoritative, immutable |
| `review_generation` | PK (`group_id`,`generation`) | `cause` ∈ {`initial`,`reopen`}, `reopen_operation_pk` (nullable), `created_seq` | generation 1 at group creation; n+1 only by `reopen_group` on a rejected, non-admitted group; reopen replay returns the same generation | Authoritative, immutable |
| `group_decision` | PK `decision_id`; FK (`group_id`,`generation`); FK (`group_id`,`proposal_revision`) → `group_state` | `decision` ∈ {`rejected`,`deferred`}, `reason`, `actor_id`, `operation_pk`, `created_seq` | partial `UNIQUE(group_id, generation) WHERE decision='rejected'` (rejection replay is a no-op) | Authoritative, immutable |
| `approval` | PK `approval_id`; FKs (`group_id`,`review_generation`), (`proposal_id`,`proposal_revision`), (`source_id`,`source_revision`), `catalog_version`, `domain_id`, `approved_by` | all DS-10 §5.2 binding fields incl. `group_key`, `group_digest`, `context_digest`, `authority_binding_digest`, `text_sha256`, `catalog_digest`, `digest_profile`, `store_instance_id`, `lineage_id`, `approval_digest` (`prims.approval/1`), `approved_utc`, `approval_status` ∈ {`active`,`invalidated`,`suspended`,`consumed`}, `status_seq`, `consumed_by_operation_pk` | partial `UNIQUE(group_id) WHERE approval_status='active'`; transition trigger: active→{invalidated,suspended,consumed} only; content columns immutable | Authoritative, lifecycle-mutable |
| `approval_pin` | PK (`approval_id`,`object_id`,`object_revision`) | — | equals `group_pin` of the approved revision | Authoritative, immutable |
| `approval_ack` | PK (`approval_id`,`code`,`path`) | `code` ∈ review-candidate codes (e.g. `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, `GROUP_DUPLICATE_CANDIDATE`), `note` | approval refused unless every review-candidate code of the group state is acknowledged | Authoritative, immutable |
| `group_admission` | PK `group_id` (terminal across all revisions) | `proposal_revision`, `review_generation`, `approval_id` UNIQUE, `operation_pk` UNIQUE, `receipt_id` UNIQUE, `approved_by`, `commit_seq` | second admission → `ADM_GROUP_ALREADY_ADMITTED` regardless of operation ID | Authoritative, immutable |

**[PIN-01] `base` shape.** DS-10 §5.2 defines `base` as the *set* of disclosed historical pins and §6.2/§12 settle that a snapshot may hold several revisions of one object, while the §5.5 fixture encodes `base` as a map keyed by object ID. Physically, pins are stored as (`object_id`,`object_revision`) rows (`group_pin`, `approval_pin`), which represent both. The **digest preimage** of `base` must reproduce the DS-10 vectors byte-exactly; the recommended closure is: keep the map form when every object has one pinned revision (vectors unchanged), and require a DS-10 profile amendment before admitting a group that pins two revisions of one object. Until closed, such a group is held with `GROUP_SEMANTIC`, never silently reduced. Owner: DS-10 contract owner; consumer: WP02/WP03.

Lifecycle rules (DS-10 §5, DS-09 §6):

- **T-EDIT:** a new `proposal_revision` (same group key set, else rejected) + new `group_state`/`group_pin` rows for every group + `UPDATE approval SET approval_status='invalidated'` for **all** active approvals of the proposal (CD-02) — one transaction.
- **T-REJECT:** `group_decision(rejected)` + invalidate that group's active approvals. A rejected group is locked: edit/approve → `GROUP_REJECTED_LOCKED`. **T-REOPEN:** new `review_generation`; no approval revives.
- **T-APPROVE:** requires `review` authority, group `valid`, current proposal revision, not rejected in the current generation, not admitted, and an `approval_ack` row for each review-candidate code.
- **T-ADMIT (one dependency-closed group per transaction):** `BEGIN IMMEDIATE`; lineage/instance check; open integrity incident in scope → hold; operation lookup (replay → stored receipt after current evidence-authority check); `authorize(admit)` for the admitter; approver's current `review`; approval `active`, current generation, unconsumed, digests recomputed and equal; every pin available and authorized; source/catalog/policy current; dependency closure and temp-ID resolution; identifier uniqueness; `exclusive_interval` classification; duplicate actual-use representation; calibration applicability; group not admitted → insert records, revisions, relations, `field_evidence`, `exclusive_interval` rows, `group_admission`, approval `consumed`, `operation`, `receipt`, projection markers → `COMMIT`. No network or file effect inside (DS-10 §5.3).

## 10. Dataset, member, selection, artifact, location and managed bytes

| Table | Keys / FKs | Required fields | Uniqueness / checks | Class |
|---|---|---|---|---|
| `storage_root` | PK `root_id`; FK `domain_id` | `root_kind` ∈ {`external_reference`,`managed`,`working`}, `label`, `root_status`, `created_seq` | — | Authoritative |
| `root_binding` | PK `binding_id`; FK `root_id` | `local_path` (exact; private store data, never exported to public artifacts), `namespace_kind` ∈ {`local_fixed`,`removable`,`unc`,`unknown`}, `volume_evidence` JSON (validated: serial, label, filesystem), `verified_seq`, `binding_status` ∈ {`active`,`superseded`}, `created_seq` | rebind = new row; old observations never transfer (DS03_FILE_IDENTITY §1) | Authoritative |
| `location` | PK `location_id`; FK `binding_id` | `rel_path_native` (exact), `original_name`, `path_norm` (derived: collision detection only), `created_seq` | `UNIQUE(binding_id, rel_path_native)`; index `path_norm` | Authoritative, immutable |
| `location_observation` | PK `observation_id`; FK `location_id` | separate axis columns: `availability` ∈ {`present`,`missing_at_scan`,`offline`,`placeholder`,`unknown`}, `access` ∈ {`permitted`,`denied`,`unknown`}, `content_evidence` ∈ {`unobserved`,`metadata_only`,`verified`,`mismatch`,`unstable`}; `size`, `mtime_utc`, `os_file_id` (nullable), `digest` (nullable), `observed_utc`, `method`, `created_seq` | no combined state column (DS03_FILE_IDENTITY §2) | Authoritative, append-only |
| `artifact` | PK `artifact_id`; FK `domain_id` | `artifact_kind` ∈ {`single`,`compound`,`opaque`}, `created_seq` | — | Authoritative |
| `artifact_revision` | PK (`artifact_id`,`revision`) | `predecessor_revision` (nullable), `native_format` (nullable), `byte_count` (nullable), `digest_alg`,`digest` (nullable), `verification_status` ∈ {`expected`,`verified`,`mismatch`,`unavailable`}, `manifest_id` (nullable), `source_link`, `created_seq` | **no** uniqueness on digest (same bytes ≠ same observation: DS02_DATA_SEMANTICS Q03) | Authoritative, immutable |
| `replica_assertion` | PK (`artifact_id`,`revision`,`location_id`,`observation_id`) | `custody_role` ∈ {`external`,`working`,`managed`,`cache`}, `assertion_status`, `created_seq` | only on confirmed version match | Authoritative, immutable |
| `manifest_member` | PK (`manifest_id`,`manifest_revision`,`member_key`) | `role`, `native_rel_name`, `expected_digest`/`verified_digest` (nullable), `availability`, `dependency_kind` ∈ {`required`,`optional`,`unresolved`,`excluded`} | member key scoped to manifest revision | Authoritative, immutable |
| `dataset_member` | PK (`dataset_record_id`,`dataset_revision`,`member_key`); FK (`dataset_record_id`,`dataset_revision`) → `record_revision` | `role`, either (`artifact_id`,`artifact_revision`) **or** (`location_id`, `unresolved_reason`), `selection_record_id`/`selection_revision` (nullable), `coverage` | `CHECK` exactly one of exact artifact / unresolved observation; frozen unresolved never becomes exact (new dataset revision instead) | Authoritative, immutable |
| `managed_object` | PK `managed_id`; FK (`artifact_id`,`artifact_revision`); FK `intent_id` → `effect_intent` | `store_rel_path` (generated, create-exclusive), `digest`, `byte_count`, `managed_status` ∈ {`staged`,`finalized`,`missing`,`integrity_incident`}, `finalized_seq` | `UNIQUE(store_rel_path)` | Authoritative, lifecycle-mutable |
| `effect_intent` | PK `intent_id`; FK `operation_pk` | `effect_kind` ∈ {`intake`,`checkpoint`,`copy`,`backup`,`restore_inspect`,`promote`,`handoff`,`migrate`}, `plan_canonical` TEXT (kind-specific validated JSON), `plan_digest`, `intent_state` ∈ {`intent`,`staging`,`staged`,`verified`,`committed`,`held`,`unknown`,`abandoned`}, `state_seq` | transition trigger; never deleted | Authoritative, lifecycle-mutable |
| `effect_member` | PK (`intent_id`,`member_key`) | `expected_evidence` JSON, `outcome` ∈ {`pending`,`done`,`skipped`,`failed`,`unknown`}, `owned_stage_path` (nullable) | — | Authoritative, lifecycle-mutable |

Rules: dataset and selection are `record` kinds (identity/revision/attributes via §5); membership is the typed `dataset_member` table because pinning is integrity-critical. Reference is the default; managed bytes exist only by explicit checkpoint/attachment through the common effect sequence: **T-INTENT** (authorize source and destination, persist `effect_intent`) → stage create-exclusive outside the DB → verify → finalize no-replace → **T-LINK** (artifact revision + `managed_object` finalized + receipt) (DS03_PRESERVATION_LIFECYCLE §3; A4-01). Startup reconciliation scans only indexed `effect_intent` rows not in a terminal state and their owned stage paths; no tree scan. Ambiguous files are never deleted.

## 11. Integrity incidents and receipt integrity

| Table | Keys | Required fields | Class |
|---|---|---|---|
| `integrity_incident` | PK `incident_id` | `incident_kind` ∈ {`receipt_digest_mismatch`,`receipt_links_mismatch`,`missing_receipt`,`managed_bytes_missing`,`digest_mismatch`,`pointer_mismatch`,`lineage_conflict`,`schema_mismatch`}, `domain_id` (nullable), `scope_ref`, `detected_seq`, `incident_status` ∈ {`open`,`held`,`resolved`}, `resolution_ref` (nullable) | Authoritative, lifecycle-mutable |

- **Receipt integrity:** on replay and on restore verification, recompute `receipt_digest` from `receipt_canonical`, and recompute the receipt's `records`/`relations`/`source_links`/`unanchored_evidence` lists from the referenced rows; any difference opens `ADM_RECEIPT_INTEGRITY`. Records referencing an `operation_pk` without a receipt open `missing_receipt` (DS-10 §5.3).
- Incidents are written in their **own** short transaction (the failing transaction rolls back). An open incident in scope makes admission/replay in that scope return `held`; it never auto-retries or infers success. Resolution is an explicit owner operation recorded by reference.

## 12. Source and evidence links; indexing and bounded search

- Source links: `field_evidence` (§6) plus `source_attachment`. Query "records from source S" = `field_evidence` by (`source_id`,`source_revision`) joined to authorized targets.
- **Per-domain FTS5** virtual tables `fts_d<domain_ordinal>` (trigram tokenizer; columns `doc_kind`, `doc_ref`, `body_norm`), created in the domain-creation transaction [D-05]; derived asynchronously from `projection_marker` (PK `marker_seq`; `domain_id`, `doc_kind`, `doc_ref`, `change_seq`) and `projection_state` (PK (`domain_id`,`projection`); `applied_seq`, `indexer_version`, `policy_revision`). Matching is computed only inside the authorized domain's table (no post-filtering of a mixed index: DS11_AUTHORITY_DOMAINS §7.1).
- Candidate lookup order (DS-09 §5): verified identifier → exact alias (`record_alias.alias_norm` index) → scoped context → substring (FTS for ≥3 code points, escaped bounded `LIKE` scan capped at 500 rows otherwise). Page default 20, max 50; snapshot ≤ 100; every result carries `match_class`, expected revision and coverage (`complete_within_scope`, `truncated`, `index_applied_seq`, `pending_unindexed`). "No candidates" means none within the stated bounded scope.
- R1 has **no delete path** for authoritative rows. A lawful-purge request is handled as an owner-directed incident: restrict the scope (domain status `restricted`), and perform purge as a reviewed migration-class operation with backup coverage analysis. This is a known residual (A1-07; plan §11), not automation.

## 13. Schema versions, migrations and rollback

| Table | Keys | Required fields | Class |
|---|---|---|---|
| `schema_migration` | PK `to_version` | `from_version`, `migration_digest`, `app_build`, `applied_seq`, `outcome` ∈ {`applied`,`failed_rolled_back`} | Authoritative, immutable |

- Three version axes stay separate: physical `schema_version` (also `PRAGMA user_version`), scientific `catalog_version`/`type_version`, record revisions; export format version is a fourth (DS11_BACKUP_RECOVERY_MIGRATION §6).
- **Forward-only scripted migrations** shipped with the application, each with a digest. Procedure: verified independent backup → copy the store to a staged location → migrate the copy in one transaction where possible → structural checks (`foreign_key_check`, `integrity_check`) and **semantic fingerprint** comparison (IDs, revisions, relations, pins, field evidence, receipts recomputed) → open-export round trip → owner-confirmed activation of the migrated copy as a `migration` lineage; the pre-migration store is retained unchanged.
- **Rollback** = reopen the retained pre-migration store **only if no new writes occurred** in the migrated store; otherwise rollback is a separate reconcile plan (no automatic reverse migration; A4-05).
- A build refuses to write a store whose `schema_version` is newer than it supports; it may open it read-only only if that version is listed as read-compatible.
- Catalog evolution: additive type versions in a new `catalog_version`; changed meaning = new type version plus an explicit reviewed mapping; old records keep their pinned `type_version`.

## 14. Backup, independent destination, restore inspection and authorized promotion

- **T-BACKUP-INTENT:** `authorize(backup)`, persist `effect_intent(backup)` with destination binding, scope and generation ID. R1 has no managed-byte deletion or cleanup path at all, so required versions are protected by construction; a test asserts that no such path exists (A4-01 "durable conservative protection").
- **Snapshot:** taken by the service worker with the SQLite online backup API from the writer connection while no other write is admitted (the worker serializes all writes), producing the cutoff `commit_seq` and lineage. Managed bytes are copied by digest from the finalized set; external references are listed as references only.
- **Destination layout:** generation directory created exclusively; members; destination-side manifest (store/instance/lineage, cutoff, schema and catalog versions, member digests and sizes, external-reference list, exclusions, tool version); completion marker written last, no-replace. Completion is established at the destination, not by the local `backup_catalog` (derived).
- **Restore inspection (T-RESTORE):** requires current independent restore authority (owner evidence held outside the backup, not grants inside it); validates layout/marker/manifest/digests; copies to a new, separate, non-existing target; then, **in the copy**, writes a new `store_instance_id`, a `restore_inspection` lineage whose parent is the backup cutoff, `store_role='restore_inspection'`, and sets every `active` approval to `suspended`. Old-lineage requests need no write: any late response fails the lineage check (`REC_OLD_LINEAGE`, held before parse). Inspection stores refuse writes and persist no held responses.
- **Verification beyond `integrity_check`:** FK check; recompute digests of receipts, approvals, contexts and proposal payloads; semantic fingerprint vs manifest; pointer recomputation; managed-byte digests; field-evidence ↔ receipt link equality.
- **Promotion (T-PROMOTE; disaster or handoff):** owner-authorized, from a verified `recovery_candidate` copy; persists `effect_intent(promote)`; for handoff, the old store's `writer_designation` must first be durably `retired` with its cutoff (old store transaction), and the candidate must match that cutoff; for disaster replacement, the old node is recorded as `unverified/lost` and a new recovery lineage is created. The promoted copy gets a new `store_instance_id`, `writer_generation+1`, a `promotion` lineage, `store_role='primary'` and `designation_state='active'`; historical approvals stay suspended, attempts stay inert, and loss of interval is reported as unknown (DS11_LOCAL_STORE_WRITER §§6–7; BRM §5). Promotion is a new R1 capability beyond DS-10 V1 and is critical-risk (plan §9 G4).

## 15. Transaction boundary summary

| ID | Transaction | Atomic contents | Outside the transaction |
|---|---|---|---|
| T-GEN | Genesis | setup intent file written first (store root, before DB); then one transaction: `store_meta`, genesis `lineage`, `writer_designation(active)`, owner `actor`, `domain`, `domain_policy`, owner `grant_` rows, `catalog_version`/`type_def`/`relation_type_def`, FTS table per domain | directory creation (exclusive), descriptor write after commit |
| T-CAP | Capture / correction | operation, source revision, attachments, receipt, marker | attachment byte staging (separate effect) |
| T-MAN | Manual create/revise | operation, record/revision, relations, field evidence (manual), exclusive intervals, receipt, markers | — |
| T-REQ / T-DISPATCH / T-INGEST | AI request path | §8.3 | context serialization (pure), transport, parsing/validation (pure) |
| T-EDIT / T-REJECT / T-REOPEN / T-APPROVE / T-DEFER | Review | §9 | — |
| T-ADMIT | Admission | §9 | — |
| T-INTENT / T-LINK | File effects | §10 | stage, copy, hash, finalize |
| T-BACKUP-INTENT / snapshot / completion | Backup | §14 | transfer, destination manifest, marker |
| T-RESTORE / T-PROMOTE / T-RETIRE | Recovery | §14 | file copy and verification |
| T-MIGRATE | Migration | §13 (on staged copy) | copy, verification, export round trip |
| T-INCIDENT | Integrity incident | incident row | — |
| T-PROJ | Projection apply | FTS rows + `projection_state` | — |

No transaction spans a model call, UI review, bulk IO or network effect (projection §2).

## 16. Gap closure map (exploration → this contract)

| Gap (exploration limitation) | Closure here |
|---|---|
| Durable capture idempotency | `operation` (§8.1) with DS-09 scope; T-CAP |
| Multiple historical candidate revisions | `request_candidate`, `group_pin`, `approval_pin` keyed by (`object_id`,`revision`); [PIN-01] for digest shape |
| Current authority | `domain_policy` + `grant_` + in-transaction `authorize` (§4); restore never uses restored grants (§14) |
| Review generations | `review_generation` (§9) |
| Rejected-group reopen | `group_decision` partial unique + T-REOPEN |
| Consumed approvals | `approval.approval_status='consumed'` + `group_admission` terminal (§9) |
| Per-field evidence | `field_evidence` (§6), receipt link equality (§11) |
| Interval conflicts | `exclusive_interval` + interval algebra [D-03] (§7) |
| Receipt integrity | canonical receipt + digest + recomputation, `integrity_incident` (§11) |
| Authorized restore and promotion | §14 with `lineage`, `writer_designation`, `effect_intent(promote)` |

**V1-P11 vs cf01 (recorded clarification):** V1-P11 states that a binding with zero calibration edges is a *valid slot state* (optionality of `calibration_refs`); it is not evidence that calibration was valid, unnecessary or unused, and it does not make the cf01 group admissible without review. The cf01 `11:30` boundary stays `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` under §7, admissible only with an explicit `approval_ack` (acceptance record, V1-P11 disposition; DS-10 §2.8).

## 17. Open decisions recorded here

| ID | Decision | Proposed | Closure route |
|---|---|---|---|
| D-01 | ID format | prefixed UUIDv4 text | WP01 review |
| D-02 | DEV vs real-use store separation | `store_meta.dev_profile` + path registry check | WP01; gate 3 negative test |
| D-03 | Interval algebra for coarse/unknown bounds | possible-range half-open algebra, §7 | WP01 + DS-04/05/10 owner review before WP03 freeze |
| D-04 | Issuer in capture scope | fixed per operation kind | WP01 |
| D-05 | FTS layout | one trigram FTS table per domain | WP01; V-05/V-06 measurement |
| PIN-01 | `base` digest shape with multiple revisions per object | §9 | DS-10 owner before WP02/WP03 freeze |
| PIN-02 | Undefined logical types `ActorRef` detail and `IdentifierClaim` (DS-04 notation) | `actor` table + `identifier_claim` (§4, §5) | DS-04 owner confirmation |
| PIN-03 | Where location/custody live (state aspect vs relation) and optical path as instrument vs structure group (DS-04/05 open items) | relations `located_at`/`custody_of` and `structure_group` kind, per the minimum contracts' relation tables | DS-04/05 owner before WP04 |
