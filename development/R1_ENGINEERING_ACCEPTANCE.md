# R1 engineering plan acceptance and implementation registration

Public-safe historical acceptance and implementation-constraint supplement to the reviewed DS-12-P02 plan. This record is not product implementation, release approval, real-data authority or provider activation. The acceptance bookkeeping commit's own SHA is intentionally not embedded; final main is reported after publication.

## 1. Owner authority and exact integrated plan

| Item | Value |
|---|---|
| Owner Engineering Plan Approval | 2026-12-12 JST |
| Previous main | `9acb4c3fe824d5546b9ad707990be79fe8267352` |
| Integrated engineering plan | `402cc5b933bae3e9b18356e88a51f3c4ee0f94e8` |
| Verified integrated tree | `369e435dbb97264051136b10bf1f4aee0daf34ae` |
| Integration method | Non-force fast-forward; three planning commits preserved |
| PIN-01 amendment | `9779309cb0d7e08079db1dfdb7dee1fd1a92721e`, integrated in `402cc5b` |
| Independent UI01 evidence (not merged) | `beccfab5026963b47be5029e774d78d4895f2a5b` |
| Original accepted logical design | `9538dd03c712c257542000ca0a70e083682a7138` |
| Original exploration tree | `67eaa14495d1d5ad8f9ee50915dfbc734ea204d0` |

Owner-approved scope: exact P02 plan integration; limited DS-12 engineering plan acceptance; ADR-0007 core technology and conditional GUI; PIN-01 compatibility; PIN-02/03 mappings; PIN-04 no additional optional structure-group edge in R1; lost restore authority requires a separate setup operation; R02 implementation obligations and UI-CAP-01 mandatory; O-2 bounded PySide6 spike dependencies previously approved; UI01 independent evidence; registration and phased dispatch of WP01–WP06 synthetic implementation tasks.

Excluded: product implementation, real research data, actual provider calls, new expenditure, unapproved dependencies, host/ACL/global configuration changes and release approval. These were not requested again.

## 2. DS-12 and ADR-0007 acceptance

- DS-12 is accepted for the exact limited engineering plan at `402cc5b`, with `reviewed_head = integrated_head = 402cc5b` and approval kind `owner_engineering_plan_acceptance`.
- No earlier DS-12 claim, owner or attempt was fabricated. DS-12 had no historical implementation claim; the acceptance record is attached to the owner-approved plan.
- ADR-0007 is accepted using the exact reviewed decision text in `architecture/DS12_TECHNOLOGY_DECISION.md` §4, with source pinned at `402cc5b`.
- Core technology approved: CPython 3.12; SQLite STRICT/WAL/FULL with foreign keys and serialized writer; UI-independent modular monolith; native-file references and managed-byte boundary; standard-library provider-neutral HTTPS and manual bridge; per-user offline Windows folder installation.
- PySide6 remains a conditional GUI selection. O-2 is closed, but S-UI1 is not fully passed. Tk remains debug, validation and bounded fallback. No formal Qt activation or completed installation is claimed.
- Design acceptance does not complete any of the six R1 release gates.

## 3. PIN-01 compatibility disposition

The original DS-10 historical acceptance at `9538dd0` is unchanged. A supplementary owner-approval item is appended to the DS-10 document, binding the PIN-01 amendment `9779309` and its integrated presence at `402cc5b`.

Disposition: compatible and applicable to the approved synthetic implementation scope.

- One pinned revision is a JSON integer.
- Two or more distinct revisions are a strictly ascending distinct integer list.
- `base` is derived locally from authorized exact pin rows; expansion is exact.
- Invalid forms are refused without repair, reduction, deduplication or reordering.
- No current-revision substitution and no historical-pin CAS.
- V1-P13/N29 apply; the eleven historical fixture digests and four canonical vectors are unchanged.

The supplement does not reopen the accepted design, change accepted fixture values or authorize product code.

## 4. R02 implementation obligations

The reviewed P02 disposition is **PASS WITH SPECIFIC IMPLEMENTATION-TIME OBLIGATIONS**. These are mandatory before the affected interface or package acceptance and are not new release gates.

### DC-02 — before I-1

The group's request identity must be structurally enforced. Group pins reference the exact candidate pairs of their own request. Proposal/group/request consistency is enforced. Approval pins reference the exact approved group revision's pins with full set equality. CS-1 is extended with a same-domain foreign-request negative case, an undisclosed revision, a substituted approval pin and an incomplete approval pin set.

### DC-04 — before I-1

Add `CHECK((operation_kind='capture') = (issuer IS NULL))` and validate the allowed non-capture issuer values. Prove duplicate NULL-issuer admission cannot bypass operation identity. Capture remains issuer-independent under DS-09.

### DC-01 — before WP02 context freeze

Keep capture time and scientific event time separate. Unreliable or suspect capture clocks cannot become trusted relative-time reference values. Do not invent an offset or silently expand the audited disclosure scope. Only the locally established trusted capture-time profile may populate `ctx:source.captured_at`. Unresolved relative time stays unresolved or explicitly unknown. Add CK-2.

### DC-03 — before I-2 recovery freeze

Independently current restore authority is mandatory before protected manifest or content access. Use append-only recovery authority revisions and a crash-safe freshness/revocation protocol. A restore-relevant grant or policy transition cannot leave an older recovery authority record silently usable after an interrupted update. Pending, stale, conflicting or unknown freshness holds the affected protected operation. An inactive or unreadable primary does not automatically authorize fallback. Use a minimally disclosed and independently authorized recovery envelope before protected manifest access. Do not expose protected domain identifiers merely to decide authority. Restored grants, checksums and dialogs never confer authority. Extend SR-T with interrupted update, revocation, stale kit, inactive primary and unauthorized-envelope cases. No automatic authority reconstruction.

### IV-T

Distinguish an unknown end from an explicitly ongoing or unbounded interval. Unknown ends use conservative possible ranges. Shared-transition evidence must identify the same actual transition. Preserve cf01 overlap-unknown and V1-P11 calibration-slot semantics.

### LN-T

Retirement is terminal. No new active lineage may reactivate a retired instance in place. A new writable successor requires new instance identity, exact authority and cutoff checks. Preserve newer work.

### CO-1

Persist the client capture operation ID and necessary draft state before submission in a non-authoritative draft journal. A crash after commit but before acknowledgement must replay the same operation rather than duplicate the source.

### UI-CAP-01

Distinguish interactive submitted text from external byte-preserving import. The committed capture is the authority for hashes and anchors. Preserve NBSP and other supported Unicode characters. Document unavoidable editor transformations without falsely claiming byte-preserving external import. External originals bypass lossy editor round trips. Add tests covering CR/CRLF, U+2029, NBSP, combining characters, mixed scientific symbols, paste and exact source-anchor derivation.

## 5. UI01 independent evidence

Pinned at `beccfab5026963b47be5029e774d78d4895f2a5b`; deliberately not merged.

| Evidence class | Result |
|---|---|
| Automated tests | 27 passed, including synthetic IME events |
| DPI | Actual Windows single-monitor 200% condition tested; 100%/150% process emulation is not OS-level verification |
| Scale/responsiveness | 10,000 synthetic rows and background IO measured |
| Installation | Fresh isolated venv, hash-locked local-wheel-only, non-admin installation passed |
| Human Windows IME | **NOT_RUN** |
| Clean-account/network-disabled installation and write-set audit | **NOT_RUN** |
| Licence/component inventory | Unresolved distribution obligations remain |

PySide6 Essentials and shiboken6 6.12.1 are tested dependency evidence, not blanket redistribution approval. No GPL-only component was loaded by the Widgets spike; this does not approve the entire unmodified wheel for distribution. O-2 does not authorize unlimited dependency installation. The 25 UI01 experiment files are not merged.

## 6. Registered implementation packages

All six packages are registered and remain **unaccepted**. DS-12 is an accepted prerequisite. Interface phases and early pure-module work are represented separately from ordinary task dependencies so early fixture-based work is not blanket-blocked.

| Task | Package | Risk | Interface prerequisite | Current lifecycle |
|---|---|---|---|---|
| R1-I01 | Foundation / WP01 | critical | produces I-1 and I-2 | registered, unclaimed |
| R1-I02 | Stream and AI proposal / WP02 | critical | I-1 for integration; early pure validator allowed | registered, early scope claim only |
| R1-I03 | Review and admission / WP03 | critical | I-1 and I-2; early decision rules allowed | registered, unclaimed |
| R1-I04 | Scientific workflow and files / WP04 | critical | I-1 for definitions, I-2 for files | registered, early scope claim only |
| R1-I05 | Backup, recovery, export and migration / WP05 | critical | I-2; early decision/export work allowed | registered, unclaimed |
| R1-I06 | Desktop and Windows delivery / WP06 | standard (critical for installed gate evidence) | I-1 facade; spike/packaging early | registered, unclaimed |

Each task records registration, implementation claim, interface freeze, integration, external activation, installed verification and release acceptance as separate lifecycle states. Registration is not a claim, interface freeze, integration or release acceptance.

## 7. First-wave shared claim authority

`development/R1_IMPLEMENTATION_CLAIMS.json` is the single coordinator-managed shared claim record for the implementation stage, reserved against the verified registration commit (not a future self-referential SHA).

First-wave scopes only:

| Claim | Owner line | Scope |
|---|---|---|
| R1-I01-A01 | Claude Core | Full WP01 ownership, first checkpoint I-1; sole schema/migration/common service-interface writer; DC-02/DC-04 on actual DDL before I-1 freeze |
| R1-I02-A01 | DSH Intelligence | Early pure V1 parsing, canonical fixture consumers and validator tests within WP02 paths; no WP01 canonicalization/catalog-engine duplication, no request/approval schema writes, no provider operation or unfrozen integration |
| R1-I04-A01 | DSH Domain | Early versioned scientific catalog definition drafts and pure synthetic validation fixtures only; no DDL, shared catalog engine, native file effects or I-2-dependent work |

R1-I02 and R1-I04 require an explicit next-stage claim update before full implementation. Other packages remain registered but unclaimed until the coordinator issues scope. Existing UI01 owner testing/spike evidence may continue under O-2; formal WP06 product work requires its own claim. No unattended dispatch; the owner submits execution prompts.

## 8. Verification and remaining holds

Verification is performed at the clean registration commit: governance unittest suite, `context.py validate`, `context.py status`, DS-12 `final_r1_plan`, checks for all six registered tasks, and context builds for DS-12 and all six packages. Required sources and committed-source identities are verified; no mandatory packet source is truncated. The existing GI01 projection-routing test is not weakened.

Remaining holds: provider route O-1; independent backup destination O-4; clean non-admin Windows environment O-5; human Windows IME, clean-account/network-disabled install, write-set audit and final licence inventory for PySide6 activation; owner real-use approval O-9. DS-06/08 remain unaccepted. All six R1 release gates remain unpassed. No product code, real data, provider call, dependency installation or release claim occurred.

## 9. Stop state

The six implementation packages remain unaccepted. UI01 remains independent evidence and is not merged. Original A–E claims, coordination records, frozen branches, DS-00–DS-11 historical acceptances and the original exploration tree remain unchanged. The next step is first-wave synthetic implementation under the recorded claims, not product release.
