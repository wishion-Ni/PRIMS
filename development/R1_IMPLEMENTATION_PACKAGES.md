# R1 implementation packages WP01–WP06 — candidate (DS-12-P01, revised DS-12-P02)

Status: **planning candidate. No task is registered, claimed or dispatched by this document.** Package IDs are proposals for the coordinator. Registration, claims, owners and baselines follow `governance/WORKFLOW.md` after owner decision O-6 (`architecture/DS12_R1_ENGINEERING_PLAN.md` §12). Every package is synthetic-only. No real data, provider call, spending or dependency installation happens unless a separate owner approval names it: O-1 for the provider route, O-2 for any dependency.

References:
- physical schema, transactions and named test obligations: `architecture/DS12_PHYSICAL_STORE_CONTRACT.md` (cited as **SC §n**);
- stack and UI spike: `architecture/DS12_TECHNOLOGY_DECISION.md` (**TD**);
- schedule, gates, AI path and prerequisite classes: `architecture/DS12_R1_ENGINEERING_PLAN.md` (**EP §n**).

DS-10 §5.6 (`base` encoding, V1-P13/N29) is a **proposed** amendment (EP §1.1). Packages may implement it on synthetic data, but must not freeze multi-revision pin interfaces before O-7.

**DS-12-P02 changes:**
- I-1 is reduced to the minimal kernel plus the capture and proposal/review interfaces. File, recovery and migration interfaces move to I-2.
- WP01 delivers the DS-10 core catalog fixture on day 1.
- Pure modules, WP05 and WP06 may start early.
- Prerequisite classes are separated per package.
- Effort figures are planning assumptions until the slice measures active effort.
- WP02 is adapter-first; WP06 runs the PySide6 spike.
- The store contract's named test obligations are assigned to packages.

## 0. Common rules for all packages

- **Product tree:** new top-level `product/`.
  - Python package `product/prims/`, tests `product/tests/`, fixtures `product/fixtures/`, packaging `product/packaging/`.
  - `experiments/ds12/` stays frozen evidence. Code is ported by copy with its tests, never imported from there.
  - Governance `scripts/` and `tests/` are untouched.
- **Single owner of schema, migrations and shared service interfaces: WP01.**
  - Only WP01 writes DDL, migration scripts, `product/prims/core/`, `product/prims/store/`, the service facade and the shared test support.
  - Other packages file change requests to WP01, which applies them as a reviewed revision and re-pins the interface.
- **No overlapping writers.** Each path below has exactly one package. A package that needs a change outside its paths stops and requests it.
- **Pinned interfaces.** Later packages pin the exact commit of I-1 and I-2.
  - **I-1 (WP01, day 1, minimal):**
    - kernel DDL: store identity, lineage, designation and retirement, domain/policy/grant, actor, catalog and membership, record/revision, relation/revision, actor slot, identifier claim, field evidence, operation anchor, operation/receipt/outcome, source capture, commit log;
    - capture, records, candidates and query service signatures;
    - **proposal/review interfaces** (DDL and typed signatures for request, context, candidate, attempt, held response, proposal, group, pins, review generation, decision, approval, acks, admission);
    - result/error types and the DS-10 error namespace;
    - `product/tests/support/` builders.

    Signatures with unimplemented bodies raise a typed `NotImplementedYet`.
  - **I-2 (WP01, after the 24–48 h slice):**
    - file interfaces (storage roots, bindings, file locations/observations, artifacts, dataset members, managed objects, effect intents);
    - recovery interfaces (backup, restore inspection, recovery candidate, promotion, retirement, handoff, export);
    - migration interfaces (staging runner hooks, rollback decision);
    - the slice's corrections to I-1.
- **DS-10 core catalog fixture early.** On day 1, WP01 commits the actual DS-10 catalog(s) used by the §2.5/§2.8 fixtures as `product/fixtures/core/catalog/`. They must be byte-exact, and their catalog digests must equal the DS-10 table. The V1-P13 vector catalog is also committed and marked "proposed amendment". Every package tests against these, not against private copies.
- **Early pure modules.** Modules with no DDL or I/O dependency may start before I-1 is frozen, in their own package paths:
  - canonical/digest functions (WP01);
  - V1 envelope validator and typed values (WP02);
  - review/ack/interval decision rules (WP03);
  - path classification and catalog definitions (WP04);
  - lineage, rollback and restore-authority decision rules and the export writer (WP05);
  - UI spike S-UI1 (WP06).
- **Prerequisite classes** (EP §5.6). For each package below:
  - **Implementation** = synthetic work on a developer checkout.
  - **Activation** = external effect or new dependency.
  - **Installed verification** = gate run on the installed runtime.

  A missing activation or installed-verification prerequisite never blocks implementation.
- **Evidence per package:**
  - exact commit; commands; pass/fail/not-run counts;
  - environment class (sanitized); measured numbers with method; known gaps;
  - **actual active effort** (implementer and reviewer separately), elapsed time and repair cycles (EP §5.4);
  - implementer claims kept separate from independent results.
- **Publication:** synthetic fixtures only. No local paths, machine inventory, account identifiers, keys or quota telemetry in code, tests, logs or evidence.
- **Stop criteria common to all:** stop when scoped acceptance is met, or on any of:
  - a P0;
  - a contract contradiction;
  - a needed out-of-scope path;
  - an unapproved dependency or network effect;
  - a third failed revision of a critical package (reassess the approach per WORKFLOW).

## 1. Package table

Initial sizing figures are planning assumptions [A]. They are replaced by measured active effort at the 24–48 h slice and are not a forecast (EP §§5.3–5.4).

| Package | Proposed task ID | Risk tier | Independent review | Initial sizing (active developer-days) [A] | Main uncertainty |
|---|---|---|---|---|---|
| WP01 Foundation, store and shared service | R1-I01 | **Critical** (data integrity, permissions, migrations) | required, design + implementation | 1.5–3 | schema breadth |
| WP02 Stream and AI proposal | R1-I02 | **Critical** (external transmission, untrusted input) | required | 1.5–3 | route activation (O-1); DS-10 §5.6 review (O-7) |
| WP03 Review, admission and authority | R1-I03 | **Critical** (data integrity, permissions) | required | 1.5–2.5 | interval rules (D-03 confirmation) |
| WP04 Representative scientific, file and evidence workflow | R1-I04 | **Critical** for file effects and paths; standard for catalog definitions | required for `files/` | 2–4 | Windows path/file behaviour; PIN-02..04 (O-11) |
| WP05 Backup, recovery, export and migration | R1-I05 | **Critical** (restore, migration) | required | 2–3.5 | independent destination (O-4) for evidence only |
| WP06 Desktop and installed Windows delivery | R1-I06 | Standard (UI); critical for the installed gate runs' evidence | required for gate evidence | 2–4 | S-UI1 / O-2; clean environment (O-5) for installed runs |

Parallelism assumes up to three concurrent implementers after I-1, and at least one independent reviewer available within a day; both are re-checked at the slice.

## 2. WP01 — Foundation, store and shared service (R1-I01)

- **Purpose:** the one store and service kernel every other package builds on.
- **Allowed paths (single writer):**
  - `product/prims/__init__.py`;
  - `product/prims/core/**` (canonical JSON, digests, IDs, errors, limits, diagnostics, time/quantity value types);
  - `product/prims/store/**` (DDL, triggers, migrations, open/genesis/lock, lineage/designation/retirement, authority);
  - `product/prims/service/facade.py` and `product/prims/service/{capture,records,candidates,query}.py`;
  - `product/prims/catalog/engine.py` (catalog loading, membership and attribute validation; not definitions);
  - `product/prims/cli/**`;
  - `product/tests/support/**`, `product/tests/wp01/**`, `product/fixtures/core/**`.
- **Dependencies / pinned interface:** accepted design `9538dd0`; DS-10 §5.6 (proposed); SC §§1–8, 12–13, 15; DS-10 §3 vectors. Produces I-1 (day 1) and I-2 (after the slice).
- **Scope:**
  - The SC kernel tables of I-1, then the I-2 tables (DDL only for tables whose logic another package owns).
  - Deferred composite FKs and creation order (SC §§4.1, 5.2); domain-consistent keys (SC §4.3).
  - Operation states and the receipt-completes-operation trigger (SC §8.1); terminal designation trigger (SC §3).
  - In-transaction `authorize`; T-GEN, T-CAP, T-MAN, T-PROJ.
  - Per-domain FTS and bounded candidate lookup; source-linked query.
  - Migration framework (staged copy, semantic fingerprint).
  - Developer CLI; JSONL diagnostics.
- **Non-goals:** AI transport, review/admission logic, file effects, backup procedure, UI.
- **Tests and evidence:**
  - DS-10 §3.4 vectors and §3.5 fixture digests byte-exact; V1-P13/N29 base derivation.
  - N-S01..N-S06 and N-S15..N-S17 (capture, idempotency, durability, denial).
  - DS-02 C01–C12 / W01–W08 structural cases relevant to the kernel.
  - Immutability triggers; FK and uniqueness negatives, including the P02 probe cases (EP §13.1) re-run on the real DDL.
  - **PT-T, EV-T, CK-1, CO-1** (SC §18).
  - Second-process write refusal; DEV/real store separation (D-02).
  - V-05/V-06 harness and M-01..M-03 baselines; ported B-F02 regressions for capture and denial.
- **Prerequisites:**
  - implementation: O-6;
  - activation: none;
  - installed verification: via WP06.
- **Review:** independent critical review of DDL, triggers, `authorize` and transaction boundaries before I-2.
- **Stop / integration:** integrates first. Stop on any SC ambiguity that changes a key or FK, and raise it to the plan owner.
- **Parallelization:** canonical/digest and catalog fixture before the I-1 freeze; candidates/query and the scale harness in parallel with WP02/WP03 after I-1.

## 3. WP02 — Stream and AI proposal (R1-I02)

- **Purpose:** from a saved capture to a validated, persisted typed proposal over one approved route, with all unknown, timeout and held paths.
- **Allowed paths:**
  - `product/prims/ai/**` (V1 envelope validator, typed values, context builder, instruction template, transport interface, **HTTPS adapter**, manual bridge, in-process stub transports, route registry access, secret access via DPAPI);
  - `product/prims/service/request.py`;
  - `product/tests/wp02/**`, `product/fixtures/ai/**`.
- **Dependencies / pinned interface:** I-1; DS-10 §§1–4, 6, 9–10 and proposed §5.6; DS-09 §§3–4; EP §4. Multi-revision pin interfaces are frozen only after O-7.
- **Scope:**
  - T-REQ; T-DISPATCH with authority and context recomputation; T-INGEST.
  - Strict envelope parse and validation. Typed-value and attribute validation is the WP01 `catalog/engine.py` validator, shared with manual structured entry so both paths apply one rule set.
  - Held responses; attempt state machine; timeout, unknown and no-resend; pending reasons.
  - **The HTTPS adapter is developed first**, against in-process stub transports (canned valid, malformed, oversized, slow, failing, late and duplicate responses); no network in any test. It stays behind an unapproved route revision until O-1 and V-07.
  - Manual bridge export/import for synthetic validation and fallback.
  - `dev_fixture` route in DEV stores only.
- **Non-goals:** review UI, admission, provider spending, unattended dispatch, multi-provider routing, RV-05/06.
- **Tests and evidence:**
  - V1-P01..P13 and V1-N01..N29 validation portions; held vs rejected.
  - Request, context and authority digests recomputed.
  - **DA-1, RT-1, CS-1** (SC §18).
  - Crash after `dispatched` → `unknown`; late or duplicate response inert; old-lineage response held before parse.
  - Offline/no-route fallback; size and time caps; V-07 secret storage.
  - **L2 RV-04 run** (EP §4.5) only after O-1, recorded without secrets.
- **Prerequisites:**
  - implementation: I-1;
  - activation: O-1 + V-07 for any approved route and any send;
  - RV-04 evidence: O-1.

  A missing O-1 blocks only activation and RV-04 (EP §4.1).
- **Review:** independent critical review (external transmission, untrusted input).
- **Stop / integration:** integrates after WP01 I-2 and before WP03's admission tests depend on real proposals. Stop RV-04 work if route evidence (entitlement, cost or disclosure) is missing; never substitute fixtures for RV-04.
- **Parallelization:** validator and typed values before I-1; adapter and stubs in parallel with WP03 and WP04 after I-1.

## 4. WP03 — Review, admission and authority (R1-I03)

- **Purpose:** grouped review and the one-group atomic admission, with approvals, acknowledgments, generations, receipts and integrity incidents.
- **Allowed paths:** `product/prims/service/{review,admission,receipts,intervals}.py`, `product/tests/wp03/**`, `product/fixtures/review/**`.
- **Dependencies / pinned interface:** I-1 (proposal/review interfaces), I-2; SC §§7, 9, 11; DS-10 §5 (including proposed §5.6) and Scenarios A/B; DS-09 §§6–7; D-03 confirmation.
- **Scope:**
  - T-EDIT, T-REJECT, T-REOPEN, T-DEFER, T-APPROVE (acks in the approval transaction, `ack_set_digest`), T-ADMIT.
  - Dependency closure and temp-ID resolution.
  - Transition-identity interval classification (SC §7); identifier collision; calibration applicability (computed).
  - Receipt generation from rows and receipt-integrity recomputation; incidents; replay semantics with authority recheck.
  - Effects of grant revocation on approvals; canonical `base` re-derivation at approval and admission.
- **Non-goals:** UI, scientific catalog content, file effects, restore.
- **Tests and evidence:**
  - Scenario A (consume, replay, `ADM_GROUP_ALREADY_ADMITTED`) and Scenario B (reject, reopen, new generation).
  - V1-N05, V1-N29, N-S08..N-S14, N-S18..N-S23.
  - Edit invalidates all approvals; rejection lock.
  - cf01 → `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, admissible only with `approval_ack`; V1-P10 disjoint; V1-P11 zero calibration edges valid.
  - **IV-T, AK-T** (SC §18); D4-N13/N18/N19.
  - Kill at each admission stage (EP §7 row 1); receipt link equality with `field_evidence`.
- **Prerequisites:**
  - implementation: I-1;
  - activation: none;
  - installed verification: via WP06.
- **Review:** independent critical review, including a reviewer-written negative test set.
- **Stop / integration:** after WP02. Stop if the contract owner rejects D-03 or the §5.6 amendment, and re-plan the affected check.
- **Parallelization:** decision rules before I-1; review/admission against fixtures from day 1–2; real proposals after WP02.

## 5. WP04 — Representative scientific, file and evidence workflow (R1-I04)

- **Purpose:** the R1 scientific vertical (specimen → attempt → configuration use → observation/dataset → analysis/figure → manuscript evidence) over real file references, without extra copies.
- **Allowed paths:**
  - `product/prims/catalog/definitions/**` (versioned DS-04/05/07 type and relation definition data: content, not DDL);
  - `product/prims/files/**` (roots, bindings, file locations, observations, intake preview/commit, checkpoint, effect intents, reconciliation, open/relink);
  - `product/prims/service/files.py`;
  - `product/tests/wp04/**`, `product/fixtures/science/**`, `product/fixtures/files/**` (generated synthetic trees only).
- **Dependencies / pinned interface:** I-1 for catalog definitions; I-2 for files; SC §§5.1, 6, 7, 10; DS-03 file contracts; DS-04/05/07 minimum contracts; PIN-02..04 confirmation (O-11) before the interface freeze.
- **Scope:**
  - Catalog v1 definitions for the listed kinds, including `place`.
  - Configuration state vs correction; actual-use bindings with stable conflict keys (DDL from WP01, rows via the catalog).
  - Places, custody state records and optical-path structure groups (SC §10.1).
  - Datasets with exact or unresolved members; artifact revisions, content evidence, replica assertions.
  - Reference-default intake of a 500-member group (U03); managed checkpoint via T-INTENT/T-LINK.
  - Locate/open/relink; duplicate detection without deletion.
- **Non-goals:** native format adapters, compute adapters (DS-06), literature (DS-08), automatic organization or moves, deletion.
- **Tests and evidence:**
  - DS-04 Example A and D4-P/N; DS-05 Examples A/A2/C and D5-P/N; DS-07 Example A and D7-P/N.
  - DS-03 ST/FL-T/FI/PV/RI cases relevant to R1; V-04 path matrix.
  - Multi-view query of one asset with byte count unchanged (gate 1).
  - M-05 hashing/cancel; crash between finalize and link reconciled.
- **Prerequisites:**
  - implementation: I-1 (definitions) and I-2 (files);
  - activation: none;
  - installed verification: via WP06.
- **Review:** independent critical review of `files/`; standard review of definitions.
- **Stop / integration:** after WP03 (proposals that create scientific records need admission). Stop on any path behaviour that cannot be made safe in R1; reject the case explicitly rather than weaken gate 3.
- **Parallelization:** catalog definitions and path classification before I-2; file primitives once I-2 is drafted; integration days 4–5.

## 6. WP05 — Backup, recovery, export and migration (R1-I05)

- **Purpose:** gate-4/5 capability: verified independent backup, restore inspection, recovery candidate, promotion/handoff, open export, and upgrade with rollback.
- **Allowed paths:**
  - `product/prims/recovery/**` (backup, destination layout, restore inspection, recovery candidate, semantic verification, promotion, handoff/retirement, restore-authority check and recovery authority record writer, export writer, migration staging and rollback runner that calls WP01 migrations);
  - `product/prims/service/recovery.py`;
  - `product/tests/wp05/**`, `product/fixtures/recovery/**`.
- **Dependencies / pinned interface:** I-2 (drafts usable before the freeze); SC §§3, 11, 13, 14; DS-11 BRM and LSW; DS-03 PV/RI.
- **Scope:**
  - T-BACKUP-INTENT and the generation protocol.
  - Independent restore authority (SC §14.1).
  - Restore inspection (new instance, `restore_inspection` lineage, `recovery_isolated`, approvals suspended) → recovery candidate → promotion.
  - Handoff with retirement at a verified cutoff.
  - Export package (versioned JSON/JSONL plus inert HTML/CSV) and verification.
  - v1→v2 fixture migration after retirement; rollback only through a new successor lineage without newer work; newer-schema refusal.
  - Recovery with network and AI disabled.
- **Non-goals:** scheduled/automatic backup, sync, multi-writer, encryption, purge tooling.
- **Tests and evidence:**
  - DS-11 BR01–BR24 and LW cases relevant to R1; GI03 late response after restore.
  - **SR-T, LN-T, EX-1, AK-T (restore part)** (SC §18).
  - Fault rows in EP §7: interrupted backup, destination removed, disk full, restore without authority, rollback with newer work.
  - V-08; M-06; an owner-witnessed restore exercise on the approved destination.
- **Prerequisites:**
  - implementation: I-2 drafts. Development uses a temporary second directory as the destination and does **not** wait for O-4.
  - activation and evidence: O-4 for gate-4 evidence; same-volume or temporary-destination runs never satisfy gate 4.
- **Review:** independent critical review.
- **Stop / integration:** after WP04 (backup must cover managed bytes and file evidence).
- **Parallelization:** decision rules and export writer before I-2; backup and restore inspection from day 2 on a temporary destination; candidate/promotion/export/migration days 4–5.

## 7. WP06 — Desktop and installed Windows delivery (R1-I06)

- **Purpose:** the installed, offline, non-admin desktop application and the gate-2/gate-6 runs.
- **Allowed paths:**
  - `product/prims/ui/qt/**` (PySide6 screens, if activated);
  - `product/prims/ui/tk/**` (Tk debug/validation screens and fallback);
  - `product/prims/ui/common/**` (service worker thread, result dispatch, paged models independent of the toolkit);
  - `product/prims/app.py` (entry point);
  - `product/packaging/**` (runtime bundle assembly, pinned wheel list, installer script, launcher, licence inventory);
  - `product/tests/wp06/**`, `product/README.md`;
  - spike S-UI1 under `product/spikes/ui/**`, removed or re-reviewed before integration.
- **Dependencies / pinned interface:** the I-1/I-2 facade only (the UI never touches SQL or files directly; static boundary test); TD §§3.3, 5, 6.
- **Scope:**
  - **Spike S-UI1 first** (TD §5) if O-2 is approved, before extensive screen work; record the UI decision.
  - Screens in the selected toolkit:
    - Stream (capture; pending, held and unknown states);
    - review (groups, acknowledgments, edit/reject/reopen);
    - records/query (source-linked, paged models);
    - files (intake preview, locate/relink);
    - system (status, backup/restore inspection, recovery candidate, incidents).
  - Persistent admission operation IDs.
  - Per-user folder install, side-by-side upgrade, uninstall preserving data; licence inventory (V-09).
- **Non-goals:** mobile, web UI, multi-window collaboration, feature parity between Qt and Tk product screens.
- **Tests and evidence:**
  - S-UI1a–e (or the same checks on Tk); V-01 install cases; V-02.
  - Static UI-boundary test for both toolkits.
  - Disconnected gate-2 run on the installed runtime; M-07/M-08.
  - Synthetic paired comparison (M-09, A2-03 rows) for the gate-6 owner session.
- **Prerequisites:**
  - implementation: I-1. Screens and packaging are developed on a developer machine and do **not** wait for the clean Windows environment.
  - activation: O-2 + S-UI1 for PySide6.
  - installed verification: O-5 clean non-admin Windows environment (V-01, gate 2, L3 runs).
- **Review:** standard review for UI; independent review of the installed gate-run records and of the S-UI1 evidence.
- **Stop / integration:** integrates last; the installed run is performed on the integrated candidate only. Stop and report as soon as an S-UI1 or V-02 check fails.
- **Parallelization:** S-UI1 and packaging on day 1; screens from day 2 against the facade.

## 8. Integration order and critical path

1. WP01 I-1 (day 1, minimal) → slice integration with WP02/WP03 minimal paths → **24–48 h checkpoint** (EP §5.2: effort re-estimate, UI decision) → I-2.
2. WP02 → WP03 → WP04 → WP05 integrate in that order onto the integration branch, each after its independent review passes.
3. WP06 integrates last and runs the installed gate evidence on the exact integrated candidate.
4. The owner reviews the release candidate (L3) and separately decides real use (L4).

Critical path: O-6 → WP01 → WP03 → WP04 → WP05 → WP06 installed runs → independent critical reviews → owner gate 6.

Owner decisions are needed **before the step that depends on them**, not before development starts:
- O-2 before extensive WP06 screen work;
- O-7 before the WP02/WP03 multi-revision freeze;
- O-11 before the WP04 freeze;
- O-1 before route activation and RV-04;
- O-4 before gate-4 evidence;
- O-5 before installed runs (EP §5.6).

## 9. Paths deliberately unassigned

`governance/**`, `tasks/**`, `architecture/**`, `context/**`, `scripts/**`, `tests/**` (governance tests) and `experiments/**` are outside every package. Registry entries, claims and acceptance records are written by the coordinator, not by package implementers.
