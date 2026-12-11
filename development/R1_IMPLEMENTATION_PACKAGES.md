# R1 implementation packages WP01–WP06 — candidate (DS-12-P01)

Status: **planning candidate. No task is registered, claimed or dispatched by this document.** Package IDs are proposals for the coordinator; registration, claims, owners and baselines follow `governance/WORKFLOW.md` after owner decision O-6 (`architecture/DS12_R1_ENGINEERING_PLAN.md` §12). Every package is synthetic-only: no real data, provider call, spending or dependency installation unless a separate owner approval names it (O-1 for the provider route, O-2 for any dependency).

References: physical schema and transactions in `architecture/DS12_PHYSICAL_STORE_CONTRACT.md` (cited as **SC §n**); stack in `architecture/DS12_TECHNOLOGY_DECISION.md` (**TD**); schedule, gates and AI path in `architecture/DS12_R1_ENGINEERING_PLAN.md` (**EP §n**).

## 0. Common rules for all packages

- **Product tree:** new top-level `product/` (Python package `product/prims/`, tests `product/tests/`, fixtures `product/fixtures/`, packaging `product/packaging/`). `experiments/ds12/` stays frozen evidence; code is ported by copy with its tests, never imported from there. Governance `scripts/` and `tests/` are untouched.
- **Single owner of schema, migrations and common service interfaces: WP01.** Only WP01 writes DDL, migration scripts, `product/prims/core/`, `product/prims/store/`, the service facade and the shared test support. Other packages file change requests to WP01; WP01 applies them as a reviewed revision and re-pins the interface.
- **No overlapping writers.** Each path below has exactly one package. A package that needs a change outside its paths stops and requests it.
- **Pinned interface:** the WP01 day-1 interface freeze (I-1) consists of the schema v1 DDL, `service/facade.py` with every command from the projection §2 command list as a typed signature (unimplemented bodies raise a typed `NotImplementedYet`), result/error types and the DS-10 error namespace, and `product/tests/support/` builders. Later packages pin the exact commit of I-1 (and of I-2, the post-slice re-pin).
- **Evidence per package:** exact commit, commands, pass/fail/not run counts, environment class (sanitized), measured numbers with method, known gaps; implementer claims separate from independent results.
- **Publication:** synthetic fixtures only; no local paths, machine inventory, account identifiers, keys or quota telemetry in code, tests, logs or evidence.
- **Stop criteria common to all:** scoped acceptance met; or a P0, a contract contradiction, a needed out-of-scope path, an unapproved dependency or network effect, or a third failed revision of a critical package (reassess approach per WORKFLOW).

## 1. Package table

| Package | Proposed task ID | Risk tier | Independent review | Effort (working days) [A] | Uncertainty |
|---|---|---|---|---|---|
| WP01 Foundation, store and common service | R1-I01 | **Critical** (data integrity, permissions, migrations) | required, design + implementation | 1.5–3 | medium: schema breadth |
| WP02 Stream and AI proposal | R1-I02 | **Critical** (external transmission, untrusted input) | required | 1.5–3 (+ owner route lead time) | high: route availability (O-1), PIN-01 |
| WP03 Review, admission and authority | R1-I03 | **Critical** (data integrity, permissions) | required | 1.5–2.5 | medium: interval algebra D-03 |
| WP04 Representative scientific, file and evidence workflow | R1-I04 | **Critical** for file effects and paths; standard for catalog definitions | required for `files/` | 2–4 | high: Windows path/file behaviour |
| WP05 Backup, recovery, export and migration | R1-I05 | **Critical** (restore, migration) | required | 2–3.5 | medium-high: independent destination (O-4) |
| WP06 Desktop and installed Windows delivery | R1-I06 | Standard (UI), critical for the installed gate runs' evidence | required for gate evidence | 2–4 | high: Tk IME/DPI (UI-T1..T3), clean environment (O-5) |

Sum of serial critical path [A]: about 7–12 working days including reviews (EP §5.4). Parallel capacity assumes up to three concurrent implementers after I-1 and at least one independent reviewer available within a day.

## 2. WP01 — Foundation, store and common service (R1-I01)

- **Purpose:** the one store and service kernel every other package builds on.
- **Allowed paths (single writer):** `product/prims/__init__.py`, `product/prims/core/**` (canonical JSON, digests, IDs, errors, limits, diagnostics, time/quantity value types), `product/prims/store/**` (DDL, triggers, migrations, open/genesis/lock, lineage/designation, authority), `product/prims/service/facade.py`, `product/prims/service/{capture,records,candidates,query}.py`, `product/prims/catalog/engine.py` (catalog loading and attribute validation — not definitions), `product/prims/cli/**`, `product/tests/support/**`, `product/tests/wp01/**`, `product/fixtures/core/**`.
- **Dependencies / pinned interface:** accepted design `9538dd0`; SC §§1–8, 12–13, 15; DS-10 §3 vectors. Produces I-1 (end of day 1) and I-2 (after the 24–48 h slice).
- **Scope:** SC tables for identity, lineage, designation, domain/policy/grant, actor, catalog, record/revision, alias, identifier claim, relation/revision, field evidence, exclusive interval (DDL + rebuild), operation/receipt, source capture, request/attempt/held response (DDL only), proposal/group/approval/admission (DDL only), file-evidence tables (DDL only), incident, projection marker/state, migration, backup catalog; in-transaction `authorize`; T-GEN, T-CAP, T-MAN, T-PROJ; per-domain FTS and bounded candidate lookup; source-linked query; migration framework (staged copy, semantic fingerprint); developer CLI; JSONL diagnostics.
- **Non-goals:** AI transport, review/admission logic, file effects, backup procedure, UI.
- **Tests and evidence:** DS-10 §3.4 vectors and §3.5 fixture digests byte-exact; N-S01..N-S06, N-S15..N-S17 (capture, idempotency, durability, denial); DS-02 C01–C12 / W01–W08 structural cases relevant to the kernel; immutability triggers (update/delete abort); FK/uniqueness negative cases; second-process write refusal; DEV/real store separation (D-02); V-05/V-06 harness and M-01..M-03 baselines; ported B-F02 regressions for capture and denial.
- **Review:** independent critical review of DDL, triggers, `authorize` and transaction boundaries before I-2.
- **Stop / integration:** integrates first. Stop on any SC ambiguity that changes a key or FK (raise to the plan owner).
- **Parallelization:** day 1 alone on DDL; candidates/query and the scale harness can run in parallel with WP02/WP03 after I-1.

## 3. WP02 — Stream and AI proposal (R1-I02)

- **Purpose:** from saved capture to a validated, persisted typed proposal over one approved route, with all unknown/timeout/held paths.
- **Allowed paths:** `product/prims/ai/**` (V1 envelope validator, typed values, context builder, instruction template, transport interface, manual bridge, HTTPS adapter, route registry access, secret access via DPAPI), `product/prims/service/request.py`, `product/tests/wp02/**`, `product/fixtures/ai/**`.
- **Dependencies / pinned interface:** I-1; DS-10 §§1–4, 6, 9–10; DS-09 §§3–4; EP §4; PIN-01 closure (O-7) before freezing multi-revision pins.
- **Scope:** T-REQ, T-DISPATCH, T-INGEST; strict envelope parse and validation; typed-value and attribute validation is the WP01 `catalog/engine.py` validator, shared with manual structured entry so both paths apply one rule set; held responses; attempt state machine; timeout/unknown/no-resend; pending reasons; `dev_fixture` route in DEV stores; bridge export/import files; HTTPS adapter behind an inactive route until O-1.
- **Non-goals:** review UI, admission, provider spending, unattended dispatch, multi-provider routing, RV-05/06.
- **Tests and evidence:** V1-P01..P12 and V1-N01..N28 validation portions; held-vs-rejected; request/context/authority digests recomputed; disclosure recheck at dispatch; crash after `dispatched` → `unknown`; late/duplicate response inert; old-lineage response held before parse; offline/no-route fallback; size/time caps; V-07 secret storage; **L2 RV-04 run** (EP §4.5) only after O-1, recorded without secrets.
- **Review:** independent critical review (external transmission, untrusted input).
- **Stop / integration:** integrates after WP01 I-2 and before WP03's admission tests depend on real proposals. Stop if route evidence (entitlement, cost or disclosure) is missing — do not substitute fixtures for RV-04.
- **Parallelization:** parallel with WP03 and WP04 after I-1.

## 4. WP03 — Review, admission and authority (R1-I03)

- **Purpose:** grouped review and the one-group atomic admission with approvals, generations, receipts and integrity incidents.
- **Allowed paths:** `product/prims/service/{review,admission,receipts,intervals}.py`, `product/tests/wp03/**`, `product/fixtures/review/**`.
- **Dependencies / pinned interface:** I-1/I-2; SC §§7, 9, 11; DS-10 §5 and Scenarios A/B; DS-09 §§6–7; D-03 and PIN-01.
- **Scope:** T-EDIT, T-REJECT, T-REOPEN, T-DEFER, T-APPROVE (with acknowledgments), T-ADMIT; dependency closure and temp-ID resolution; exclusive-interval classification; identifier collision; calibration applicability (computed); receipt generation from rows and receipt-integrity recomputation; incidents; replay semantics; grant revocation effects on approvals.
- **Non-goals:** UI, scientific catalog content, file effects, restore.
- **Tests and evidence:** Scenario A (consume, replay, `ADM_GROUP_ALREADY_ADMITTED`) and B (reject, reopen, new generation); V1-N05, N-S08..N-S14, N-S18..N-S23; edit invalidates all approvals; rejection lock; cf01 → `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, admissible only with `approval_ack`; V1-P11 zero calibration edges valid; D4-N13/N18/N19; kill at each admission stage (EP §7 row 1); receipt link equality with `field_evidence`.
- **Review:** independent critical review, including a reviewer-written negative test set.
- **Stop / integration:** after WP02. Stop if D-03 or PIN-01 is rejected by the contract owner (re-plan the affected check).
- **Parallelization:** starts against fixtures on day 1–2; joins real proposals after WP02.

## 5. WP04 — Representative scientific, file and evidence workflow (R1-I04)

- **Purpose:** the R1 scientific vertical (specimen → attempt → configuration use → observation/dataset → analysis/figure → manuscript evidence) over real file references, without extra copies.
- **Allowed paths:** `product/prims/catalog/definitions/**` (versioned DS-04/05/07 type and relation definition data — content, not DDL), `product/prims/files/**` (roots, bindings, locations, observations, intake preview/commit, checkpoint, effect intents, reconciliation, open/relink), `product/prims/service/files.py`, `product/tests/wp04/**`, `product/fixtures/science/**`, `product/fixtures/files/**` (generated synthetic trees only).
- **Dependencies / pinned interface:** I-1/I-2; SC §§5.1, 6, 7, 10; DS-03 file contracts; DS-04/05/07 minimum contracts; PIN-02/PIN-03 confirmation.
- **Scope:** catalog v1 definitions for the listed kinds; configuration state vs correction; actual-use bindings with stable conflict keys (DDL from WP01, rows via the catalog); datasets with exact/unresolved members; artifact revisions, content evidence, replica assertions; reference-default intake of a 500-member group (U03); managed checkpoint via T-INTENT/T-LINK; locate/open/relink; duplicate detection without deletion.
- **Non-goals:** native format adapters, compute adapters (DS-06), literature (DS-08), automatic organization or moves, deletion.
- **Tests and evidence:** DS-04 Example A and D4-P/N; DS-05 Examples A/A2/C and D5-P/N; DS-07 Example A and D7-P/N; DS-03 ST/FL-T/FI/PV/RI cases relevant to R1; V-04 path matrix; multi-view query of one asset with byte count unchanged (gate 1); M-05 hashing/cancel; crash between finalize and link reconciled.
- **Review:** independent critical review of `files/`; standard review of definitions.
- **Stop / integration:** after WP03 (needs admission for proposals that create scientific records). Stop on any path behaviour that cannot be made safe in R1 (reject the case explicitly rather than weaken gate 3).
- **Parallelization:** catalog definitions and file primitives from day 1–2 in parallel; integration day 4–5.

## 6. WP05 — Backup, recovery, export and migration (R1-I05)

- **Purpose:** gate-4/5 capability: verified independent backup, restore inspection, promotion/handoff, open export, upgrade with rollback.
- **Allowed paths:** `product/prims/recovery/**` (backup, destination layout, restore inspection, semantic verification, promotion, handoff/retirement, export writer, migration staging runner that calls WP01 migrations), `product/prims/service/recovery.py`, `product/tests/wp05/**`, `product/fixtures/recovery/**`.
- **Dependencies / pinned interface:** I-2; SC §§3, 11, 13, 14; DS-11 BRM and LSW; DS-03 PV/RI; O-4 destination.
- **Scope:** T-BACKUP-INTENT and generation protocol; restore inspection with new instance/lineage and approval suspension; full semantic verification; promotion and handoff with retirement; export package (versioned JSON/JSONL + inert HTML/CSV) and verification; v1→v2 fixture migration, rollback before new writes, newer-schema refusal; recovery with network and AI disabled.
- **Non-goals:** scheduled/automatic backup, sync, multi-writer, encryption, purge tooling.
- **Tests and evidence:** DS-11 BR01–BR24 and LW cases relevant to R1; GI03 late response after restore; fault rows in EP §7 (interrupted backup, destination removed, disk full, restore without authority); V-08; M-06; an owner-witnessed restore exercise on the approved destination.
- **Review:** independent critical review.
- **Stop / integration:** after WP04 (backup must cover managed bytes and file evidence). Stop if O-4 is absent: same-volume evidence does not satisfy gate 4.
- **Parallelization:** backup/verify port from day 2; promotion/export/migration day 4–5.

## 7. WP06 — Desktop and installed Windows delivery (R1-I06)

- **Purpose:** the installed, offline, non-admin desktop application and the gate-2/gate-6 runs.
- **Allowed paths:** `product/prims/ui/**` (Tk screens, service worker thread, result queue), `product/prims/app.py` (entry point), `product/packaging/**` (runtime bundle assembly, installer script, launcher, licence inventory), `product/tests/wp06/**`, `product/README.md`.
- **Dependencies / pinned interface:** I-1/I-2 facade only (UI never touches SQL or files directly; static boundary test); TD §§3.3, 5, 6; O-5 environment.
- **Scope:** Stream (capture, pending/held/unknown states), review (groups, acknowledgments, edit/reject/reopen), records/query (source-linked, paged), files (intake preview, locate/relink), system (status, backup/restore inspection, incidents); persistent admission operation IDs; per-user folder install, side-by-side upgrade, uninstall preserving data; licence inventory (V-09); UI fallback decision at the slice checkpoint (UI-T1..T3).
- **Non-goals:** mobile, web UI, multi-window collaboration, PySide6 unless triggered and approved (O-2).
- **Tests and evidence:** V-01 install cases; V-02 a/b/c; static UI-boundary test; disconnected gate-2 run on the installed runtime; M-07/M-08; synthetic paired comparison (M-09, A2-03 rows) for the gate-6 owner session.
- **Review:** standard review for UI; independent review of the installed gate-run records.
- **Stop / integration:** integrates last; the installed run is performed on the integrated candidate only. Stop and raise UI-T1..T3 as soon as observed.
- **Parallelization:** runtime bundle smoke and IME/DPI probe on day 1; screens from day 2 against the facade.

## 8. Integration order and critical path

1. WP01 I-1 (day 1) → slice integration with WP02/WP03 minimal paths → **24–48 h checkpoint** (EP §5.2) → I-2.
2. WP02 → WP03 → WP04 → WP05 integrate in that order onto the integration branch, each after its independent review passes.
3. WP06 integrates last and runs the installed gate evidence on the exact integrated candidate.
4. Owner reviews the release candidate (L3) and separately decides real use (L4).

Critical path: O-6 → WP01 → WP03 → WP04 → WP05 (O-4) → WP06 installed runs (O-5) → independent critical reviews → owner gate 6. Owner decisions O-1, O-4, O-5 and O-7 should be settled by day 2 (EP §5.4 triggers).

## 9. Paths deliberately unassigned

`governance/**`, `tasks/**`, `architecture/**`, `context/**`, `scripts/**`, `tests/**` (governance tests) and `experiments/**` are outside every package. Registry entries, claims and acceptance records are written by the coordinator, not by package implementers.
