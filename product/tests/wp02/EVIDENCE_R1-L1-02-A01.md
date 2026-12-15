# Evidence - R1-L1-02-A01 resume WP02 on frozen I-1 /7

Implementer claims and implementer-run checks only. Nothing here is independent verification, acceptance, a
frozen-interface claim, or full WP02 / context acceptance. Review verdict: **not yet reviewed**.

## 1. Identity

| Item | Value |
|---|---|
| Claim | `R1-L1-02-A01` (`claims[3]` of `development/R1_IMPLEMENTATION_CLAIMS.json`), claim blob `0d233c1634bd5915b234513a5746ba5f65134f07` |
| Authoritative main merged | `18eab7700188fd5221634659d122d5e537247f95` (governance only) |
| Frozen /7 integration head merged | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (interface `wp01-i1/7`, baseline tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`, schema digest `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d`) |
| Branch | `task/R1-L1-02-A01-persistence` |
| Starting HEAD / tree | `7ad73fe4d69470823d30e452bfd9fef15d1a84aa` / `66da78c466ca1adedcdb2f3a2999d77927f79367` (two normal merges, no implementation; `product/` byte-identical to /7 `851badef9347f7320bb02f9b11030ee2f6357df0` product tree, i.e. no shared product change) |
| Final commit | reported with the publication result (a commit cannot contain its own hash) |

Changed paths are exactly inside the claim's allowed paths: `product/prims/ai/persisted.py` (new),
`product/prims/service/request.py` (new), `product/tests/wp02/` (new tests, `wp02_support/l1kit.py`, this file).
No shared product file, no WP01 file, no WP03 file, no schema, no interface type was changed.

## 2. What is implemented

All ten WP02 delegates of the facade exist in `prims/service/request.py` with the exact frozen signatures
(`request_enrichment`, `build_context`, `request_proposal`, `cancel_enrichment`, `get_attempt`,
`store_raw_response`, `decode_response`, `validate_proposal`, `get_held`, `dispose_held`). The last two are thin
delegates to the kernel (`held.view_for_request`, `held.dispose`). No frozen TypedDict gained a key.

| Stage | Kernel kind | Behaviour |
|---|---|---|
| `request_enrichment` | `request` | One transaction persists request, candidate pairs, context (canonical bytes + digest) and the `prepared` attempt. Authority digest recomputed through both `core.bindings.authority_digest` and `ai.context.authority_binding_digest` and cross-checked. `context_invalid`, binding, scope or route failures write nothing. |
| `request_proposal` | `dispatch` | Revalidates route, `ai_egress`, policy revision, disclosed-field inventory, context and authority digests, source and catalog **inside** the transaction; commits `prepared -> dispatched` (with `dispatch_authority_digest`) **before** the in-process delivery runs. A pre-dispatch mismatch commits `not_sent` + outcome atomically and then raises the typed code. Timeout / unknown delivery are recorded in a second dispatch commit; nothing is ever resent. |
| `store_raw_response` | `ingest` | Matches by request/attempt identity only (never content). Matched + `dispatched`: bytes and digest persisted once (`response_received`), no verdict. Foreign / unmatched / never-sent / old-lineage: durable unbound hold (`REC_ATTEMPT_NOT_FOUND` / `REC_OLD_LINEAGE`) before any parse, no fabricated binding (`claimed_request_id` only if that request exists in the caller's domain). Duplicate or late (`response_received`, `timeout`, `unknown`): typed refusal, no write. |
| `validate_proposal` | `ingest` | Accepted pure pipeline (`pipeline.validate_response`) + the L1 gate; settles exactly once: `rejected` (outcome only), `held` (hold row + outcome in one commit, same `held_id`, raw bytes from the attempt) or `committed` (proposal, revision 1, groups, pins, group state, initial review generation, outcome last). Valid siblings are kept; all-blocked is `held/NO_REVIEWABLE_GROUP`. Replay returns `request_consumed` with no write. |

### Post-dispatch staleness (new in /7)

Pre-dispatch stale source revision or catalog -> `not_sent/REQ_CONTEXT_STALE` (nothing delivered). If the source is
revised, or the catalog is no longer the current active version, **after** dispatch, the matched response is still
received, then settled as `held/REQ_CONTEXT_STALE`: attempt consumed, one `held_response` with the exact raw
bytes/digest, `request_outcome.held_id` = that hold, no proposal, no resend. `get_held` returns the verified
association. Precedence is the envelope order of the accepted pipeline: request echo (`REQ_BINDING`) -> source
(`REQ_SOURCE`) -> text hash (`RESP_SOURCE_INTEGRITY`) -> staleness (`REQ_CONTEXT_STALE`) -> domain (`RESP_DOMAIN`), so
a wrong source echo stays `held/REQ_SOURCE` even when the context is also stale (tested). The staleness facts are
re-read inside the settlement transaction; if they moved, the transaction rolls back and the decision is retaken.

### DEV-only route interpretation (Owner approved), as implemented

* Usable only when: the store is an independently verified DEV store (`store.identity.dev_profile` **and**
  `store_meta.dev_profile = 1`), the exact route revision has `transport_kind = dev_fixture`, its status is
  `proposed` or `approved`, an in-process synthetic function is registered for that store instance and route, and an
  active `ai_egress` grant names exactly that route revision for the requesting actor at the domain's current policy
  revision (domain `active`, `durable_local`, inside its validity window, clock-trust hold for time-bounded authority).
* Request recipient, prompt template and disclosure scope must equal the route revision; the scope derived from the
  built context must equal the declared scope (the schema trigger also enforces it). CK-2: an untrusted capture clock
  omits `source.captured_at` and `trusted_context`, so a route declaring `source.captured_at` refuses (`REQ_BINDING`).
* Refused: non-DEV store; `https_adapter`, `manual_bridge` or any non-`dev_fixture` kind (`REQ_NOT_SENDABLE`);
  `suspended` / `retired` routes; missing, revoked, other-actor, other-route, wrong-revision or stale-policy
  `ai_egress` (uniform `AUTH_NOT_FOUND_OR_DENIED`, no write); wrong domain; stale binding.
* Route status is never written or promoted; there is no network, socket, process, credential or provider access
  (`test_module_has_no_network_process_or_credential_imports`, and a lifecycle run with `socket` patched to fail).
* `ai_egress` is checked by this module's own SQL. `authority.authorize` only reads route-free grants, so it cannot
  authorize `ai_egress`; the module therefore adds an exact route-bound check **in addition to** the kernel's
  `propose` check and does not bypass or alter `ai_egress` authority. No shared authority or guard change was needed.
* Only the requesting actor can send an attempt (egress is the requester's); other proposers are refused uniformly.

## 3. Persisted diagnostics and the validator-equivalence contract (for the later WP02/WP03 check)

Defined once in `prims/ai/persisted.py` (pure; `test_purity` enforces no store/service imports).

`group_state.codes` is a JSON array; each element is exactly `{"class", "code", "path", "detail"}`:

* `class`: `block` (a blocking finding; the DDL requires `validation_status = blocked` iff some `block` element
  exists), `review` (an advisory the reviewer must acknowledge: `GROUP_DUPLICATE_CANDIDATE`,
  `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`), `info` (reserved, never written; an unknown advisory raises).
* `code`: an existing DS-10 `GROUP_*` code. `path`: the finite structural locator (schema field names and list
  indexes only, never a value, identifier or attribute name); an empty finding path is stored as `group`.
* `detail`: finite internal reason token, informational and **not** part of equivalence.
* Order: blocking findings in the fixed check sequence of `groups.validate_group`, then advisories; exact
  duplicates on `(class, code, path)` removed.
* **Equivalence key** of one element: `(class, code, path)` (`persisted.equivalence_key`). WP03 reads
  `class`/`code`/`path` and acknowledges review elements by `(code, path)`. The outward `GroupValidation.codes`
  is `[{"code", "path"}]` (`persisted.outward_codes`).
* A valid group persists `codes = []` plus review advisories; its `base_canonical` is the PIN-01 derivation of its
  exact `group_pin` rows; a blocked group persists **no** pins and base `{}`. Blocked groups are retained in the
  payload and as `proposal_group` / `group_state` rows. `group_digest` is `core.bindings.group_digest` over
  `(group_id, group_key, proposal_id, proposal_revision, context_digest, source, catalog_version, domain_id, base, group)`,
  recomputed independently in the tests. `proposal_revision.payload_canonical` is the whole validated envelope
  (including `groups` and `unresolved`); `payload_digest = digest("prims.proposal.payload/1", payload)`.
* OD-2 gate (`persisted.apply_l1_gates`): any otherwise-valid group using the deferred interval / actual-use shapes
  (type `configuration_use_binding`; attribute `effective_scope`; any `interval` TimeExpr in attributes or
  qualifiers; relations `binding_of_attempt`, `binding_uses_instrument`, `binding_uses_configuration`,
  `binding_uses_calibration`, `observation_uses_condition`) becomes `blocked` with
  `GROUP_SEMANTIC` at path `interval_checks_unavailable` (detail = the operation path). These are the same recognized
  shapes and locator as the independent WP03 fail-closed boundary (read only; WP03 is not modified). If nothing valid
  remains the response is `held/NO_REVIEWABLE_GROUP`. The WP03 post-edit diagnostic inheritance repair is separate
  and untouched. **Not independently compared** against the WP03 code in this task; the later equivalence check must.
* Production catalog adapter (`CatalogEnginePort`, over the WP01 catalog engine): no logical references, no slot
  declarations and no pending participants are available in the WP01 catalog, so each fails closed
  (`allows_logical_reference = False`, `reference_slots = ()`, `allows_pending_participant = False`); positive pending
  stays deferred (RD-01C); every pending edge is blocked (tested).

## 4. Tests (implementer-run, local, synthetic only)

| Suite | Result |
|---|---|
| WP02 `python product/tests/wp02/run_tests.py` | **475 tests, OK** (392 existing + 83 new) |
| WP01 `unittest discover -s tests/wp01 -t .` (`PRIMS_LAB_ROOT` outside any checkout) | 556 run, **556 pass** after the one authorized assertion update in section 5 item 1 (before that update: 555 pass, 1 fail, run twice with the same result) |
| Governance `tests/test_context.py` | 55 OK |
| `scripts/context.py validate` | OK (30 requirements, 12 decisions, 19 tasks; structural only) |

New WP02 test files: `test_l1_lifecycle.py` (request-to-proposal, exact context/digests/pins/CK-2, replay),
`test_l1_dispatch.py` (pre- and post-dispatch staleness, revocation, route/policy changes, timeout, unknown,
duplicate, late, no resend, cancel, authority and domain denial with no write), `test_l1_ingest.py` (raw stage,
unbound / old-lineage holds, every RD-05 outcome, valid siblings, all-blocked, interval gate, pending, rollback and
replay), `test_l1_dev_route.py` (DEV route positive and negatives, no external effect, no promotion),
`test_l1_persisted.py` (diagnostic representation, gate, catalog adapter). All use a real DEV store, the real kernel
and triggers; the only fake is the deterministic in-process synthetic response function.

Seams used by tests (disclosed): (a) `route_status` has no kernel writer at I-1, so `approved` / `suspended` /
`retired` are injected through the single `_read_route` seam while everything else is read from the real store;
(b) no restore/promote path produces a second lineage inside one store and the kernel refuses a foreign writer
identity, so old-lineage rows are re-presented through the `_load_bundle` seam (the WP01 trigger tests cover the
schema side); (c) the pre-dispatch `REQ_SOURCE` branch is unreachable through writers (schema triggers bind source
and digest), so it is exercised on `_predispatch_decision` directly; (d) `ai_egress` grants and routes are seeded
through kernel `grant_issue` / `route_register` operations because the facade cannot issue them at I-1.

## 5. Known limits, deviations and open items

1. **WP01 test assertion updated on explicit user authorization (outside the claim's allowed paths).**
   `tests/wp01/test_capture_unicode.py` `DS09CaptureCases.test_ns01_capture_needs_no_model_and_is_searchable`
   (lines 324-328) asserted that `request_enrichment` is `WP_NOT_IMPLEMENTED`, a deliberate I-1 stub-era assertion.
   Implementing the delegate, which this claim requires, makes that call return `AUTH_NOT_FOUND_OR_DENIED` for the
   test's never-registered route. Only that expected code and its comment changed; the capture / search part of the
   test is untouched. Because this is a WP01-owned file edited outside the packet's allowed paths, the independent
   reviewer should confirm the authorization and the one-line scope.
2. Late and duplicate responses are inert (typed refusal, no hold row), following the frozen RD-05 matrix; DS-09 §8.4
   prose says "held". Only never-sent, unmatched and old-lineage responses create unbound holds.
3. The candidate snapshot is service-derived because `EnrichmentRequest` carries no candidate input: current admitted
   record revisions of the domain whose label or active alias occurs exactly in the source text, catalog-declared
   types only, with a 5000-row scan bound and the 100-candidate context limit.
4. `get_attempt.pending_reason` is always `None` (the frozen type is not extended). CR-L1-06 interval tables and
   positive pending (RD-01C) remain deferred and fail closed; `request_matched` refinement (P4) is deferred.
5. The in-process fixture registry and outbox are process-local, keyed by store instance and route / attempt; a
   response is handed over once through `take_dev_fixture_response` and must then be stored by the caller.
6. The inherited system-transaction limitation (a callback can write rows of any domain) applies; this module scopes
   every statement explicitly by domain and request.
7. Not verified here: independent review, the real WP03 recomputation of group digests / pins (only the shared
   `core.bindings` / `core.pins` APIs were used), any non-DEV store behaviour beyond the predicate unit tests.

## 6. Claim vs evidence

Implementer claim: the ten WP02 targets exist and the synthetic L1 request-to-durable-proposal lifecycle, including
actual post-dispatch staleness and the DEV-only route interpretation, works on an actual DEV store through the public
facade. Independent verification: none. Not claimed: independent acceptance, full WP02 or context freeze, WP03, I-2,
L2, RV-04, release.
