# R1 integration candidate — design delta record

Public-safe synthetic evidence. This record documents an isolated integration candidate. It is not product acceptance, not ADR approval, not a merge into `main`, not real-use authorization and not RV-04 evidence. The record does not embed the final commit's own SHA; the final candidate identity is reported separately after committing.

## 1. Identity and scope

- Repository: `wishion-Ni/PRIMS` (public).
- Candidate branch: `integration/r1-design-candidate`.
- Isolated worktree outside all pre-existing worktrees; no existing branch, worktree or ref was reset, reused, overwritten or removed.
- Raw integration head before any correction: `e935504f4624736274048a837bb9ba221f91ebdc`.
- Raw integration tree: `3f33a6cba8e2f58752eee25df01865291c9c9a8e`.
- Pre-record verification checkpoint (corrections commit): `5a90ff3d54b364df3481fb366e95e567cd0cb576`. This record commit is a later child of that checkpoint.
- Corrections are a separate bounded commit on top of the raw merge commits. The final candidate HEAD is reported after committing, not inside this file.
- All content is synthetic. No real research data, credentials, local inventories, quota data, private paths, provider calls, paid spend, dependency installation or host/ACL/global Git changes occurred.

## 2. Frozen inputs and ancestry

| Input | Exact value | Verification |
|---|---|---|
| Accepted main | `80fc6efb1973846e0d8ba87d97daa20f38aaeace` | `origin/main` and `origin/HEAD` matched at start; local stale `main` was not used |
| Shared reviewed baseline | `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` | ancestor of all five candidates; 81 commits ahead of accepted main |
| A — DS-03/DS-11 | `35355a2bc2b7f811e3b7887ff0df8f748e264859` | exact base of this candidate |
| E — DEV-CONTEXT-A01 | `a61ec439f12e57ae707fdfbfd3a00b7ebcdbe8cd` | merged non-fast-forward |
| C — DS-04/05/07 R1 contracts | `835ccfb084dc7d83bcd53b85b12b5464bd133c75` | merged non-fast-forward |
| D — DS-09/10 R1 contracts | `332ef2b8d7aabdc3c9bc0ada59716a0688f20bad` | merged non-fast-forward |
| B — DS-12-A01 exploration | `f3524f21ebe8b430a2fefb89333d6d7532d647f5` | merged non-fast-forward |
| Coordination | `c59e811068694ba61d91e1cb442d040a43986aa8` | remote matched; not merged into this candidate |
| Original shared claim authority | `7caf97293e1a2c52d05f0b074c105878eaef0d28` | exists; claim scope rechecked, not edited |

Merge commits, in order:

| Order | Merge commit | Input |
|---|---|---|
| 1 | `d3a1bda84eb5209c00e7917a33596cda168d13fd` | E |
| 2 | `e6d5764caa123ced21dced509ca95e7b213b0079` | C |
| 3 | `3799ec15cfe502ea13b5e7f87ca8232287f717da` | D |
| 4 | `e935504f4624736274048a837bb9ba221f91ebdc` | B |

All five frozen candidate commits are ancestors of the raw integration head and of the corrected candidate. No squash, cherry-pick, rebase or history rewrite was used. Each merge exited 0, changed only the expected candidate paths, and left a clean tree (`git diff --check` passed after each merge).

## 3. Correction disposition

### 3.1 CD-R02 integration conditions IC-01–IC-14

| ID | Disposition | Primary locations | Verification |
|---|---|---|---|
| IC-01 | cf01 is now an ambiguous-boundary negative example, not a disjoint admission. Start/end field paths and the `effective_scope.boundary` rule are explicit; cf01 has no transition anchor, so its result is `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`. A separate static positive boundary shape is documented without inventing seconds. | DS-10 §2.3.1, §2.7, §2.8, §10 (V1-P08/P10/N18) | cf01 summary/resolution checked; no contrary disjoint claim remains; exact start/end anchors 60–65/66–71 and 80–85/86–91 verified |
| IC-02 | `inferred` added to the `FieldEvidence.epistemic_status` enum; not added to the Domain `observation` enum. | DS-10 §2.3.1 | all 20 JSON blocks strict-parsed; all field-evidence values checked against the enum |
| IC-03 | All four `binding_of_attempt`/`binding_uses_instrument` relations use `evidence_status: inferred` with derived/inferred evidence and matching derivation; `EvidenceStatus` is declared. | DS-10 §2.3.1, §2.8 | qualifier/certainty/epistemic triple checked for all four relations |
| IC-04 | `binding_status` removed from the model profile; the trusted service sets `active` at admission. Trusted context resolves only through the disclosed digest-bound `trusted_context` map with an exact value; invented/unauthorized refs block. Negative vectors added. | DS-10 §2.3.1, §2.7, §2.8, §6.2, §10 (V1-N22/N23) | no model-writable `binding_status` remains; `ctx:source.captured_at` resolves exactly; no local authority metadata disclosed |
| IC-05 | The erroneous date string used as a source anchor is removed. `occurred` is a typed relative `TimeExpr` with `reference_time` resolved through disclosed capture metadata; day precision is retained and no time is invented. Downstream digests recomputed. | DS-10 §2.5, §6.2, §3.5 | proposal digest and all dependent digests recomputed and matched |
| IC-06 | Attempt status, observation `epistemic_status` and operator type align to DS-04; `ActorRef` or explicit unknown is required; scientific operator identity is separated from application authorization. | DS-10 §2.3.1, §2.7 | exact DS-04 sets used; fixture values validated |
| IC-07 | `unknowns` list with `slot`/`reason` and field evidence added for attempt `plan_ref` and binding `configuration_ref`/`calibration_refs`; unknown is never an endpoint; missing mandatory reference without a reason blocks. Positive and negative vectors added. | DS-10 §2.3.1, §2.7, §2.8, §10 (V1-P09/N24–N26) | cf01 `unknowns.plan_ref` evidence present; rule and vectors checked |
| IC-08 | Exact `prims.request.authority/1` preimage defined (excludes self digest and `disclosure_context_digest`); authority and disclosed-context digests are separately and jointly bound; 11th manifest entry added; persistence added to §1/§6.2 and DS-09 I-S11. | DS-10 §1, §3.2, §3.5, §5.5, §6.2; DS-09 I-S11, §4.3 | authority digest `cbd9de86…` reproduced exactly; receipt carries both digests |
| IC-09 | Duplicate `review_generation` table row removed. Approval fixture now explicitly binds source, catalog and `base`; `base` is a historical-pin set, never a mutation CAS base. Generation/authority/invalidation/consumption/terminal-receipt semantics preserved. | DS-10 §5.2, §5.5 | approval digest recomputed with the added fields |
| IC-10 | Receipt `source_links` now enumerate operation and field-evidence anchors per record/relation, with `unanchored_evidence` for anchorless unknown/derived evidence; receipt and admitted records retain traceable provenance. | DS-10 §5.5 | receipt digest recomputed; five linked anchors plus one unanchored row checked |
| IC-11 | g2 corrected so its only intentional defect is the fabricated operation anchor; all attributes are explicit unknown with field evidence; deterministic primary error is `GROUP_ANCHOR`; it cannot be admitted. | DS-10 §2.5, §10 | strict parse; fabricated anchor confirmed to mismatch source; V1-P04 keeps g2 blocked |
| IC-12 | e10b775 requirement trace restored in DS-10 §11.3, including REQ-AI-002, REQ-CORE-004, A2-04/09, gates 1/3/6, C1 rule 6, A1/A4, DS02_CAPTURE_ADMISSION, DS02_VERSION_AUTHORITY §3, OP/P/V and GI03. E7 locator corrected. Minimum certainty is restored; only rich certainty is deferred. Stale unresolved wording pruned; implementation obligations retained. | DS-10 §2.6, §11.1–§11.3, §12; DS-09 §12 | trace table present; minimum-certainty statement present; no settled policy listed as open |
| IC-13 | One generic outward reference error, `GROUP_REF_UNAVAILABLE`, replaces the two outward codes; internal distinction is bounded to authorized diagnostics. `REQ_BINDING` (pre-dispatch) and `REC_OLD_LINEAGE` (post-restore response/hold) are explicitly separated. | DS-10 §4.1–§4.3, §10 (V1-N07/N12/N27); DS-09 §5.3, §7.2 | no remaining `GROUP_REF_NOT_IN_CONTEXT` outward code; lifecycle split documented |
| IC-14 | DS-09/10 current Domain locators updated to C-F02 at `835ccfb`; historical C-F01/`aca75b06` evidence retained. DS-04/05 stale `aca75b06` notes converted to historical statements. Domain `field_provenance` maps explicitly to wire `field_evidence`. The integrated tree is the current candidate source of truth; older pins remain historical. | DS-09, DS-10, DS-04, DS-05, DS-07 | locator search and provenance mapping checked; no circular/self-referential commit identity added |

### 3.2 A-F01 documentation corrections

| Item | Disposition | Location |
|---|---|---|
| A-F01.1 | DS02_TEMPORAL_MODEL rows 105 and 137 added to the I12 matrix with R1+ candidate extraction/recall and assisted retrieval retained as future scope beyond narrow RV-04. | `architecture/DS03_DS11_I12_COMPATIBILITY.md` |
| A-F01.2 | Historical ADR-0006 acceptance locator corrected to baseline `d7270d63…` and integrated head `3c6f4ed2…`; the historical acceptance itself is unchanged. This one-line correction is explicitly named by A-F01 even though it is outside the §4 path list. | `architecture/DS02_ACCEPTANCE_BASELINE.md` |
| A-F01.3 | DS-04/05/07 projection routing aligned to §§1–2 plus §5 (and §3 for DS-07 export/reader), with gate locators; registry purpose strings aligned. | DS-04/05/07 status lines; `tasks/registry.json` |

### 3.3 B-R02 and context routing

- B-R02: `experiments/ds12/EVIDENCE.md` demo count corrected from 51 INFO to 41 INFO; prototype behavior and tests were not changed.
- Routing: DS-04 gets its own minimum contract as `required`; DS-05 gets DS-05 plus the DS-04 actual-use interface; DS-07 gets DS-07 plus DS-04/05 interfaces; DS-09 gets DS-09 plus the DS-10 proposal interface; DS-10 gets DS-10 plus DS-09/Domain interfaces; DS-12 gets all five minimum contracts as precise `reference` locators for direct pinned retrieval before final R1 planning. No `final_r1_plan` prerequisite was changed.

## 4. Newly executed verification

All commands used the installed managed CPython 3.12 with `-B` and explicit UTF-8. No dependency installation.

| Check | Result |
|---|---|
| `scripts/context.py validate` | exit 0: 30 requirements, 12 decisions, 13 tasks; structural checks only |
| `scripts/context.py status` | exit 0; two existing DS-03/DS-11 task blockers reported; no status edit to obtain a pass |
| Governance unittest suite | 55 tests, 0 failures (55/55) |
| Packets built: DS-03, DS-04, DS-05, DS-07, DS-09, DS-10, DS-11, DS-12 | all exit 0 at the pre-record checkpoint; helper reported “no truncation”; packet sizes 125,885 / 146,437 / 127,383 / 125,781 / 136,123 / 200,738 / 128,867 / 95,809 UTF-8 bytes respectively |
| `context.py check DS-12 --phase final_r1_plan` | exit 1 as expected: seven task holds (DS-03, DS-04, DS-05, DS-07, DS-09, DS-10, DS-11) and nine ADR holds (0001–0005, 0008–0011); no state change |
| DS-12 prototype tests | 156 tests, 0 failures, 0 skips, 16.338 s, run from `experiments/ds12/` with `PRIMS_DS12_RUNTIME` set to a new external synthetic directory |
| Synthetic CLI demo | exit 0, `outcome: demo_complete`, receipt and retry evidence present |
| Bounded Tk smoke | exit 0, `outcome: ui_closed` (`--close-after-ms 1500`) |

Committed-source evidence at the pre-record checkpoint (`5a90ff3…`) was checked in all eight packets. Every packet reported `git_evidence: available`, `pinned_revision == observed_revision`, every source `tracked` with `blob_oid_verified: true`, no `content_modified` or `missing` source, and no missing required source. Representation differences were only `crlf_only` or `identical` (Windows checkout versus committed LF), explicitly labeled rather than treated as equality. No mandatory context was truncated.

Runtime stores, backups, logs and generated artifacts were kept outside the repository. The worktree has no unintended generated or untracked files.

## 5. Fixture, source and digest evidence

Strict parsing with duplicate-key rejection:

| Document | JSON blocks | Failures |
|---|---|---|
| DS-04 R1 minimum contract | 4 | 0 |
| DS-05 R1 minimum contract | 2 | 0 |
| DS-07 R1 minimum contract | 2 | 0 |
| DS-09 R1 minimum contract | 3 | 0 |
| DS-10 R1 minimum contract | 9 | 0 |

Source-anchor, field-path, enum, stated/inferred, unknown and trusted-context checks passed on the DS-10 §2.5 and §2.8 fixtures. The g2 fabricated anchor was confirmed to mismatch its source and remains the intentional negative case. The cf01 source is 100 Unicode scalar values with UTF-8 SHA-256 `b6bf895a…`; its two binding pairs carry explicit start/end anchors but no common-transition anchor, so they remain overlap-unknown.

Recomputed digest chain (canonical profile `prims.canonical/python-sorted-json/1`):

| Object | Domain | Recomputed value |
|---|---|---|
| Source literal | raw SHA-256 | `sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0` |
| Capture request | `prims.capture.request/1` | `sha256:8d72976cd2fbd4caac1c14f5307f201721b53e50063b6748eec7d2a2be674357` |
| Catalog | `prims.catalog/1` | `sha256:6d520851a93fad8389fe1b895752e51ff6d7d264cc89938383db14b6ba146983` |
| Context | `prims.request.context/1` | `sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8` |
| Authority binding | `prims.request.authority/1` | `sha256:cbd9de86aec6c629601a6a963186fba8099065ba4091c768d81ffbd002ddd445` |
| Proposal payload | `prims.proposal.payload/1` | `sha256:0df721d07caebac42aa9b2eb4ad2b04fc9480ee2d147912313828fe465774a51` |
| Group `grp_syn_measure`/g1 | `prims.review.group/1` | `sha256:5504dac190510b60153b1d678b693c02c00a26d307f9ea99403b5e4afbd1bec3` |
| Group `grp_syn_config`/g2 | `prims.review.group/1` | `sha256:877dc4c276665ab490873645ca8036d098a8668bfd99c25e1d7ecdb4347ceb0a` |
| Approval binding | `prims.approval/1` | `sha256:c0d17f1da4ea749613492e1a701300c6a407a4f7f35243f724f8d31dee8cbe44` |
| Admission operation | `prims.admission.operation/1` | `sha256:bc9e45f5557cbb0797d21ab4fe8077bd86aec0f41682e01797e5e79f45b79f70` |
| Receipt payload | `prims.admission.receipt/1` | `sha256:ff6b1fb4e3113a77601e03d20d7c3ed2d3b0f00e748333a55f624c40c9efbb61` |

The authority preimage excludes both the authority digest itself and `disclosure_context_digest`; the approval and receipt carry the authority digest and the complete-context digest separately and jointly. The receipt links the operation anchor, the `occurred` and `attempt_count` field anchors, and both relation assertion anchors, with one explicit unanchored unknown field.

## 6. Evidence provenance

| Class | Meaning in this record |
|---|---|
| Prior independent review | CD-R02 verdict **PASS WITH CONDITIONS**, with seven settled normative issues and fourteen integration conditions, as supplied to this task. The earlier IH01 review receipt records **PASS with integration conditions**, 0 P0, 0 P1, 5 P2, 5 P3; it is historical coordination evidence, not a new review. A-R02 and B-R02 are prior review identifiers for documentation corrections; no new verdict is claimed for them here. |
| Author-reported candidate evidence | A–E implementation/design reports and the candidate documents' own recorded tests (for example B's 156 implementer-reported prototype tests and E's reported helper tests). They are not treated as independently re-executed by this task. |
| Newly executed here | Governance 55/55, DS-12 156/156, CLI demo, Tk smoke, strict JSON parsing, digest recomputation, anchor/enum/unknown checks, eight context packets, final-plan hold check, ancestry and ref checks, and committed-source evidence checks. |

This task constructed and verified an integration candidate. It did not independently review the scientific design semantics, did not approve any ADR, did not accept any task and did not exercise real AI, real data, an installed product, independent backup or RV-04.

## 7. Holds, obligations and stop state

- `final_r1_plan` remains HOLD: seven task holds and nine ADR holds. No task status, applicability, acceptance record, owner/attempt, dependency, phase prerequisite, blocker, decision status or approved scope was altered.
- DS-00/01/02 acceptance decisions, statuses and acceptance records are unchanged; ADR-0006/0012 historical acceptance is unchanged. The only edit to `architecture/DS02_ACCEPTANCE_BASELINE.md` is the explicitly required A-F01 historical ADR-0006 locator correction; its decision, scope, dates and counts are untouched.
- DS-03 and DS-11 retain their existing blockers; IH01 and the coordination record remain owned by Project Control.
- There is no production V1 validator, no executable Domain validation implementation and no admitted production fixture. Static vectors are separate from executable validation.
- DS-12 obligations remain: physical schema/store version/migration, per-field evidence storage/indexing/UI, diagnostics retention/registry, restore/promotion authority, independent backup target, Windows installation, provider entitlement/route, genuine authorized AI, and the six real-use gates. No DS-12 product implementation was started.
- No merge into `main`, no force push, no deletion of an existing worktree, no ADR/task state change, no real data, no provider call, no paid spend, no dependency installation and no host/ACL/global Git change.

## 8. Recommendation

**READY FOR INDEPENDENT INTEGRATION DELTA REVIEW.** The fourteen CD-R02 conditions, the three A-F01 corrections, the B-R02 typo and the context-routing updates are applied and verified within the isolated candidate. The candidate is not self-accepted; independent delta review and owner approval-to-integrate remain required. If any frozen ref, scope rule or verification result is rejected, the candidate returns to HOLD.

Final candidate HEAD is reported in the delivery message after the commit, not in this record.

## Appendix A — I-A02 condition closure (C1/C2)

This appendix is additive. Sections 1–8 above remain the historical I-A01 checkpoint and are not rewritten. I-R01 independently verified that checkpoint (ancestry, 55 governance tests, 156 exploration tests, eight context packets, eleven canonical digests) with verdict **PASS WITH SPECIFIC CONDITIONS**. This appendix closes only C1 and C2.

### A.1 Starting state and scope

| Item | Value |
|---|---|
| Starting HEAD | `f635cb5139c1e2a052929cabf4c69078c7d6d94e` |
| Branch | `integration/r1-design-candidate` |
| Worktree at start | clean; exact remote ref matched |
| Frozen refs | unchanged (`main` `80fc6ef`, coordination `c59e811`, A–E task tips unchanged) |
| Changed files in this closure | `architecture/DS10_R1_MINIMUM_CONTRACT.md`; `tasks/registry.json` (DS-12 wording only); this evidence record (appendix only) |
| Not changed | prototype code/tests, Domain contracts, historical acceptance, ADR registry, governance policy, task state/prerequisites |

### A.2 C1 — complete disclosure binding

- The authority `disclosure_scope` is now the exact disclosed-context field inventory: `request_id`, `domain_id`, `catalog_version`, `catalog_digest`, `catalog`, `source.source_id`, `source.revision`, `source.captured_at`, `source.text`, `source.text_sha256`, `candidates`, `trusted_context`.
- DS-10 §6.2 now maps every scope entry to its exact context field and states that every disclosed context field is covered exactly once. Local-only authority fields (`store_instance_id`, `lineage_id`, `route_id`, `recipient`, `policy_revision`, `prompt_template_version`, lifecycle/grants) are not disclosed and are not added to the scope.
- No context field was added or removed; actual provider disclosure was not expanded. Only the binding description was corrected to match the existing disclosed context.
- The §3.2 `prims.request.authority/1` preimage is unchanged in shape. Because `disclosure_scope` is part of that preimage, its corrected value changes the authority digest; the context digest and the independent context/authority bindings remain separate and jointly bound.
- Exact-match validation now applies uniformly to every `TrustedContextRef`, including `TimeExpr.reference_time` and `FieldEvidence.context_ref`. Unknown, unauthorized, invented, missing or mismatched references block the affected group with `GROUP_TRUSTED_CONTEXT`, without hidden-data disclosure or fallback.
- Static negative vector added: `V1-N23b` — a resolved `reference_time` whose value mismatches the disclosed `trusted_context` blocks the group.

New C1 digest values (complete eleven-digest manifest republished in DS-10 §3.5):

| Object | Recomputed |
|---|---|
| Authority binding | `sha256:3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd` |
| Approval binding | `sha256:6d3b3ef55e36a74af18b5ec199c4dc93115228b655845194cbfdcd4234a41ffe` |
| Admission operation | `sha256:bc9e45f5557cbb0797d21ab4fe8077bd86aec0f41682e01797e5e79f45b79f70` (unchanged; group/context unchanged) |
| Receipt payload | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

The other seven manifest values are unchanged: source `7c9ec2d0…`, capture `8d72976c…`, catalog `6d520851…`, context `c73cb74a…`, proposal `0df721d0…`, g1 `5504dac1…`, g2 `877dc4c2…`.

Historical I-A01 values (authority `cbd9de86…`, approval `c0d17f1d…`, receipt `ff6b1fb4…`) remain historical checkpoint evidence in section 5 above and in DS-10 §3.2/§3.5 notes. They are not the current fixture and are not silently reinterpreted.

### A.3 C2 — optional calibration references

- DS-10 now aligns with DS-04 §3.9: `calibration_refs` is optional, not a required reference slot.
- No calibration edge means only that no calibration reference is established. It does not assert valid calibration, unnecessary calibration or that no calibration was used.
- An explicit `unknowns` entry for `calibration_refs` with a reason and `FieldEvidence` may be supplied, but is not required.
- Present calibration references are exact authorized pins (`binding_uses_calibration`); no template, latest or adjacent-run fallback.
- Required `plan_ref` and `configuration_ref` keep the existing reference-or-explicit-unknown rule. Mandatory `binding_of_attempt` and `binding_uses_instrument` edges remain mandatory.
- Actual-use evidence and derived calibration validity remain separate.
- Both cf01 bindings (`tmp_b1`/`tmp_b2`) carry the mandatory attempt, instrument and configuration edges and no calibration edge. Under the corrected optionality that is valid and does not imply anything about calibration validity; the ambiguous `11:30` interval remains `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`.
- Vectors added/corrected: `V1-P11` (no calibration edge is valid), `V1-P12` (explicit optional calibration unknown), `V1-N28` (a present calibration edge must be an exact authorized pin).

### A.4 Documentation cleanup

- DS-10 §11.3 trace row `V08/V10/V26/V30` no longer points to the nonexistent §4.6; it points to §4.2, §4.4, §5 and §6.
- DS-12 design-source purposes now distinguish the current **proposed candidate** input from the requirement to retrieve the exact **approved** source text from its pinned commit before final R1 planning. They remain `reference` locators; no prerequisite or task state changed.

### A.5 Verification

| Check | Result |
|---|---|
| DS-10 strict JSON parse with duplicate-key rejection | 9/9 blocks valid; all affected contract fixtures 20/20 valid |
| C1/C2 semantic verifier | 0 errors: scope completeness, every `TrustedContextRef` exact match, authority/approval/operation/receipt digests, cf01 mandatory edges, optional calibration absence, negative vectors, §4.6 absence |
| Governance `context.py validate` | exit 0 (30 requirements, 12 decisions, 13 tasks) |
| Governance tests | 55/55 pass |
| Relevant context builds | DS-10 and final-candidate packets exit 0; helper reports no truncation; committed-source evidence pinned to the final HEAD with all blobs verified |
| `final_r1_plan` | still HOLD: seven task holds and nine ADR holds |
| Prototype behavior | no prototype source/test file changed since I-R01; the independent 156/156 result is reused, not re-executed, and is not claimed as new evidence |
| Production validator | none exists; these are static contract checks, not a V1 validator |

### A.6 Stop state

No main merge, acceptance, ADR change, task-state/prerequisite change, provider call, real data, spending, dependency installation, DCO activation, host/ACL/global Git change or product implementation occurred. The historical locator scope exception and existing commit-email metadata remain owner-confirmation items and are not presumed approved.

Recommendation: **READY FOR NARROW I-R02 CONFIRMATION.** Final candidate HEAD is reported separately after the correction commit.
