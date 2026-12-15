# Evidence - R1-I02-A02-RP01 bounded early intelligence logic repair

> **Superseded in part by RP02.** This file records candidate `80d9889` (315 tests). R1-I02-A02-RP02 changed the pending-participant rule, candidate shape and digest verification, and the parse stage of decoded count-limit rejections; see `EVIDENCE_R1-I02-A02-RP02.md`. Statements below about `pending`, `check_context_shape`/`check_context_binding` and `parse_state` describe the reviewed candidate.

Implementer claims and implementer-run checks only. Nothing here is independent verification, acceptance, a frozen
interface, full WP02 acceptance, or production catalog-engine acceptance. Review verdict: **not yet reviewed** (next: R1-I02-R02,
limited to the repaired pure-logic findings and their interactions).

## 1. Identity

| Item | Value |
|---|---|
| Claim / repair | R1-I02-A02 / R1-I02-A02-RP01 (`repair_authorization` in the claim on authoritative main) |
| Branch | `task/R1-I02-A02-early-intelligence` |
| Reviewed candidate (ancestor, tree `a4c637cd...`) | `a9693b620443c4ecfe05d4d252fb4cd37a666aaa` |
| Original registration baseline (ancestor) | `9430790fd8232ded9b7a2646d14ba6e99d6b9c51` |
| Authoritative main read for the claim | `9c3a4a3d2340862059eecf5ee538c7171fbf7046` (not merged) |
| Revised candidate | The commit that adds this file; its hash cannot be embedded in itself and is reported with the push (`git rev-parse` of the branch tip). |
| Not merged / not used | current main, the Foundation candidate (`a0ef01e9...`, unfrozen), the WP04 early-definitions candidate |
| Accepted plan commit | `402cc5b933bae3e9b18356e88a51f3c4ee0f94e8` |

**Source of the findings.** The independent R1-I02-R01 report text was not attached to the task message (only its summary:
four P1, three related P2, no P0; and the repair scope/interpretations). The findings below were taken from the task's
descriptions of P1-01..P1-04 and the P2 items and from the claim record's `repair_authorization`. If the report contains
wording or sub-cases beyond those descriptions, R1-I02-R02 should check them; this evidence does not claim to have seen them.

Starting state verified before work: HEAD and tree matched the task packet, clean worktree, origin branch at `a9693b6`,
origin/main at `9c3a4a3`.

## 2. Reproduction of the original findings against the reviewed candidate

`test_rp01_p1_reproduction.py` (25 tests) was written first, from the DS-10 text, using only the public pure API so the same
file runs unchanged on both versions. It was run against a verbatim export of `a9693b6` plus that one file (the spec-sync
tests skip in that scratch copy because `architecture/` is absent):

| Result on `a9693b6` | Count |
|---|---|
| Test methods failing | 15 of 25 (27 failure/error records counting sub-cases: 23 failures, 4 errors) |
| Test methods passing (positive controls, genuine-envelope-rejection controls) | 10 of 25 |

On the repaired code all 25 pass.

| Finding | Reproduced as (on `a9693b6`) |
|---|---|
| P1-01 | 13 records: absent `anchor` on a create/relation op rejected the whole envelope (`RESP_SCHEMA`); every-group-missing-anchor was rejected rather than held; wrongly typed `attributes` / `field_evidence` / `qualifiers` / `subject` / `object` / `label` / `temp_id` / `rel_type` / `unknowns` rejected the envelope instead of blocking the group |
| P1-02 | 6 records: an invented descendant path (`attributes.<scalar>.invented`) satisfied evidence coverage; `derived`/`unknown` basis skipped validation of a present anchor and of a present trusted-context reference |
| P1-03 | 3 records: a resolved relation relabeled `pending` with evidence removed (or retained) was valid; a known edge plus an explicit unknown for the optional `calibration_refs` slot was valid |
| P1-04 | 5 records: `-00:00`, `+23:59`, `+09:60`, `+15:00`, `-12:30` were accepted as trusted device clocks |

## 3. Dispositions

### Four P1

| ID | Disposition | Where |
|---|---|---|
| P1-01 group-local validation | **Repaired.** Operation *wire keys* remain the envelope contract (unknown/missing key except `anchor`, operation names, `depends_on`, duplicate group key). `anchor` is an optional wire key; absent or invalid -> owning group `GROUP_ANCHOR`. Wrongly typed operation containers -> owning group `GROUP_SEMANTIC`. Valid siblings are preserved; all-blocked -> `held/NO_REVIEWABLE_GROUP`; genuine envelope defects still reject (controls tested). I-05 text corrected. | `envelope.py`, `groups.py`, contract section 3 |
| P1-02 exact provenance | **Repaired.** Evidence paths must be an asserted value path; descendants only for a `time` interval (`.start`/`.end` where present, `.boundary`). Every present anchor and trusted-context reference is validated for every basis. Catalog-declared scientific qualifiers need `qualifiers.<name>` evidence through a new narrow port method; WP02 has no catalog rules. Assertion-only accepted fixtures unchanged. | `groups.py`, `ports.py` |
| P1-03 pending and mandatory relations | **Repaired.** `pending` only for a declared unresolved participant (explicit unknown provenance + group-local participant + catalog permission via port). Slot kinds `edge_only` / `edge_or_unknown` / `optional` are distinct; mandatory actual-use edges (`binding_of_attempt`, `binding_uses_instrument`) are verified in the C-F01/C-F02 fixtures and cannot be replaced by an unknown; known+unknown for one slot is contradictory. Optional calibration absent or explicit-unknown stays valid. A pending edge satisfies no slot. | `groups.py`, `ports.py`, doubles/profile |
| P1-04 trusted clock validity | **Repaired.** A trusted device instant must be a usable RFC 3339 instant: real calendar/time components, offset minutes < 60, UTC-12:00..UTC+14:00, and not `-00:00`. Exact literal preserved for valid instants (`+09:00`, `Z`, `-05:00`, `+05:30`, fractions, `+14:00`, `-12:00`, leap day). Supplied-fact validation is separated from future Store clock-profile verification (CR-06). | `context.py` |

### Three related P2

| ID | Disposition |
|---|---|
| P2-a context shape and binding | **Repaired.** `check_context_shape` is total (never raises); malformed context -> `ValidationOutcome(kind="context_invalid", context_problems=finite tokens)`. V1 trusted-reference surface limited to `ctx:source.captured_at`. Source text vs digest, catalog version vs catalog, and `captured_at`/trusted-context pairing and usability re-verified. Optional re-verification of the catalog digest and a caller-supplied expected context digest through the digest port. Not a replacement for dispatch authority recomputation. |
| P2-b diagnostic safety | **Repaired.** Shared-validator problems map to `SAFE_LOCATIONS` and `SAFE_REASONS` or the fallback `operation` / `shared_validator_problem`; unknown codes become `GROUP_SEMANTIC`; malformed port returns are contained. Existing namespaces and legitimate actionable codes preserved. |
| P2-c received-request lifecycle | **Repaired within pure scope.** `Finding.parse_state` (`never_parsed` / `parse_failed` / `parsed`) and `Finding.attempt` distinguish pre-parse binding failure, a mismatch found in a parsed response, and old-lineage hold; a parsed response is never labeled "not parsed". The precise shared persistence outcome is recorded as open decision RD-05; no competing code or state was invented. |

## 4. I-09 context variants (evidence)

- Trusted valid device clock: the historical DS-10 section 6.2 and V1-P13 contexts, `context_digest`
  `sha256:c73cb74a...` and authority digest `sha256:3f1c8293...` are reproduced exactly (unchanged tests).
- Untrusted/unknown/user-stated/unusable clock: `source.captured_at` and `ctx:source.captured_at` omitted; the (empty)
  `trusted_context` object retained; no null or other timestamp; disclosure scope = the 11 fields actually disclosed (the
  trusted scope minus `source.captured_at`); original clock facts retained locally in `ClockDecision` outside the context and
  every digest.
- Labeled fixture `product/fixtures/ai/test_profiles/untrusted_clock_context.json` (two variants: suspect clock, unusable
  `-00:00` offset) holds the context, scope, authority preimage and digests. **Its digest values were computed with the labeled
  test double of the accepted profile; they are not accepted specification values and are not WP01 engine output.** The
  catalog digest is unchanged by the clock; the context and authority digests change visibly with the scope.

## 5. Results (implementer-run)

Environment: Windows 11, uv-managed CPython 3.12.16, standard library only, `PYTHONUTF8=1`. No installs, no network, no
provider calls, no real data, no spend.

| Check | Result |
|---|---|
| `uv run --no-project --python 3.12 python product/tests/wp02/run_tests.py` | **Ran 315 tests, OK** (previously 240) |
| Governance: `python -m unittest discover -s tests` | **Ran 55 tests, OK** |
| `scripts/context.py validate` | OK: 30 requirements, 12 decisions, 19 tasks (structural only) |
| `scripts/context.py check R1-I02` | no holds (authorization "not assessed"; the tool grants nothing) |
| `scripts/context.py build R1-I02` | exit 0; 20 of 20 reference fingerprints `blob_oid_verified: true` |
| Historical vector/fixture checks | DS-10 spec-extracted fixtures, section 3.4/3.5/P13 digest recomputation, PIN-01 V1-P13 and V1-N29 tests: all within the 315 |
| CRLF checkout | Clean clone with `core.autocrlf=true` of the pushed commit passes the WP02 suite (result reported with the push, section 9) |

WP02 tests by module: classification 24, context_builder 24, envelope 39, groups 75, purity 8, response_parse 28,
revision_set 21, spec_fixtures 15, vector_matrix 7, **rp01_p1_reproduction 25, rp01_repairs 49** = 315. No test skipped in
a full checkout.

**Targeted mutation sensitivity (implementer-run, not independent):** 29 mutations of the repaired logic (missing-anchor
handling, envelope key sets, evidence path exactness, interval paths, anchor/trusted-reference validation per basis, pending
rule and its provenance condition, edge-only/optional/pending slot logic, scientific qualifier requirement, shared-problem
mapping, five clock-component checks, trusted-reference surface, text-digest and `captured_at` checks, parse-state, context
invalid outcome, optional digest re-verification) were applied to scratch copies; the suite failed on all 29. A mutation
that makes the suite crash counts as detected. This is a sensitivity check, not a coverage proof. The earlier 10-mutation
probe of `a9693b6` is superseded.

Tests that had encoded the superseded behavior were updated deliberately: envelope field-type and anchor key tests (now
group-local), the pending-needs-no-evidence test (now refused), context-shape raise test (now `context_invalid`), the shared
reason pass-through test (now mapped to the fallback token), clock tests (`-00:00`, calendar tokens), the trusted-context
type test (now exercises the group validator directly because the pipeline refuses non-capture trusted references), the
outcome field set, the outward finding keys (`parse_state`), and the purity allow-list (`calendar` replaces `datetime`).

## 6. Vector traceability

`VECTOR_TRACEABILITY.md` (generated from `product/fixtures/ai/vector_matrix.json`, completeness and citation checked by
`test_vector_matrix.py`) was updated for P03, P04, P11, P12, N06, N09, N12, N15, N22, N23b, N24, N25, N27 and N28. Class counts
are unchanged: executed_pure 9, partial 19, deferred 16 (44 vectors). The header now states that test-double agreement is
not production catalog-engine acceptance. Historical trusted-clock and PIN-01 vectors are preserved.

## 7. Interpretations, compatibility, remaining decisions

I-01..I-12 dispositions, CR-01..CR-10 refinements, remaining decisions RD-01..RD-07 and the deferred integration obligations
are in `product/prims/ai/INTEGRATION_CONTRACT.md` sections 5, 8, 9 and 10. Highlights: the `pending` provenance/placeholder
rule (RD-01), catalog multiplicity (RD-02), permitted evidence descendants (RD-03), shared persistence outcome for a parsed
echo mismatch and for `context_invalid` (RD-05), offset policy (RD-06). Minimum later adaptations: shared `DigestPort` and
strict parser adapters; catalog slot/navigation/pending/scientific-qualifier declarations; the shared `Problem` token sets;
capture-clock profile mapping; authoritative group identity; later authorized query and admission work.

## 8. Limitations

1. Labeled test doubles (`wp02_support/doubles.py`) stand in for WP01; the CF02 profile is reconstructed from DS-10 section 2.7.
   Agreement with them is not production catalog-engine acceptance; the double implements `qualifier_evidence_required` as
   "every declared qualifier except role/evidence_status" and pending positions from configuration, which are test-profile
   choices.
2. The `pending` rule (explicit unknown provenance + group-local participant + catalog permission) and the evidence-descendant
   whitelist are WP02 interpretations of DS-10 2.3.1 awaiting confirmation (RD-01, RD-03).
3. The clock offset range and rejection of lowercase `t`/`z` are conservative WP02 choices (RD-06).
4. Overlap/conflict, `GROUP_SCOPE`, authority, cross-request duplicates and authoritative group identity remain undecided in the
   pure layer (deferred).
5. Counts, the reproduction run and the mutation probe are implementer-run on one environment.

## 9. Publication boundary

Changed paths are limited to `product/prims/ai/**`, `product/tests/wp02/**` and `product/fixtures/ai/**` (16 modified, 4
new). No shared engine, DDL, persistence, service signature, provider transport, other package, governance, registry or
claim file was modified. The new files contain only synthetic data and spec-derived fixtures; a scan for local paths, user
names, e-mail addresses, credential-like strings and quota data found none outside the intentional test canary strings
(`SECRET_CANARY_7f3a`, `CANARY_SECRET_a9f3`) and the purity test's forbidden-word list. No `__pycache__` is committed.

Post-push verification (remote HEAD, tree, changed paths, ancestry of `a9693b6`, CRLF clone result) is reported with the push
and is not restated in this file, which is part of the pushed commit.

## 10. Claims vs independent verification

| Implementer claim | Independently verified |
|---|---|
| Four P1 and three P2 repaired within pure scope; 315 WP02 + 55 governance tests pass; matrix and contract updated | **No** - awaiting R1-I02-R02 |
| Interpretations I-04/I-05/I-09/I-10/I-11/I-12 implemented as approved | **No** |
| Untrusted-variant digests | **No**: test-double values, not accepted spec values |
