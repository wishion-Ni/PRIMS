# WP02 early pure logic - integration contract (R1-I02-A02)

Status: early checkpoint, **not frozen**, not accepted. It records what `product/prims/ai/` provides, what it
expects from other work packages, and what it deliberately does not do. Authoritative behavior remains
`architecture/DS10_R1_MINIMUM_CONTRACT.md` (V1) and the WP01 shared interfaces once frozen.

## 1. Provided (pure, standard library only)

| Module | Entry points | Notes |
|---|---|---|
| `wire` | `RawResponse.of(bytes)`, `parse_response(raw, limits)` | Three distinct stages: raw bytes (`raw_sha256` only), `ParsedResponse` (JSON value), validated content (`ValidatedProposal`). Failure -> `ParseFailure` = `rejected/RESP_STRUCTURE` with a finite CANON_* detail token. |
| `context` | `build_context(ContextInputs, DigestPort)`, `check_context_shape`, `decide_clock`, `text_sha256`, `authority_preimage`, `authority_binding_digest` | Builds the exact DS-10 section 6.2 disclosed object. Local-only authority metadata is never disclosed. |
| `envelope` | `LocalState`, `gate_before_parse`, `check_envelope`, `check_group_identity` | Authority/lineage/binding gates run before any response byte is read. |
| `groups` | `validate_group`, `intra_response_duplicate_warnings` | Group independence: a defective group never invalidates a valid sibling. |
| `revision_set` | `pins_of_group`, `derive_base`, `verify_base`, `group_binding_preimage` | PIN-01 (V1-P13, V1-N29). `base` is always derived locally; a supplied value is only compared. |
| `pipeline` | `validate_response`, `validate_parsed` -> `ValidationOutcome` | `kind` in `reviewable \| rejected \| held \| denied`. Reviewable carries `ValidatedProposal` with per-group status. |
| `codes` | code constants, `Finding`, `ACTIONABILITY` | Existing DS-10 namespaces only; no new code, state or wire kind. |

No module performs I/O, reads a clock, uses randomness, reads the environment, or imports `prims.core`,
`prims.store`, `prims.service` or `prims.catalog`. `test_purity.py` enforces this.

## 2. Ports (dependency injection)

`prims/ai/ports.py` states the *minimal expected* interface; it is a request to WP01, not a copy of any WP01
signature (the Foundation candidate `95827164` is under BD02 redesign and is not frozen).

- `DigestPort.digest(domain, value) -> "sha256:..."`: the only canonical digest source. WP02 has no second
  serializer. Missing port -> `MissingSharedPort` (fail closed).
- `SharedCatalogValidator`: `check_object`, `check_relation`, `allows_logical_reference`, `reference_slots`.
  Typed-value, unit, enum and relation-profile semantics belong to WP01.
- `LocalState`: authority, lineage, request binding, context currency and scope consistency are *facts
  supplied by the caller from authoritative local state*. WP02 never decides authority.

Tests use `wp02_support/doubles.py`, labeled "TEST DOUBLE - NOT THE WP01 ENGINE". Agreement of the double with
the DS-10 accepted digests shows the double reproduces the spec vectors; it is not evidence about the WP01 engine.

## 3. Interpretation register (WP02 readings of DS-10 where it is silent)

| ID | Reading | Where |
|---|---|---|
| I-01 | The group `summary` key is required. | `envelope` |
| I-02 | Count-limit violations (groups, operations, temp IDs, unresolved) are `rejected/RESP_STRUCTURE`. | `envelope.check_limits` |
| I-03 | A defective `unresolved` item is an envelope-level `RESP_SCHEMA` reject (it belongs to no group). | `envelope.check_unresolved` |
| I-04 | DS-10 does not rank simultaneous envelope faults. Gate order: lineage, authority/scope, binding. Echo order: request_id, source id/revision, text hash, catalog/stale, domain; then shape. | `envelope` |
| I-05 | Unknown/missing keys at envelope, group or operation level and any `depends_on` are envelope `RESP_SCHEMA`; anchor, ref, evidence and attribute-content faults are group-level. | `envelope`, `groups` |
| I-06 | Logical ref not declared by the catalog -> `GROUP_SEMANTIC`; dangling temp ref -> `GROUP_SEMANTIC`; cross-group temp ref -> `GROUP_INDEPENDENCE`. | `groups` |
| I-07 | `GROUP_SCOPE` is not decidable from the model-facing context (candidates carry no domain); deferred. | - |
| I-08 | A relative TimeExpr with a resolved `value` but no matching `reference_time` is `GROUP_TRUSTED_CONTEXT` (DC-01). | `groups` |
| I-09 | An untrusted/unknown/user-stated capture clock omits `source.captured_at` and its `trusted_context` entry, and the disclosure scope is derived from the fields actually present. The alternative (a null value) would add a wire form; flagged for WP01/DS-10 owner. | `context` |
| I-10 | `retryable` / `user_action` values in `ACTIONABILITY` are WP02 interpretations; the section 4.4 object shape belongs to DS-12. | `codes` |
| I-11 | `evidence_status: pending` has no extra check; optional slots have no edge-versus-unknown constraint. | `groups` |
| I-12 | Group outward scope is the group *index*; the model's `group_key` is never echoed. | `codes.Finding` |

## 4. Compatibility requests (for WP01 / WP03 / DS-10 owner)

| ID | Request |
|---|---|
| CR-01 | Provide the shared `DigestPort` (domain-separated canonical digest) and verify against DS-10 section 3.4/3.5/P13 vectors. |
| CR-02 | Shared catalog declarations for reference slots (edge-or-unknown), required/optional, and which relation endpoints permit logical (unpinned) navigation; expose as `reference_slots` / `allows_logical_reference`. |
| CR-03 | Alias or re-export `codes.py` code constants and `Finding` from the shared error namespace so there is one definition. |
| CR-04 | If WP01 provides a strict JSON parser (duplicate keys, floats, 2^53, surrogates, depth), WP02 `wire.py` will delegate to it; agreement tests on the N10 vectors are required either way. |
| CR-05 | Define the `Problem` interface returned by the shared validator, including finite `reason` tokens. |
| CR-06 | Map the real WP01 capture-clock profile onto the four trust classes (`trusted_device`, `suspect`, `unknown`, `user_stated`). |
| CR-07 | Decide I-09 (omission vs null of `captured_at`) and record it in DS-10 if retained. |
| CR-08 | Define actual-use overlap/conflict semantics (V1-P08, P10, N16-N19): typed half-open interval comparison and active-binding lookup. WP02 intentionally does not decide `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`. |
| CR-09 | Provide the authoritative `group_id -> group_key` mapping for `check_group_identity` (V1-N03a). |
| CR-10 | Cross-request / cross-source duplicate-review candidates (V1-N03b/N20) come from an authorized store query; WP02 only emits intra-response advisories. |

## 5. Obligations of future service integration (not implemented here)

- **T-REQ**: build `ContextInputs` from committed saved source and an authorized candidate snapshot; persist
  `ContextSnapshot.context`, digests and local authority metadata; supply `LocalAuthority`.
- **T-DISPATCH**: attempt lifecycle, route registry, secrets, transport. WP02 sees only raw bytes.
- **T-INGEST**: build `LocalState` from instance/lineage/suspension state; call `validate_response`; persist the
  raw hash, the outcome and per-group status in one transaction; held-response storage and no-resend.
- **Approval/admission (WP03)**: call `revision_set.derive_base` / `verify_base` at the real approval and
  admission call sites; refuse any non-canonical base with `APPR_DIGEST_MISMATCH` and never repair it.
- **Outward diagnostics**: use `Finding.outward()` only; it carries no model or context values.

## 6. Explicit non-goals of this checkpoint

Persistence, request/attempt service methods, held-response storage, route registry or secrets, HTTPS or any
provider transport, manual bridge file effects, DPAPI, authority decisions, WP03 review/admission, RV-04, I-2,
GUI, and any claim of full WP02 acceptance.
