# WP02 early pure logic - integration contract (R1-I02-A02, revised by R1-I02-A02-RP01, RP02 and RP03)

Status: early checkpoint, **not frozen**, not accepted. It records what `product/prims/ai/` provides, what it
expects from other work packages, and what it deliberately does not do. Authoritative behavior remains
`architecture/DS10_R1_MINIMUM_CONTRACT.md` (V1) and the WP01 shared interfaces once frozen. The Owner-approved
interpretations I-04, I-05, I-09, I-10, I-11 and I-12 are recorded in the claim
`R1-I02-A02` / `repair_authorization` (`development/R1_IMPLEMENTATION_CLAIMS.json`); this file does not edit shared
architecture documents.

## 1. Provided (pure, standard library only)

| Module | Entry points | Notes |
|---|---|---|
| `wire` | `RawResponse.of(bytes)`, `parse_response(raw, limits)` | Three distinct stages: raw bytes (`raw_sha256` only), `ParsedResponse` (JSON value), validated content (`ValidatedProposal`). Failure -> `ParseFailure` = `rejected/RESP_STRUCTURE` with a finite CANON_* detail token. |
| `context` | `build_context(ContextInputs, DigestPort)`, `check_context_shape`, `check_context_binding`, `decide_clock`, `instant_problem`, `text_sha256`, `authority_preimage`, `authority_binding_digest` | Builds the exact DS-10 section 6.2 disclosed object (two variants, section 4). `check_context_shape` is total (never raises) and validates every candidate field exactly, including `label` (text) and `aliases` (list of text), independent of any digest. Local authority metadata is never disclosed. |
| `envelope` | `LocalState`, `gate_before_parse`, `check_envelope`, `check_group_identity` | Wire-key contract faults only (section 3, I-05). Authority/lineage/binding gates run before any response byte is read. |
| `groups` | `validate_group`, `intra_response_duplicate_warnings` | Group independence: a defective group never invalidates a valid sibling. Exact provenance paths, slot kinds, pending rule. |
| `revision_set` | `pins_of_group`, `derive_base`, `verify_base`, `group_binding_preimage` | PIN-01 (V1-P13, V1-N29). `base` is always derived locally; a supplied value is only compared. Unchanged by RP01. |
| `pipeline` | `validate_response`, `validate_parsed` -> `ValidationOutcome` | `kind` in `reviewable \| rejected \| held \| denied \| context_invalid`. Never raises for a malformed context. |
| `codes` | code constants, `Finding` (`outward()`, `parse_state`, `attempt`), `ACTIONABILITY` | Existing DS-10 namespaces only; no new code, state or wire kind. |

No module performs I/O, reads a clock, uses randomness, reads the environment, or imports `prims.core`,
`prims.store`, `prims.service` or `prims.catalog`. `test_purity.py` enforces this.

## 2. Ports (dependency injection)

`prims/ai/ports.py` states the *minimal expected* interface; it is a request to WP01, not a copy of any WP01
signature. The current Foundation reference `a0ef01e9...` is unfrozen and under a separate bounded repair; it is neither
merged nor a mandatory early-logic dependency. The independent reviewer confirmed its canonical API is compatible with the
digest and strict-parser expectations below.

- `DigestPort.digest(domain, value) -> "sha256:..."`: the only canonical digest source. WP02 has no second
  serializer. Missing port -> `MissingSharedPort` (fail closed). Optional use at the validation boundary: the context's
  `catalog_digest` and a caller-supplied expected context digest are re-verified when a port is passed. Supplying an
  expected digest *requests* verification: without a usable port the result is `context_invalid` /
  `digest_port_unavailable`, never a silent pass (RP02). With neither argument nothing is requested and nothing is checked.
  RP03 (DG-I01..I03): port lookup, member access and invocation are all inside finite exception handling
  (`digest_port_unavailable`, `context_not_canonicalizable`); the supplied `catalog_digest`, the expected context digest
  and every recomputed value must have the DS-10 form `sha256:` + 64 lowercase hex characters *before* equality is
  considered (`catalog_digest_malformed`, `expected_context_digest_malformed`, `recomputed_digest_malformed`), so equal
  malformed strings never verify. Algorithm, domains and historical values are unchanged; no second canonicalizer.
- `SharedCatalogValidator`: `check_object`, `check_relation`, `allows_logical_reference`, `reference_slots`,
  **`qualifier_evidence_required`** and **`allows_pending_participant`** (added by RP01) and
  (the RP02 method `participant_identity_attributes` was **withdrawn** by RP03: participant identity is not derived from attributes).
  - `SlotRule.kind`: `edge_only` (mandatory actual-use edge; an `unknowns` entry may never replace it), `edge_or_unknown`
    (exactly one of edge / unknown), `optional` (edge, explicit unknown or neither; both is contradictory).
  - `qualifier_evidence_required(catalog, rel_type)`: names of catalog-declared *scientific* qualifiers that need their own
    `qualifiers.<name>` evidence (`role` and `evidence_status` are grounded by `$assertion`). WP02 holds no catalog knowledge.
  - `allows_pending_participant(catalog, rel_type, endpoint)`: endpoint-specific catalog permission for the
    `unresolved_participant` declaration (RD01-I03). Necessary, never sufficient (section 6).
  - The declaration itself is the catalog-declared **relation qualifier** `unresolved_participant` (value `subject` or
    `object`) in the existing `qualifiers` container, validated by `check_relation` and `qualifier_evidence_required`
    like any other qualifier; WP02 additionally always requires its own `field_evidence` entry
    (`qualifiers.unresolved_participant`). The labeled test double declares it optional. Not a new wire field.
  - `Problem(code, path, reason)`: WP02 reports only locations in `SAFE_LOCATIONS` and reasons in `SAFE_REASONS`; anything
    else becomes `operation` / `shared_validator_problem`. No port text or path is forwarded.
- `LocalState`: authority, lineage, request binding, context currency and scope consistency are *facts supplied by the
  caller from authoritative local state*. WP02 never decides authority.

Tests use `wp02_support/doubles.py`, labeled "TEST DOUBLE - NOT THE WP01 ENGINE". Agreement of the double with the DS-10
accepted digests shows the double reproduces the spec vectors; it is **not** evidence about, or acceptance of, a
production catalog engine.

## 3. Group-local vs envelope-wide classification (I-05, corrected by RP01)

| Fault | Scope | Result |
|---|---|---|
| Malformed/size/depth/duplicate key/non-finite/BOM/non-UTF-8 | envelope | `rejected/RESP_STRUCTURE` |
| Count limits (groups, operations, temp IDs, unresolved) | envelope | `rejected/RESP_STRUCTURE` (I-02); found on an already decoded response, so `parse_state` is `parsed` (RP02) |
| Unknown or missing key at top level, `source`, group (incl. `group_key`, `summary`, `operations`), or operation (any key except `anchor`); unknown operation name; any `depends_on`; duplicate `group_key`; defective `unresolved` item | envelope | `rejected/RESP_SCHEMA` |
| Absent or invalid operation `anchor`, invalid nested/evidence anchor | owning group | `blocked/GROUP_ANCHOR` |
| Wrongly typed operation containers or scalars (`attributes`, `qualifiers`, `field_evidence`, `subject`, `object`, `label`, `temp_id`, `type`, `rel_type`, `unknowns`) | owning group | `blocked/GROUP_SEMANTIC` |
| Unknown/hidden pin, undisclosed exact pair | owning group | `blocked/GROUP_REF_UNAVAILABLE` |
| Evidence: missing, shape/enum, path not an asserted value, basis rules, stated/inferred/pending consistency | owning group | `blocked/GROUP_SEMANTIC` (anchor part `GROUP_ANCHOR`, trusted-reference part `GROUP_TRUSTED_CONTEXT`) |
| Slot rules (edge-only, edge-or-unknown, optional), `pending` rule | owning group | `blocked/GROUP_SEMANTIC` |
| Temp-id duplicate / cross-group reference | owning group | `GROUP_TEMP_DUPLICATE` / `GROUP_INDEPENDENCE` |

Wire *keys* are the contract of the envelope; operation *content* belongs to the group it sits in. A defective group never
changes a valid sibling; all groups blocked -> `held/NO_REVIEWABLE_GROUP`.

## 4. Context variants (Owner-approved I-09) and clock validity (P1-04)

| Variant | `source.captured_at` | `trusted_context` | Disclosure scope |
|---|---|---|---|
| Trusted valid device clock | exact accepted literal | object with `ctx:source.captured_at` = same literal | includes `source.captured_at` |
| Untrusted, unknown, user-stated or unusable clock | omitted (never null) | object retained, entry omitted | the fields actually disclosed |

The original supplied clock facts are retained locally in `ContextSnapshot.clock_decision` (`original_trust`,
`original_value`, `reason`), outside the disclosed context and outside every digest. No other timestamp or TimeExpr kind is
invented; context and authority digests use the existing accepted profiles. Historical trusted fixtures and values are
unchanged (`test_rp01_repairs.P104AndI09ContextVariants`); the untrusted variant is the labeled fixture
`product/fixtures/ai/test_profiles/untrusted_clock_context.json` (digests computed with the test double; **not accepted spec
values**).

A device timestamp is trusted only if the *supplied* facts are a usable RFC 3339 instant: ASCII `YYYY-MM-DDThh:mm:ss[.f]`
with `Z` or `+/-hh:mm`; real calendar date (leap years), hour <= 23, minute <= 59, second <= 59 (no leap second), offset
minutes <= 59 and offset within UTC-12:00..UTC+14:00; and not `-00:00` (the RFC 3339 4.3 unknown-local-offset
convention). The accepted literal is preserved byte-for-byte. This validates supplied facts only; verification of the
real Store clock profile is future work (CR-06).

Context shape is checked totally at the validation boundary: exact field set and types, source text vs `text_sha256`,
catalog version vs catalog, V1 trusted-reference surface limited to `ctx:source.captured_at`, the `captured_at` /
trusted-context pairing and usability. Failure -> `ValidationOutcome(kind="context_invalid", context_problems=<finite
tokens>)`. This does not replace the dispatch-time authority recomputation.

## 5. Interpretation register - complete disposition (I-01..I-12)

| ID | Reading | Disposition after RP01 |
|---|---|---|
| I-01 | The group `summary` key is required. | Unchanged (envelope wire key). Open for DS-10 owner confirmation. |
| I-02 | Count-limit violations are `rejected/RESP_STRUCTURE`. | Unchanged. Open for DS-10 owner confirmation. |
| I-03 | A defective `unresolved` item is an envelope `RESP_SCHEMA` rejection (it belongs to no group). | Unchanged. |
| I-04 | Simultaneous-fault ranking. Pre-parse gate: lineage (`REC_OLD_LINEAGE`), then authority/scope (`AUTH_NOT_FOUND_OR_DENIED`), then pre-dispatch binding (`REQ_BINDING`). After parse: request_id (`REQ_BINDING`), source id/revision (`REQ_SOURCE`), source hash (`RESP_SOURCE_INTEGRITY`), catalog/stale (`REQ_CONTEXT_STALE`), domain (`RESP_DOMAIN`); then shape, limits, group-shape, unresolved. | **Owner-approved and aligned.** The documented order equals the implementation (tested). The three lifecycle points are distinct and `Finding.parse_state` says which applies (section 7). |
| I-05 | Envelope contract failures reject the envelope; local anchor and semantic failures block their owning group. | **Owner-approved; corrected.** Section 3. Previously absent anchors and wrongly typed containers rejected the envelope (defect P1-01). |
| I-06 | Undeclared logical ref / dangling temp ref -> `GROUP_SEMANTIC`; cross-group temp ref -> `GROUP_INDEPENDENCE`. | Unchanged. |
| I-07 | `GROUP_SCOPE` is not decidable from the model-facing context; deferred. | Unchanged; needs authoritative domain facts (CR-09/CR-10). |
| I-08 | A relative TimeExpr with a resolved `value` but no `reference_time` is `GROUP_TRUSTED_CONTEXT` (DC-01). | Unchanged. |
| I-09 | Untrusted clock omits `captured_at`. | **Owner-approved variants (section 4).** Clock validity tightened (P1-04). Replaces the former open question (CR-07 closed). |
| I-10 | `retryable`/`user_action` values are WP02 interpretations. | **Owner-approved: existing namespaces only.** Shared mapping aligns at integration (CR-03). Pure validation faults are never reported as unknown durable outcomes; `context_invalid` has no response code and no attempt consequence (RD-05). |
| I-11 | `pending` has no extra check; optional slots unconstrained. | **Superseded (RP01), reshaped by RD-01 (RP03).** Pending requires, for one endpoint: a valid reference, endpoint-specific catalog permission, the catalog-declared `unresolved_participant` declaration with its own evidence, and unknown-basis assertion evidence. Identity, attribute completeness and relation status are independent (RD01-I01); an identified participant with unknown attributes keeps its stated/inferred associations. Slots stay edge-only / edge-or-unknown / optional (section 6). **No pending edge is currently representable (RD-01 gap, section 6).** |
| I-12 | Outward scope is the group index. | **Owner-approved:** a pure, pre-persistence locator, not a durable group ID; the authorized service maps it to `group_id` (CR-09). |

## 6. Provenance, pending and slots (P1-02, P1-03)

- Evidence is keyed by the asserted path: `attributes.<name>`, `qualifiers.<name>`, `unknowns.<slot>`, relation `$assertion`.
  A descendant path is evidence only for a `time` *interval* value: `.start` / `.end` when present, and `.boundary`
  (DS-10 2.3.1). A scalar has no descendants; an invented path is refused (`evidence_for_unasserted_field`).
- Every present `anchor` and every present `context_ref` is verified exactly, whatever the evidence `basis`.
- A catalog-declared scientific qualifier present on a relation needs `qualifiers.<name>` evidence (via the port).
- **Participant identity and `pending` (RD-01, RP03; RD01-I01..I08).** Object identity, scientific attribute completeness
  and relation `evidence_status` are independent. WP02 never derives "unresolved" from attributes: a specimen "S1" with
  unknown material is an identified specimen and its properly evidenced stated/inferred associations are valid.
  The only declaration is the catalog-declared relation qualifier `unresolved_participant: "subject" | "object"` naming one
  endpoint, with its **own** `field_evidence` entry distinct from `$assertion`. Conditions (all for the declared endpoint):
  valid reference; endpoint-specific permission; the declaration's evidence; unknown-basis `$assertion`; `evidence_status:
  pending`. A declaration on a stated/inferred relation is contradictory (`declaration_requires_pending`); `pending` without
  the declaration is refused (`pending_without_declared_unresolved_participant`); a temp ID, an ordinary Unknown value, an
  `unknowns` slot or relation-level unknown evidence alone is never a declaration. A pending edge never satisfies a slot.
- **Representability gap (RD-01, stop condition).** DS-04 3.4 models a participant as `Ref | unresolved`, but a DS-10
  `add_relation` endpoint is always a reference, and the three legal forms each name a concrete record: an exact pin or
  logical reference names an established identity (a declaration contradicts it: `declaration_contradicts_established_identity`);
  a group-local `temp_id` names a *new* object, and pure validation cannot distinguish a source-grounded record from a
  placeholder created only to give the edge an endpoint (`pending_participant_not_representable`). Minimal counterexample:
  source "A specimen was measured. Which specimen is not stated." requires `measured_specimen(event -> ?)`. So **no pending
  edge is accepted** and no fabricated edge is produced; the information is preserved by the existing top-level
  `unresolved` mention (with `candidate_ids`, no arbitrary selection). An Owner decision is needed on how a genuine
  unresolved participant is to be represented (for example a source-grounded anonymous-mention object with an explicit
  rule, an unresolved endpoint form, or deferral of positive pending to a later checkpoint). **Owner decision (recorded after RP03, via the session chat): defer the positive pending case.** Until a later
  checkpoint decides the representation, the early-logic positive pending case is **not** claimed; every pending edge is
  refused by design, conservatively, and the unresolved mention is the supported representation. Evidence: `tests/wp02/test_rp03_identity.py` (`RepresentabilityGap`).
- Slots: `edge_only` (`binding_of_attempt`, `binding_uses_instrument` in the CF02 test profile) - edge required, unknown
  refused; `edge_or_unknown` (`plan_ref`, `configuration_ref`) - exactly one; `optional` (`calibration_refs`) - edge, explicit
  unknown or neither, never both.

## 7. Received-request lifecycle (P2)

| Lifecycle point | Code | `parse_state` | Notes |
|---|---|---|---|
| Local pre-dispatch binding failure | `REQ_BINDING` (`pre_dispatch_binding`) | `never_parsed` | attempt `not_parsed` |
| Mismatch found in an already parsed response (request/source/catalog/domain echo) | `REQ_BINDING` / `REQ_SOURCE` / `RESP_SOURCE_INTEGRITY` / `REQ_CONTEXT_STALE` / `RESP_DOMAIN` | `parsed` | never labeled "not parsed" |
| Decoded response rejected by a count limit (e.g. more than 16 groups) | `RESP_STRUCTURE` (`CANON_SIZE`, stage `decoded`) | `parsed` | existing code kept; distinct from malformed JSON / byte limits (`parse_failed`) |
| Old-lineage response/hold row after restore | `REC_OLD_LINEAGE` (`held_before_parse`) | `never_parsed` | held before parse |
| Authority/scope failure | `AUTH_NOT_FOUND_OR_DENIED` | `never_parsed` | no write |

## 8. Compatibility requests (refined; CR-01..CR-10 preserved)

| ID | Request (state after RP01) |
|---|---|
| CR-01 | Shared `DigestPort` (domain-separated canonical digest), verified against DS-10 3.4/3.5/P13 vectors. Minimum adaptation: a thin adapter over the WP01 canonical API; WP02 keeps no serializer. |
| CR-02 | Shared catalog declarations: reference slots with kind (edge-only / edge-or-unknown / optional), logical-navigation positions, **endpoint permission for the `unresolved_participant` declaration qualifier** (RP03; replaces the withdrawn identity-attribute declaration), **scientific qualifiers needing evidence**. Exposed as `reference_slots`, `allows_logical_reference`, `allows_pending_participant`, `qualifier_evidence_required`. |
| CR-03 | Alias `codes.py` constants and `Finding` to the shared error namespace; align the `context_invalid`, parsed-echo-mismatch and `parse_state` mapping without a competing registry (I-10). |
| CR-04 | If WP01 provides a strict JSON parser (duplicate keys, floats, 2^53, surrogates, depth, BOM), `wire.py` delegates; agreement tests on the V1-N10 vectors are required either way. |
| CR-05 | Define the shared `Problem`: finite locations and reason tokens (WP02's `SAFE_LOCATIONS` / `SAFE_REASONS` are the proposed starting set). |
| CR-06 | Map the real Store capture-clock profile onto the four trust classes and verify it authoritatively; WP02 validates only supplied facts (section 4). |
| CR-07 | **Closed** by the Owner-approved I-09 omission rule; no further WP01 action except preserving the variants when freezing the context. |
| CR-08 | Actual-use overlap/conflict semantics (V1-P08, P10, N16-N19): typed half-open interval comparison and active-binding lookup. WP02 does not decide `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`. |
| CR-09 | Authoritative `group_id -> group_key` mapping for `check_group_identity`, and mapping of the pure group index (I-12) to `group_id`. |
| CR-10 | Cross-request / cross-source duplicate-review candidates from an authorized store query; later authorized query and admission work. |

## 9. Remaining contract decisions (not decided here; no authority invented)

| ID | Decision needed |
|---|---|
| RD-01 | Declaration form approved by the Owner (relation qualifier `unresolved_participant`, RD01-I01..I08). **Positive pending case: deferred by Owner decision** (chat, after RP03) to a later checkpoint; how a genuinely unresolved participant is carried by an edge endpoint (section 6 gap) stays open and WP02 invents no identity model. Project Control should record the deferral in the claim; this file does not edit shared records. |
| RD-02 | Broader catalog multiplicity: e.g. whether more than one `binding_uses_instrument` edge, or several `attempt_realizes_plan` edges, are legal. WP02 enforces presence/absence only. |
| RD-03 | Whether evidence descendant paths beyond interval `.start/.end/.boundary` (e.g. quantity unit, uncertainty) are permitted, and who declares them. |
| RD-04 | Which relation qualifiers are "scientific" is catalog-declared; the declaration form is a WP01/WP04 decision. |
| RD-05 | Shared persistence outcome (attempt consequence) for (a) a parsed-response echo mismatch that DS-10 4.2 only lists for the pre-dispatch case, and (b) `context_invalid`. |
| RD-06 | Offset range policy (UTC-12:00..UTC+14:00) and acceptance of lowercase `t`/`z` (refused here, conservatively). |
| RD-07 | I-01 / I-02 confirmation by the DS-10 owner. |

## 10. Obligations of future service integration (not implemented here)

- **T-REQ**: build `ContextInputs` from committed saved source and an authorized candidate snapshot; persist
  `ContextSnapshot.context`, digests, the local clock evidence and local authority metadata; supply `LocalAuthority`.
- **T-DISPATCH**: attempt lifecycle, route registry, secrets, transport. WP02 sees only raw bytes.
- **T-INGEST**: build `LocalState` from instance/lineage/suspension state; pass the `DigestPort` and the stored context
  digest to `validate_response`; persist the raw hash, the outcome and per-group status in one transaction; held-response
  storage and no-resend; handle `context_invalid` as a local integration fault.
- **Approval/admission (WP03)**: call `revision_set.derive_base` / `verify_base` at the real approval and admission call
  sites; refuse any non-canonical base with `APPR_DIGEST_MISMATCH` and never repair it.
- **Outward diagnostics**: use `Finding.outward()` only; it carries no model or context values.
- **Later authorized query and admission work**: overlap/conflict (CR-08), duplicate review (CR-10), group identity (CR-09).

## 11. Explicit non-goals of this checkpoint

Persistence, request/attempt service methods, held-response storage, route registry or secrets, HTTPS or any provider
transport, manual bridge file effects, DPAPI, authority decisions, WP03 review/admission, RV-04, I-2, GUI, production catalog
lowering and admission enforcement, and any claim of full WP02 acceptance or interface freeze.
