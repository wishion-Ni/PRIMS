# Evidence - R1-I02-A02-RP03 participant identity contract and DigestPort repair

Implementer claims and implementer-run checks only. Nothing here is independent verification,
acceptance, a frozen-interface claim or full WP02 acceptance. Review verdict: **not yet reviewed**.

**Outcome of the RP03 candidate `708803a`: `HOLD - RD-01 REPRESENTABILITY DECISION REQUIRED`.** The DigestPort
residual and the erroneous attribute-derived identity rule are repaired. The *positive* pending obligation could
not be expressed safely with the existing reference forms (section 3).

**Owner decision (received in the session chat after that candidate): "Defer positive pending".** The positive
pending case is therefore deferred to a later checkpoint, not accepted and not satisfied; the stop condition is
resolved by that decision and no code behavior changes (every pending edge stays refused, the unresolved mention
is the supported representation). This follow-up commit changes only this file and `INTEGRATION_CONTRACT.md`
(RD-01 row and section 6). The claim record on main has not been updated by me: Project Control should record the
deferral. The next review (R1-I02-R04) is limited to RD-01 mechanics (declaration, evidence, permission,
independence of identity from attributes, the representability refusals) and the DigestPort repair, and must not
expect a positive pending PASS.

## 1. Identity

| Item | Value |
|---|---|
| Claim / repair | `R1-I02-A02` / `R1-I02-A02-RP03` (`repair_authorization` on authoritative main `602596defde1acf5beb1e568833bdc1f4cce6569`; claim blob `39bd11dc93ab7114fec657ec573ef936c2d2a24f` verified) |
| Branch | `task/R1-I02-A02-early-intelligence` |
| Starting HEAD / tree | `a7a54b0988713af99636dfec2f14315fb1283f2d` / `7aa05541e2047f1375f1b897b7d136600f74aef6` (equal to local, remote and the authorization's `reviewed_head`/`reviewed_tree`; worktree clean) |
| Final commit | reported with the publication result (a commit cannot contain its own hash) |

**Disclosure.** The task says to read the complete R1-I02-R03 report. It was not attached to the message and
is not on main or in the worktree. The two residuals were taken from the task text and the claim's
`approved_interpretations` / `repair_rules` (RD-01, RD01-I01..I08, DG-I01..I03). If the report lists a
sub-case beyond those, R1-I02-R04 should check it. DS-04 section 3.4 and DS-10 sections 2.3.1 / 3.2 were
consulted for the representability check.

## 2. Reproduction against the reviewed candidate `a7a54b0`

`test_rp03_reproduction.py` uses only the public pure API and signatures already present in `a7a54b0`; it
ran unchanged on a verbatim export of that candidate and on the repaired code. The R03 source is reproduced
verbatim: "Specimen S1 was measured. Material was not determined."

| Residual | `a7a54b0` | Repaired |
|---|---|---|
| Identified specimen S1, unknown material, **stated** association | blocked (`unresolved_participant_requires_pending`, wrong) | valid |
| Same, **inferred** association with derived evidence | blocked (wrong) | valid |
| `digest` accessor raises | exception escapes | `context_invalid` / `digest_port_unavailable` |
| Equal malformed digest strings (9 forms: wrong case/prefix/length/characters/whitespace) accepted as verified | accepted (wrong) | `context_invalid` |

Result on `a7a54b0`: 9 tests, 12 failure records in 4 test methods (1 error, 11 failures); the other 5 tests
are controls that pass on both (known-material stated, pending on an identified participant blocked, raising
invocation contained, valid match/mismatch, no verification requested). After the repair all 9 pass.

## 3. RD-01 representability conclusion

**A genuinely unresolved participant cannot be carried by an edge with the existing legal reference forms.**

DS-04 3.4 models `RoleBinding.participant` as `Ref | unresolved`, but a DS-10 `add_relation` endpoint is always
a reference, and the three legal forms each name a concrete record (`RepresentabilityGap`, every other
condition satisfied in each case so the form is the only refusal reason):

| Endpoint form | Names | Result |
|---|---|---|
| exact pin `{existing_id, expected_revision}` | an established record | `declaration_contradicts_established_identity` (RD01-I07: contradicts an established exact identity; also would be an arbitrary candidate choice) |
| logical `{existing_id}` | an established record | same |
| group-local `{temp_id}` | a **new** object created in the group | `pending_participant_not_representable`: pure validation cannot tell a source-grounded record from a placeholder created only to give the edge an endpoint, and creating the record asserts a new scientific participant (RD01-I07) |

Minimal counterexample: source "A specimen was measured. Which specimen is not stated." The relation
`measured_specimen(event -> ?)` has no legal endpoint. Conservative fallback exercised
(`test_r7_the_unresolved_mention_preserves_the_information_without_an_edge`): the response keeps the existing
top-level `unresolved` mention (with both candidate IDs, none selected), the measurement group is valid, and no
relation is fabricated.

Consequently the matrix row "genuinely unresolved and legally representable -> PASS" is **not executed**; no
pending edge is accepted. **Owner decision requested** on how a genuine unresolved participant is represented
(for example an explicit rule for a source-grounded anonymous-mention object, an unresolved endpoint form, or
deferral of the positive pending case to a later checkpoint). I did not choose among these and invented no
identity model. All other parts of the declaration mechanism are implemented and tested, so a decision changes
one place (`_finish_pending`, the representability branch).

## 4. RD-01 implementation (what is repaired)

- Withdrawn: the RP02 port method `participant_identity_attributes`, the attribute-derived participant
  classification, and the reverse rules `unresolved_participant_requires_pending` and
  `participant_known_and_unknown`. WP02 no longer looks at attributes to decide identity (RD01-I01, RD01-I06).
- Added: the catalog-declared relation qualifier `unresolved_participant: "subject" | "object"` inside the
  existing `qualifiers` container (no new wire field, operation or reference form), with its own
  `field_evidence` entry at `qualifiers.unresolved_participant`, required whenever the qualifier is present and
  independent of what the catalog calls scientific. Endpoint-specific permission reuses the existing port
  `allows_pending_participant` (RD01-I03). The labeled test double declares the qualifier optional.
- Rules: `pending` requires the declaration; a declaration requires `pending` (`declaration_requires_pending`,
  covering stated and inferred); the declaration value must be `subject` or `object`
  (`unresolved_participant_value`); permission, declaration evidence and unknown-basis `$assertion` are each
  reported (`pending_endpoint_not_permitted`, `pending_declaration_evidence_missing`,
  `pending_requires_unknown_assertion_evidence`); then the representability branch of section 3.
  A temp ID, an ordinary Unknown value, an `unknowns` slot or relation-level unknown evidence is never a
  declaration. A pending edge never satisfies a mandatory or edge-or-unknown slot.

### Owner-approved semantic classes -> tests (`test_rp03_identity.py`; expectations written from the packet table)

| Participant / attributes / declaration / status | Expected | Test |
|---|---|---|
| identified / known / none / stated | PASS | `test_r1_known_attributes_stated`, `test_r1_pinned_existing_specimen_stated` |
| identified / unknown / none / stated (exact R03 source) | PASS | `test_r2_the_exact_r03_source_unknown_material_stated` |
| identified / unknown / none / inferred | PASS | `test_r3_unknown_attributes_inferred` |
| identified / unknown / none / pending | BLOCK | `test_r4_unknown_attributes_do_not_make_pending_legal` |
| unresolved / either / missing / pending | BLOCK | `test_r6a_missing_declaration` |
| wrong endpoint | BLOCK | `test_r6b_wrong_endpoint` |
| correct, permission absent | BLOCK | `test_r6c_permission_absent` |
| correct, evidence absent | BLOCK | `test_r6d_*` (declaration evidence, assertion evidence, independent of catalog) |
| contradictory (declaration vs established identity / established status) | BLOCK | `test_r6e_*`, `RepresentabilityGap` pin and logical cases |
| genuinely unresolved and legally representable / correct and evidenced | PASS | **not executable: no legal representation** (section 3) |
| no legal endpoint representation | no fabricated edge; keep mention | `RepresentabilityGap`, `test_r7_*` |

Controls: false pending rejected while the unrelated association keeps its own findings only at the pending
qualifier path; an ordinary Unknown value is not a declaration; a blocked pending group does not suppress a valid
sibling group (`[blocked, valid]`, still reviewable); pending cannot satisfy the mandatory actual-use slot
`binding_of_attempt` (`mandatory_edge_missing`); attributes never decide identity (known and unknown material
behave identically). Edge-only, edge-or-unknown and optional/calibration semantics are covered by the unchanged
RP01 tests. The earlier RP02 combinatorial matrix (`test_rp02_pending_matrix.py`) tested the rejected
attribute-derived model and is removed; its replacement is the small fixed table above. The RP01 pending
tests were rewritten to the declaration model.

## 5. DigestPort repair (DG-I01..DG-I03)

`context.check_context_binding` (and the `validate_parsed` / `validate_response` boundary that calls it):

- Port lookup, member access and invocation are all inside finite exception handling: a missing, non-callable or
  raising-accessor port gives `digest_port_unavailable`; a raising call gives `context_not_canonicalizable`;
  nothing a port raises or returns is forwarded.
- `digest_representation_ok` enforces the DS-10 form (`sha256:` + exactly 64 lowercase hex characters, ASCII)
  for the supplied `catalog_digest`, the expected context digest and every recomputed value **before** equality:
  tokens `catalog_digest_malformed`, `expected_context_digest_malformed`, `recomputed_digest_malformed`.
  Equal malformed strings therefore never verify. 17 malformed forms are swept (wrong case, prefix, length,
  characters, whitespace, non-ASCII digits, non-strings).
- No verification requested (no port and no expected digest) is unchanged. Algorithm, domains and historical
  digest values are untouched and no second canonicalizer was added. Outcome stays `context_invalid` with finite
  tokens (existing diagnostics; no new registry).

## 6. Results (implementer-run, full suites run once on the final tree)

| Check | Result |
|---|---|
| WP02 suite, `python product/tests/wp02/run_tests.py` | **392 tests, OK**, 0 skipped (was 356) |
| Per module | classification 24; context_builder 24; envelope 39; groups 75; purity 8; response_parse 28; revision_set 21; spec_fixtures 15; vector_matrix 7; rp01_p1_reproduction 25; rp01_repairs 49; rp02_boundaries 17; rp02_reproduction 13; rp03_digest 15; rp03_identity 23; rp03_reproduction 9 |
| Governance suite, `python -m unittest discover -s tests` | 55 tests, OK |
| `scripts/context.py validate` / `check R1-I02` / `build R1-I02` | OK (30/12/19) / no holds / exit 0, 20 of 20 `blob_oid_verified: true` |
| Historical fixtures | the DS-10 fixture directory and the test-profile fixtures are byte-unchanged (`git diff` empty); PIN-01 / V1-P13 / V1-N29 tests pass; both I-09 context shapes and digests are re-verified by `test_rp02_boundaries.PreservedContextEvidence` |
| 44-vector matrix | regenerated; counts unchanged (executed_pure 9, partial 19, deferred 16); RP03 tests attached to V1-N24, V1-N25, V1-P03 |
| Targeted mutation check of the new logic only | 12 mutants (declaration-on-established ignored, permission ignored, declaration evidence ignored, representability refusals removed, missing-declaration refusal removed, own-evidence requirement removed, digest regex weakened, malformed supplied/recomputed digest ignored, accessor guard removed, exception breadth narrowed): 11 killed first; the survivor (own-evidence requirement masked by the test double's scientific-qualifier list) was killed after adding a test with a port that lists no scientific qualifier. Not a campaign over earlier code |
| Closed behaviors | parse lifecycle (all five post-decode limits), candidate label/aliases shape, group-local classification, provenance, clock trust: their tests pass unchanged |

CRLF clone result and remote verification are reported with the publication result, after the push.

## 7. Unexecuted obligations and limitations

- **Not executed:** the positive pending case (section 3). Owner decision required; no acceptance claimed for it.
- Labeled test doubles retained; the `unresolved_participant` qualifier and its permission in the double are a
  synthetic test profile, not accepted catalog content, and no production catalog engine was added.
- RD-02 to RD-07 are unchanged Owner-approved deferrals. RD-05 (persistence mapping) now also covers
  `context_invalid` digest outcomes.
- No shared DDL, service signature, persistence, provider call, real data, dependency, spend or permission
  change; no freeze, integration or self-acceptance; main not merged.

## 8. Claims versus verification

| Statement | Basis |
|---|---|
| R03 residuals reproduced on `a7a54b0` and closed (digest, identified-participant semantics) | implementer-run; same test file on both trees |
| No legal endpoint form can carry a genuinely unresolved participant | implementer analysis of DS-04 3.4 / DS-10 reference forms, demonstrated by tests; **needs Owner confirmation** |
| Matrix rows follow the Owner-approved classes | rows transcribed from the packet table; not independently reviewed |
| All suites pass | implementer-run; independent verification is the R1-I02-R04 task |
