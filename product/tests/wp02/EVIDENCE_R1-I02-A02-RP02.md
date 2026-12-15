# Evidence - R1-I02-A02-RP02 bounded pending participant and pure boundary repair

> **Superseded in part by RP03.** The attribute-derived participant declaration (`participant_identity_attributes`) and the 300-cell matrix described below were rejected by R1-I02-R03 and removed by R1-I02-A02-RP03; the DigestPort checks were hardened. See `EVIDENCE_R1-I02-A02-RP03.md`. Sections 2 (residuals B and C) remain accurate for parse lifecycle and candidate shape.

Implementer claims and implementer-run checks only. Nothing here is independent verification,
acceptance, a frozen-interface claim or full WP02 acceptance. Review verdict: **not yet reviewed**
(next review: R1-I02-R03, within the repaired early scope).

## 1. Identity

| Item | Value |
|---|---|
| Claim / repair | `R1-I02-A02` / `R1-I02-A02-RP02` (`repair_authorization` on authoritative main `5c34c97555d3e76d36a7bd77ea906ec4575b420f`) |
| Branch | `task/R1-I02-A02-early-intelligence` |
| Starting HEAD / tree | `80d98892a14842feae0d54b7f12b29fcc87625c0` / `88549c5c82c4337038b1a3de96d995108fdf700f` (verified equal to the local branch, the remote branch and the authorization's `reviewed_head` / `reviewed_tree`; worktree clean) |
| Final commit | reported with the publication result (a commit cannot contain its own hash) |

**Disclosure.** The task text says the complete R1-I02-R02 report is attached. No report was attached to the
message, and no copy exists on main or in the worktree. The three residual categories were taken from the task
packet and the claim's `repair_authorization` (`approved_interpretations`, `repair_rules`, `deferred_decisions`).
If the report lists a sub-case beyond those categories, R1-I02-R03 should check it. Nothing in the packet was
widened to compensate.

## 2. Reproduction against the reviewed candidate

`test_rp02_reproduction.py` uses only the public pure API and pre-existing constructor signatures, so the same
file ran unchanged against a verbatim export of `80d9889` and against the repaired code.

| Residual | Reviewed candidate `80d9889` | Repaired |
|---|---|---|
| A pending: temp ID + relation-level unknown evidence + permission, no participant declaration | group **valid** (wrong) | blocked `pending_without_declared_unresolved_participant` |
| A pending: unrelated unknown attribute on the placeholder | **valid** (wrong) | blocked, same reason |
| A pending: valid sibling group preserved while the bare-pending group is blocked | sibling valid, pending group wrongly valid | `[blocked, valid]`, proposal reviewable |
| B candidate `label` not text / `aliases` not a list of text, with a digest that matches the malformed context | `reviewable` (wrong; 2 + 1 + 1 cases) | `context_invalid` (`candidate_label_type` / `candidate_aliases_type`) |
| B `expected_context_digest` supplied, digest port absent | silently passes (wrong) | `context_invalid` / `digest_port_unavailable` |
| C 17 groups, valid JSON | `parse_state` = `parse_failed` (wrong) | `parsed`, code still `RESP_STRUCTURE` |
| C 65 unresolved mentions (another post-decode count limit) | `parse_failed` (wrong) | `parsed` |

Result on the reviewed candidate: 13 tests, 10 failure records in 9 test methods (A 3, B 5, C 2); the other 4 tests
are controls that pass on both (endpoint-mismatch block, well-formed context, byte-level parse failures, never-parsed
gates). After the repair all 13 pass.

## 3. Residual A - pending participant (P1-03 / I-11)

**Representation (no new wire field, no production catalog engine).** DS-04 models a participant as
`Ref | unresolved` and DS-10 2.3.1 limits `pending` to a declared unresolved participant, but DS-10 defines no
field that says "this created object is unresolved". The repair reuses two accepted representations: the typed
Unknown value `{"unknown": true, "reason": ...}` and `field_evidence`. A created object declares itself unresolved
by giving a **catalog-declared identity attribute** that Unknown value, with its own evidence entry at
`attributes.<name>`. The catalog declaration of identity attributes is a new narrow port method,
`SharedCatalogValidator.participant_identity_attributes`, implemented here only by the labeled test double
(`specimen.material`, provisional test profile). It is not an `unknowns` reference-slot entry, so Unknown value,
Unknowns slots and participant identity stay distinct. Open for DS-10 owner confirmation as **RD-01** (the choice
is isolated to that one method).

**Finite semantic combination matrix** (`test_rp02_pending_matrix.py`; the oracle `expected_blocking_reasons` is a
hand-written truth table over the accepted rule and does not call the implementation):

| Dimension | Values |
|---|---|
| Participant declaration | declared; declared without its evidence entry; none (known identity value); no attributes; unrelated unknown attribute; contradictory (identity attribute both unknown and known) |
| Reference validity / mode | group-local temp ID; exact disclosed pin; dangling temp ID; cross-group temp ID; malformed |
| Endpoint-specific catalog permission | permitted endpoint; other endpoint only; absent |
| Relation assertion evidence | unknown-basis conforming; stated basis; missing |
| Relation status | pending (270 cells); stated/established (30 cells, permission and evidence fixed) |

Every cell runs through `pipeline.validate_parsed` together with an independent valid sibling group (which must
stay valid, with the response still reviewable). Blocked cells must report every cause the oracle names; valid
cells must have no findings. The oracle marks exactly one pending cell valid: declared participant, group-local
reference, permitted endpoint, unknown-basis evidence. Paired controls: identified participant (stated legal,
pending illegal) versus unresolved participant (pending legal, stated illegal); malformed Unknown value shapes;
two identity attributes both unknown; a type with no identity attributes cannot be unresolved; a reference with
extra keys is not a valid participant reference.

Reasons added (all `GROUP_SEMANTIC`, group-local): `pending_without_declared_unresolved_participant`,
`pending_endpoint_not_permitted`, `pending_declaration_evidence_missing`,
`pending_requires_unknown_assertion_evidence`, `unresolved_participant_requires_pending`,
`participant_known_and_unknown`.

Preserved: edge-only, edge-or-unknown and optional slot semantics (a pending edge still satisfies no slot), the
optional calibration omission and explicit-unknown cases, and the RP01 pending tests (rewritten only to carry the
participant's own declaration, which the earlier weaker rule did not require).

## 4. Residual B - context shape and digest

- `check_context_shape` now validates each candidate's `label` (text) and `aliases` (list of text); tokens
  `candidate_label_type`, `candidate_aliases_type`. A matching digest does not repair a malformed context.
- `check_context_binding`: supplying `expected_context_digest` requests verification; without a usable port it
  returns `digest_port_unavailable` (also for a port object with no `digest` method). A malformed expected digest
  gives `expected_context_digest_malformed`; any port fault gives `context_not_canonicalizable`; the function never
  raises. With neither argument nothing is requested and historical behavior is unchanged.
- Outcome stays `kind == "context_invalid"` with finite tokens (existing diagnostics; no new registry).

## 5. Residual C - parse lifecycle

`Finding` gained an optional `stage` marker. The count-limit findings made by `envelope.check_limits` on a
successfully decoded response carry `stage == "decoded"`, so `parse_state` is `parsed`; the response code
(`RESP_STRUCTURE`), detail (`CANON_SIZE`), outcome and actionability are unchanged. Byte-level failures stay
`parse_failed`; gate findings stay `never_parsed`. The same stage applies to every post-decode count limit
(groups, unresolved mentions, operations per group, operations per proposal, temp IDs), not only the group count,
because the lifecycle fact is identical. An unrecognized stage value is not treated as decoded.

## 6. Results (implementer-run)

| Check | Result |
|---|---|
| WP02 suite, `python product/tests/wp02/run_tests.py` | **356 tests, OK**, 0 skipped (was 315) |
| Per module | classification 24; context_builder 24; envelope 39; groups 75; purity 8; response_parse 28; revision_set 21; spec_fixtures 15; vector_matrix 7; rp01_p1_reproduction 25; rp01_repairs 49; rp02_boundaries 17; rp02_pending_matrix 11; rp02_reproduction 13 |
| Governance suite, `python -m unittest discover -s tests` | 55 tests, OK |
| `scripts/context.py validate` | OK (30 requirements, 12 decisions, 19 tasks) |
| `scripts/context.py check R1-I02` | no holds |
| `scripts/context.py build R1-I02` | exit 0, 20 of 20 `blob_oid_verified: true` |
| Historical fixtures | 11 DS-10 fixture files plus manifest under `fixtures/ai/ds10/` are byte-unchanged (`git diff` empty); PIN-01 / V1-P13 / V1-N29 tests pass; the two I-09 context shapes and digests (historical trusted; labeled untrusted-clock variant) are re-checked by `test_rp02_boundaries.PreservedContextEvidence` and the existing RP01 tests |
| 44-vector matrix | regenerated; counts unchanged: executed_pure 9, partial 19, deferred 16; RP02 tests attached to V1-N24, V1-N25, V1-P11, V1-P03, V1-N10 |
| Targeted mutation check of the new logic only | 12 mutants (temp ID alone declares; permission ignored; assertion evidence ignored; declaration evidence ignored; contradiction ignored; non-Unknown value accepted as declaration; stated-with-unresolved ignored; loose reference shape; label check removed; aliases check removed; digest-port check removed; decoded stage removed): 12 killed, 0 survived. One mutant first survived; a test was added for it (reference with extra keys) and the probe re-run. This is not a campaign over earlier code |
| Purity | `test_purity` (standard library only, allowlist unchanged) passes |

CRLF clone result and the remote verification are reported with the publication result, after the push.

## 7. Limits and deferrals

- Labeled test doubles are retained: agreement of the double with these tests is not acceptance of a production
  catalog engine, and the identity-attribute declaration is a provisional test profile.
- **RD-01** now concerns only the representation of the participant's own declaration (section 3). **RD-02 to
  RD-07** are Owner-approved deferrals and are unchanged. In particular RD-05 (persistence mapping of the parsed
  echo mismatch, `context_invalid` and now the decoded-stage count limit) remains an integration decision.
- No shared engine, DDL, service signature, persistence, provider call, real data, dependency, spend or permission
  change. No freeze, integration or self-acceptance.

## 8. Claims versus verification

| Statement | Basis |
|---|---|
| Three residual categories reproduced against `80d9889` and closed | implementer-run; the same test file run on both trees |
| Matrix expectations are independent of the implementation | implementer-authored oracle written from DS-10 2.3.1 / I-11; **not** independently reviewed |
| The Unknown-value-of-identity-attribute representation is contract-conforming | implementer judgement; flagged as RD-01 for confirmation |
| All suites pass | implementer-run; independent verification is the R1-I02-R03 task |
