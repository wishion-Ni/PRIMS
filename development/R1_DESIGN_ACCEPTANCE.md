# R1 design acceptance — limited owner approval record

Public-safe historical acceptance record. This is design acceptance, not product implementation, real-use authorization, provider activation or R1 release. The bookkeeping commit's own SHA is intentionally not embedded; the final main HEAD is reported in the delivery message after publication.

## 1. Owner approval and exact reviewed state

| Item | Value |
|---|---|
| Owner approval date | 2026-12-11 |
| Approval kind | Owner-approved integration of the exact reviewed candidate; limited R1 design acceptance and acceptance bookkeeping |
| Exact approved candidate | `9538dd03c712c257542000ca0a70e083682a7138` |
| Previous main | `80fc6efb1973846e0d8ba87d97daa20f38aaeace` |
| Integrated main | `9538dd03c712c257542000ca0a70e083682a7138` |
| Verified integrated tree | `d15107dcf59b93bb8fcc61b27638cdc5e569c4ac` |
| Integration method | Non-force fast-forward; all 105 candidate commits preserved; remote main and reviewed candidate identical |
| Authorized design scope | DS-03/04/05/07/09/10/11 limited R1 design; ADR-0001/0002/0003/0004/0005/0008/0009/0010/0011 logical design |
| Explicitly excluded | Product implementation, real research data, provider selection/activation, disclosure authorization, new spending, R1 release approval, physical database/UI/language/deployment decisions |

The owner separately confirmed the historical `DS02_ACCEPTANCE_BASELINE.md` locator correction, including the words "at that review", and accepted the existing public commit-email metadata while preserving Git history. No email addresses are reproduced here.

## 2. Accepted tasks

All seven acceptance records use `reviewed_head = integrated_head = 9538dd03c712c257542000ca0a70e083682a7138`. Requirements, acceptance criteria, dependencies, decisions, design sources and applicability are preserved. Historical evidence is retained and only appended to.

| Task | Limited accepted design | Historical owner / attempt / baseline |
|---|---|---|
| DS-03 | File identity, storage, lifecycle and preservation design | Project Control / DS-03-A01 / `2656e7f…` |
| DS-04 | Minimum specimen/event/attempt/observation contract | DSH Domain / DS-04-A01 / `3cf7b9f…` |
| DS-05 | Minimum instrument/configuration/calibration contract | DSH Domain / DS-05-A01 / `3cf7b9f…` |
| DS-07 | Minimum analysis/figure/manuscript/evidence contract | DSH Domain / DS-07-A01 / `3cf7b9f…` |
| DS-09 | Minimum Research Stream/capture/review contract | DSH Intelligence / DS-09-A01 / `3cf7b9f…` |
| DS-10 | Narrow R1 RV-04 and Proposal V1 design contract | DSH Intelligence / DS-10-A01 / `3cf7b9f…` |
| DS-11 | Local authority, designated writer, independent backup, recovery and migration design | Project Control / DS-11-A01 / `2656e7f…` |

DS-03 and DS-11 close only the active IH01 integration blocker. The original blocker text is retained in `ih01_blocker_closure` evidence; historical audits and findings are not erased. DS-06, DS-08 and DS-12 remain unaccepted. DS-12 remains a planning task and is not accepted on the basis of the exploration prototype.

Each accepted task records limited scope, date, remaining implementation obligations and the actual shared claim owner/attempt/baseline. Acceptance is historical design acceptance attached to the integrated design commit; it is not a new implementation claim.

## 3. Newly accepted ADRs

Exactly nine candidate ADRs become accepted. Decision texts are preserved; acceptance adds date, reviewed baseline, integrated head, approval kind, scope and exclusions.

| ADR | Accepted logical decision | Principal exclusions |
|---|---|---|
| ADR-0001 | Software separated from real research data | No real-data rights, transfer or release approval |
| ADR-0002 | Offline local-first core; RV-04 still independently required | No provider activation, implementation or real data |
| ADR-0003 | Institutional shared storage is an external source | No institutional access or permission implied |
| ADR-0004 | Logical identity separate from physical storage; path is location evidence | No physical schema/layout or migration |
| ADR-0005 | Reference/custody/cache/replica/backup are orthogonal axes | No retention automation, deletion or implementation |
| ADR-0008 | One designated primary writer per StoreID; no live DB sync | No engine selection, deployment or fencing claim |
| ADR-0009 | Capture-first Research Inbox; mobile to be evaluated | No UI/mobile, notification or storage-engine selection |
| ADR-0010 | DCO optional/non-authoritative; external AI by authorization only | No provider, price, disclosure or RV-04 evidence |
| ADR-0011 | Independent versioned backup, verified restore and authorized migration | No actual backup target, restore/migration execution or release |

ADR-0006 and ADR-0012 retain their historical acceptance records exactly. ADR-0007 remains candidate for DS-12. Physical database, GUI, language, deployment, provider and real-use decisions are not inferred from this logical acceptance.

## 4. Prior dispositions

| Identifier | Disposition and evidence class |
|---|---|
| IH01 | Reported independent review recorded PASS with integration conditions (0 P0, 0 P1, 5 P2, 5 P3). Active integration blocker closed by owner-approved, verified integration. Historical blocker text retained. |
| A-R02 | Reported documentation review identified three corrections; all applied. The DS02 historical locator wording was owner-confirmed. |
| B-R02 | Reported exploration review identified the `51 INFO` demo-count typo; corrected to `41 INFO` without changing prototype behavior or tests. |
| E-R01 | Targeted review of the committed-source evidence helper. The original E report was author-reported; I-R01 independently exercised the helper, and this acceptance verifies pinned-source evidence at the clean bookkeeping commit. No separate formal E-R01 verdict is asserted here. |
| CD-R01 | Reported B3–B7 corrections applied to the Domain and Intelligence contracts. |
| CD-R02 | Reported independent review PASS WITH CONDITIONS; seven normative issues settled and fourteen integration conditions. IC-01–IC-14 were applied in I-A01, with C1/C2 closed in I-A02. |
| I-R01 | Independent verification reported PASS WITH SPECIFIC CONDITIONS: ancestry, 55 governance tests, 156 exploration tests, eight context packets and eleven canonical digests. |
| I-R02 | Narrow C1/C2 confirmation reported complete by Project Control, followed by owner approval. This bookkeeping task did not re-review C1/C2; that confirmation remains reported evidence. |

## 5. Claims, freeze and historical scope

| Package | Historical owner | Attempts | Final candidate head | Disposition |
|---|---|---|---|---|
| A | Project Control | DS-03-A01, DS-11-A01 | `35355a2…` | Completed design candidate; integrated and frozen |
| B | Claude Core | DS-12-A01 | `f3524f2…` | Completed bounded exploration; frozen, not product authority |
| C | DSH Domain | DS-04-A01, DS-05-A01, DS-07-A01 | `835ccfb…` | Completed design candidate; integrated and frozen |
| D | DSH Intelligence | DS-09-A01, DS-10-A01 | `332ef2b…` | Completed design candidate; integrated and frozen |
| E | DSH Engineering | DEV-CONTEXT-A01 | `a61ec43…` | Completed helper/evidence candidate; integrated and frozen |

The original coordination snapshot and original task branches remain historical and unchanged. Old attempts cannot resume under stale claims; any future revision requires a separate explicit claim. Commit-email metadata in preserved public history is accepted by the owner and is not reproduced in this record.

## 6. Bounded governance test repair

`PinnedCandidateTest.test_adr_0010_visibility_and_ordinary_versus_phase_holds` previously hardcoded ADR-0010 as candidate and expected DS-10 phase holds. That was valid before acceptance and invalid after the authorized transition.

The repair preserves ADR-0010 visibility and packet routing and the ordinary-versus-phase distinction. It verifies pre-acceptance behavior against a copied, isolated synthetic registry state (never mutating live registries) and verifies live accepted-state behavior and hold removal against the actual current registries and live DS-12 packet. No assertion was deleted, no test was skipped, no passing outcome was hardcoded, and the readiness implementation was not changed. No broader helper or production-code change was required.

## 7. Verification and remaining obligations

Verification is performed at the clean bookkeeping commit: governance unittest suite, `context.py validate`, `context.py status`, ordinary readiness for accepted tasks and DS-12, `check DS-12 --phase final_r1_plan`, and context builds for DS-03/04/05/07/09/10/11/12. The expected final-plan result is exit 0 with zero holds, achieved through the actual acceptance records. Committed-source evidence is required to be available with pinned revision equal to observed revision, verified blob identities and no missing mandatory source.

The exploration prototype remains unchanged at tree `67eaa14495d1d5ad8f9ee50915dfbc734ea204d0`; the independent 156/156 exploration evidence is reused, not re-executed. It remains an exploration artifact and is not product implementation, RV-04 evidence or installed-R1 acceptance.

Remaining obligations include: physical schema/store/migration; per-field evidence storage/indexing and UI; authority and writer enforcement; actual independent backup target and verified restore; recovery/promotion execution; Windows installation; provider entitlement, route, disclosure and cost; genuine authorized AI and synthetic response evidence; production V1 validator and executable Domain validation; all six complete-R1 release gates; and owner real-use approval. No production validator exists.

**V1-P11 clarification:** optional calibration-reference slot validity does not supersede the cf01 overlap-unknown review. A binding may validly omit `calibration_refs`; that absence says nothing about calibration validity, necessity or use, and the cf01 `11:30` boundary remains `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`.

## 8. Stop state

All six complete-R1 release gates remain unpassed. This record does not authorize product implementation, actual research data, provider activation, spending, installation, migration, independent backup execution, DCO activation or R1 release. Original coordination and task branches remain unchanged. The final main HEAD after publication is reported separately.
