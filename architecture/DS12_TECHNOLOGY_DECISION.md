# DS-12 technology decision — ADR-0007 candidate (DS-12-P01)

Status: **candidate recommendation for bounded engineering plan review. Not accepted.** ADR-0007 remains `candidate` in `architecture/decisions/registry.json`; this document does not edit the registry, select a provider, authorize dependency installation, product implementation, real data, spending or release.

Inputs (exact): accepted main `9acb4c3fe824d5546b9ad707990be79fe8267352`; accepted design content `9538dd03c712c257542000ca0a70e083682a7138`; integrated exploration tree `67eaa14495d1d5ad8f9ee50915dfbc734ea204d0` (`experiments/ds12/`; synthetic evidence, not accepted). Source retrieval evidence is recorded in `architecture/DS12_R1_ENGINEERING_PLAN.md` §1. Companion documents: `DS12_PHYSICAL_STORE_CONTRACT.md`, `DS12_R1_ENGINEERING_PLAN.md`, `development/R1_IMPLEMENTATION_PACKAGES.md`.

## 0. Evidence classes used in this document

| Mark | Meaning |
|---|---|
| **[M]** | Measured or executed: in the accepted exploration tree (`experiments/ds12/EVIDENCE.md`, 156/156 tests at `f3524f2`, integrated as tree `67eaa14`) or by a read-only probe in this task (noted). Small timings are not benchmarks. |
| **[S]** | Stated in a pinned design source at `9538dd0` (path and section given). A source-recorded measurement made elsewhere is marked [S] with its own limits. |
| **[A]** | Unverified assumption or general public knowledge not checked in this task. Must not be quoted as evidence. |
| **[V-nn]** | Required validation; IDs defined in §6. Each blocks only the decision or gate it names. |
| **[R]** | Recommendation of this task. |

Read-only probes run in this task on the single development host (no installation, no network): bundled SQLite reports FTS5 and trigram tokenizer support, and one CJK substring `MATCH` over a one-row trigram table returned the expected hit [M, probe only, not a benchmark]; JSON functions are available in the bundled engine [M]; no Qt binding, web-UI toolchain or Python packaging tool is installed in the development environment [M]; the runtime ships a `LICENSE.txt` that lists the PSF licence plus bundled third-party component notices (bzip2, Tcl/Tk and others) [M]. Host inventory beyond these facts is withheld under the publication policy.

## 1. Decision summary [R]

1. **Core runtime:** CPython 3.12, standard library only at runtime, one process, one modular monolith with a single domain service boundary that the UI, CLI, manual entry and the AI path all call (`DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §§1–2 [S]).
2. **Authoritative metadata engine:** SQLite bundled with the pinned runtime, one database per authoritative StoreID, `STRICT` tables, WAL journal, `synchronous=FULL`, foreign keys on, one in-process writer connection serialized through the service, `BEGIN IMMEDIATE` short transactions, OS-level store exclusion on a sidecar lock held for the process lifetime. Physical schema: `DS12_PHYSICAL_STORE_CONTRACT.md`.
3. **Files:** native files referenced in place by default; managed bytes (explicit checkpoint/attachment) in a store-owned directory outside the database, create-exclusive staging and no-replace finalization (`RESILIENCE_IMPLEMENTATION_CONTRACT` A4-01/A4-03 [S]).
4. **Search:** typed indexed lookup for identifiers/aliases plus a derived, rebuildable, **per-domain** SQLite FTS5 trigram index for text; bounded escaped-substring fallback for queries shorter than three code points (DS-09 §5.3 [S]).
5. **UI (primary):** Tk/ttk from the standard library, restricted to service calls, with database and IO work moved off the UI thread to one service worker and a small bounded IO pool.
6. **UI (bounded fallback):** PySide6 Qt Widgets, dynamically linked under LGPLv3, replacing only the UI package, activated only by the named triggers in §5 and only after owner approval of the dependency.
7. **AI transport:** provider-neutral adapter over standard-library HTTPS for one approved route, plus an explicitly labeled manual transport bridge; no vendor SDK, no multi-provider router (`DS10_R1_MINIMUM_CONTRACT` §1 [S]).
8. **Distribution:** per-user, offline, administrator-free folder installation of a pinned relocatable CPython runtime (a build that includes Tcl/Tk and SQLite) plus the PRIMS package and a launcher; side-by-side versioned install directories for rollback; the data root is chosen at first launch and is never inside the install directory or a Git checkout.

Rejected for R1: Tauri/Rust+web, Electron/TypeScript, .NET (Avalonia/WPF) and local-browser-plus-backend (§3.2). Neither is rejected permanently; none is justified for the R1 critical path by evidence available now.

## 2. Why this stack (criteria from A3-04/05, REQ-DEV-008, PROJECT_SCOPE "Open integration")

| Criterion | Evidence | Assessment |
|---|---|---|
| Correctness of the hard parts (capture, proposal validation, review, admission, receipts, backup/restore) | [M] 156/156 tests incl. B-F02 negative sweeps, confinement and real-process CLI smoke; strict parser, typed validators, generic denial and receipt idempotency all expressed as fast deterministic tests | Python/SQLite carried every required negative case without a dependency. Strongest available evidence of any candidate. |
| Contract fit | [S] DS-10 §3.1 canonical profile is `prims.canonical/python-sorted-json/1` ("not RFC 8785 JCS"); any other language must reproduce the vectors byte-exactly | Python is the reference implementation of the frozen digest profile; a different core language would add a cross-language canonicalization risk to the critical path. |
| Transactions and durability | [M] WAL + `synchronous=FULL` + `BEGIN IMMEDIATE` exercised; [M] crash durability **unverified** (EVIDENCE "Limitations") | Engine semantics are adequate for one local writer; power-loss and disk-full behaviour remain [V-03]. |
| Consistent backup | [M] SQLite online backup API, manifest and completion marker, strict restore inspection; same-volume only | Adequate mechanism; independent destination and promotion are new work [V-08]. |
| Writer exclusion | [M] OS byte-range lock on sidecar holds against cooperating processes only | Meets DS11_LOCAL_STORE_WRITER §4 "OS-supported process/store exclusion" for the supported scope; not anti-clone, not distributed fencing (accepted ADR-0008 makes no such claim). |
| Scale of metadata and search | [S] SCIENTIFIC_STORAGE_ALTERNATIVES: Linux probe, 50k rows, typed columns filter median .060 ms, hybrid indexed JSON .062 ms, unindexed JSON 18.6 ms, typed EAV 4.4 ms; "No full revisions/FKs … cold IO, memory … Windows GUI" | Typed columns and indexed hybrid are adequate; unindexed JSON and EAV are not. Windows 10k–500k behaviour is **not measured** [V-05]. |
| Chinese / technical text search | [M] probe: trigram FTS5 matches a CJK substring; [M] exploration uses `LIKE` scans only | Plausible; recall/latency at scale unmeasured [V-06]. |
| Unicode and scientific literals | [M] strict UTF-8 everywhere, surrogate rejection, decimal-string quantities, ±2^53 integer bound | Matches DS-10 §2.3.1 typed encoding. Path Unicode/long path/UNC positive support untested [V-04]. |
| GUI responsiveness | [M] Tk screen works over the service with zero service changes beyond two read-only queries; **all work ran synchronously on the UI thread** | Requires the worker design in §4; responsiveness under load unmeasured [V-02]. |
| Clean offline Windows install | [M] none | Highest-uncertainty item for every candidate; folder install of a relocatable runtime is the least-moving-parts option [V-01]. |
| Licence and distribution | [M] runtime ships PSF licence and bundled component notices; [S] PUBLICATION_POLICY: repository licence is an owner decision | Stdlib-only stack has permissive obligations only (notices). See §3.4. |
| Dependencies actually available | [M] only the uv-managed CPython (with Tcl/Tk) is present; nothing else may be installed under this task | Tk is the only UI that can be built and tested without a dependency decision. |
| Effort for ~7-day target | [M] exploration slice implemented in one bounded session; [S] I12 seven-day target is "not measured capacity" | Reusing the validated language and patterns minimizes critical-path risk. |
| Exit path | [R] data in SQLite (open, documented format) plus versioned JSON/JSONL export; domain core independent of UI; no vendor SDK | Low lock-in: the UI or even the core language can be replaced later behind the export format and the service contract. |

## 3. Option evaluation

### 3.1 Core language and engine

| Option | For | Against | Verdict |
|---|---|---|---|
| **CPython 3.12 + stdlib `sqlite3`** | [M] validated slice; reference implementation of canonical profile; zero runtime dependencies; scientific ecosystem available later without being required | GIL limits CPU parallelism (not a bottleneck for metadata work [A]); packaging needs a relocatable runtime [V-01]; 3.12 security support horizon [A: upstream schedule, to be confirmed when pinning] | **Primary [R]** |
| .NET 8/9 core + SQLite | Strong Windows packaging; typed language | Full rewrite of validated core; byte-exact canonical vectors to re-prove; SDK not present; no measured evidence | Not for R1 |
| Rust core (with Tauri) | Performance, single binary | Full rewrite; toolchain absent; cross-language boundary; effort far beyond 7 days | Not for R1 |
| Other engines (embedded document/graph stores, server DBs) | — | [S] ADR-0006/SCIENTIFIC_STORAGE_ALTERNATIVES recommend typed hybrid relational; ADR-0008 single local writer; server DB violates offline/no-service core | Rejected |

### 3.2 UI toolkit

| Option | For | Against / unknowns | Verdict |
|---|---|---|---|
| **Tk/ttk (stdlib)** | [M] works over the same service; [M] static boundary test proves no DB access from UI; no dependency, no extra licence obligations, smallest install; known Tk Windows behaviour is documented publicly [A] | No virtualized table widget (paged `Treeview` instead); visual polish limited; **CJK IME composition and high-DPI rendering unverified** [V-02]; synchronous UI in exploration | **Primary [R]**, with an early measured decision point |
| PySide6 Qt Widgets | Mature widgets (`QTableView` model/view virtualization, IME, high-DPI, accessibility); [S] A3-04/05 lists it as a plausible first comparison; LGPLv3 permits use in a separately licensed app if dynamically linked with notices and relinkability | New dependency (owner approval required); larger bundle [A]; LGPL obligations to discharge in the bundle; not installed so not measurable now | **Bounded fallback [R]**, UI layer only |
| Tauri (web frontend + Rust) | MIT/Apache framework; system WebView2 [S A3-04/05] | Second language and IPC boundary; WebView2 offline install path; Rust core or Python sidecar ("no default cross-language sidecar", A3-04/05 [S]) | Rejected for R1 |
| Electron (TypeScript) | Rich UI ecosystem | Bundled Chromium footprint, separate runtime, IPC security, notices; core rewrite or sidecar | Rejected for R1 |
| .NET Avalonia/WPF | Native Windows UI (WPF Windows-only) | Core rewrite or interop; SDK absent | Rejected for R1 |
| Local browser + minimal backend | Fast UI iteration with Python core | Local listening port and session security surface; [S] DS11 "no implied network listener or service"; file-picker/native-open integration weaker | Rejected for R1 |

Rationale for not starting with PySide6: the R1 UI is small (Stream, review groups, records/query, files, system/recovery: `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §3 [S]); the service boundary is already proven to keep the UI thin [M]; Tk is the only option that can be exercised without an unapproved dependency decision on the critical path. The cost of being wrong is bounded to the UI package (estimated in the plan as 1–2 developer-days to port, [A], re-estimated after WP06 first screen).

### 3.3 Packaging and clean Windows offline install

| Option | Notes | Verdict |
|---|---|---|
| **Folder install of a pinned relocatable CPython build (incl. Tcl/Tk, SQLite) + PRIMS wheel/source + launcher (`pythonw -X utf8 -B -m prims`) + per-user Start-menu shortcut** | No admin, no network, no freezer; runtime and app versions pinned and hashed; side-by-side install directories give rollback; uninstall never touches the data root | **Primary [R]**; [V-01] |
| Official python.org Windows embeddable package | Does not ship Tcl/Tk [A: documented upstream; confirm in WP06] | Rejected unless Tk support verified |
| Freezers (PyInstaller, Nuitka, cx_Freeze, Briefcase) | Produce exe-style bundles | Add a build dependency and licence review; not needed for personal R1 | Deferred |
| MSI/MSIX installer | Integrates with Windows tooling | Signing and admin/packaging overhead; not required for R1 | Deferred |

Install contract (planning, not implementation): installation writes only under a per-user programs directory; first launch distinguishes create / open known / restore / repair (`DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §7 [S]); the data root is chosen explicitly, verified local, not a sync/network folder where detectable, not inside the install directory or a Git checkout [M: exploration already refuses Git-checkout targets]; updates install side by side, never replace user data, and keep the prior version runnable until the owner removes it.

### 3.4 Licence and distribution obligations

| Component | Licence (as shipped) | Obligation |
|---|---|---|
| CPython runtime | PSF License v2 [M: shipped `LICENSE.txt`] | Retain licence and notices |
| Bundled third-party (Tcl/Tk, bzip2, and others listed in the runtime notices) | Permissive (BSD-style and similar) [M: listed in shipped notices; full per-component list to be captured at pin time, V-09] | Ship the notices with the bundle |
| SQLite | Public domain [A: standard upstream statement] | None |
| PySide6 / Qt (fallback only) | LGPLv3 for the used modules, GPL for some add-on modules [S: A3-04/05 links; A: module-level detail] | Dynamic linking, licence texts, relinkability, no GPL-only modules; verify the exact wheel before adoption [V-09] |
| PRIMS code itself | **No repository licence selected** [M: no licence file at `9acb4c3`; S: PUBLICATION_POLICY] | Owner decision O-3; personal installation does not need it; any third-party distribution of binaries or code reuse terms does |

No GPL component is proposed in the primary stack. The fallback keeps the application licence independent of Qt via LGPL dynamic linking.

### 3.5 Storage, search, Unicode and scientific text

- Typed columns for identity, domain, time, revision, references, security and lifecycle; schema-validated JSON only for catalog-declared domain attributes; no universal EAV/graph/document authority ([S] DS02_CORE_MODEL §3; SCIENTIFIC_STORAGE_ALTERNATIVES; projection §1).
- Original literals are stored byte-exactly (no normalization: [S] DS-10 §2.4 anchors are code-point ranges over the unnormalized text). Search uses a **derived** normalized projection (NFKC + casefold) [R]; the projection never feeds identity or anchors ([S] DS02_IDENTITY "Search normalization is not identity equivalence").
- Quantities are decimal strings with unit, definition and original literal ([S] DS-10 §2.3.1); no float storage of scientific values [R].
- FTS5 trigram: substring semantics suit CJK and technical tokens (λ, µm, sample codes) [A]; index cost and latency at 10k–500k are [V-05]/[V-06]. One FTS table per authorization domain so that matching never computes over another domain's rows ([S] DS11_AUTHORITY_DOMAINS §2, §7.1 "No post-filter of globally computed restricted results").

### 3.6 Background IO and GUI responsiveness [R]

- One **service worker thread** owns the store's single writer connection and executes all service calls in order; the UI submits commands through a bounded queue and receives results through a Tk-polled queue (`after` callback). The UI thread never blocks on SQLite, hashing, copy, backup or the network.
- A **bounded IO pool** (default 2 workers [A, to be measured]) runs hashing, copy/checkpoint, backup transfer and the provider call with cooperative cancellation and deadlines; it never holds a database transaction; each effect follows intent → stage → verify → short admission transaction ([S] A4-01, DS03_PRESERVATION_LIFECYCLE §3).
- Read-only queries for the UI may use a second read connection in WAL mode once [V-02] shows the single worker is a latency bottleneck; until then one connection keeps reasoning simple.
- No startup scan; paged lists (DS-09 page limits [S]); explicit pending/held/unknown states.

### 3.7 Portability and recovery

- The database file, managed-bytes directory and manifests are portable across Windows machines; the live database and its WAL/SHM sidecars are never synced ([S] ADR-0008, DS11_LOCAL_STORE_WRITER §1).
- Backup uses the engine-consistent online backup API into an owned staging directory on an independently authorized destination, plus a destination-side manifest and completion evidence; restore always goes to a separate inspection location first ([S] DS11_BACKUP_RECOVERY_MIGRATION §§4–5).
- Export is versioned JSON/JSONL plus permitted native files and an inert HTML/CSV view; the database schema is not the export API ([S] SCIENTIFIC_STORAGE_ALTERNATIVES; DS03_INTAKE_RECONCILIATION §4).
- Secrets for an approved provider route are stored per user, outside the repository, the store, backups, exports and logs, protected by the Windows per-user data-protection API through `ctypes` [R; A: feasible from stdlib; V-07].

## 4. Proposed ADR-0007 decision text (exact candidate; not accepted)

> **ADR-0007 — Technology selection for R1 (candidate, proposed by DS-12-P01).**
>
> **Decision.** R1 is one local Windows desktop application, a modular monolith on CPython 3.12 using only the standard library at runtime. SQLite, as bundled with the pinned runtime, is the authoritative metadata engine: one database per authoritative StoreID, STRICT typed tables with schema-validated attribute JSON only where the versioned catalog declares it, WAL journaling with full synchronous commits, foreign keys enforced, one in-process writer serialized through the domain service, short transactions, and OS-level store exclusion. Native research files stay in place by reference; managed bytes live outside the database under create-exclusive staging and no-replace finalization. Search is typed indexed lookup plus a derived, rebuildable, per-domain full-text projection. The desktop UI is Tk/ttk and calls only the domain service; database, file, backup and network work runs off the UI thread. The model route is one provider-neutral standard-library HTTPS adapter for a separately approved route, or an explicitly labeled manual transport bridge. Installation is a per-user, offline, administrator-free folder of a pinned relocatable CPython runtime and the PRIMS package, with the data root chosen at first launch outside the installation.
>
> **Bounded fallback.** If named validation shows that Tk cannot provide reliable Chinese input-method entry, legible high-DPI rendering, responsive paged review/query screens, or acceptable owner usability attributable to the toolkit, the UI package alone is replaced by PySide6 Qt Widgets under LGPLv3 dynamic linking, after owner approval of that dependency and licence review of the exact wheel. The domain core, store, packaging approach and contracts do not change.
>
> **Scope.** R1 single-primary-writer local operation, the six R1 gates and the RV-01/RV-04 slices on Windows. Applies to synthetic development immediately upon acceptance and to real use only after the separate gate-6 approvals.
>
> **Exclusions.** No provider, model, price or disclosure is selected or authorized. No database server, network listener, sync engine, graph/vector store, EAV or event-sourcing core, plugin runtime, vendor AI SDK, freezer or MSI installer is adopted. No macOS/Linux/mobile support claim. No repository licence is selected. Multi-writer, RV-05/06, full DS-06/08 and agentic automation remain later decisions.
>
> **Consequences and exit.** The domain core is independent of the UI and of any provider. Data leave through a versioned open export and a documented SQLite file; the UI, the transport or the core language can be replaced later behind the service and export contracts without data conversion.
>
> **Residual risks.** Tk usability ceiling; unmeasured Windows crash/power-loss durability, metadata scale, CJK search recall and installer behaviour; GIL-bound CPU work; runtime security-support horizon; actor identity remains asserted within one OS account (no in-app security boundary). Each is tied to a named validation in the DS-12 plan.

## 5. Fallback triggers and switching rule [R]

Switch the UI to PySide6 only if one of these is observed on the **installed** runtime (not a developer checkout) and recorded with build ID:

| Trigger | Observation that fires it |
|---|---|
| UI-T1 | Chinese text entered through a Windows IME in the note/edit widgets is lost, corrupted or cannot be composed in place (V-02a) |
| UI-T2 | At the owner's display scaling the Stream/review screens are illegible or clipped and Tk scaling cannot fix it (V-02b) |
| UI-T3 | With the service worker in place, review/query pages at the planned page size do not stay interactive during a background backup/hash (V-02c) |
| UI-T4 | Owner gate-6 paired comparison attributes a blocking usability problem to the toolkit rather than to workflow design (V-10) |

Switching requires: owner approval of the dependency (O-2), licence check of the exact wheel (V-09), one UI package rewrite under the same service contract and UI boundary tests, and re-running the WP06 installer and gate-2 tests. No other package changes. Decision point: end of the first 24–48 h slice for UI-T1..T3 (plan §5).

## 6. Required validations

| ID | Validation | Owner package | Blocks |
|---|---|---|---|
| V-01 | Clean, non-admin, offline Windows account: install from the bundle, first launch create/open/restore/repair, install path and data root with spaces and non-ASCII characters, side-by-side upgrade, uninstall leaves data | WP06 | Gate 2; installed R1 |
| V-02 | (a) IME Chinese entry, (b) high-DPI, (c) responsiveness during background IO, measured on installed runtime | WP06 | UI fallback decision |
| V-03 | Process-kill and simulated disk-full/receipt-write failure at each transaction and effect stage; WAL recovery and receipt reconciliation; document power-loss limits as unverified unless tested | WP01/WP05 | Gates 3/4 |
| V-04 | Path semantics: long paths, UNC (reject or support explicitly), junction/reparse, case/Unicode aliases, reserved names, placeholders | WP04 | Gate 3 |
| V-05 | Metadata scale: synthetic 10k/100k/500k objects and relations, warm/cold candidate lookup, DB/WAL size, backup time | WP01 (harness), WP05 (backup) | A3-03 baseline (no fixed threshold) |
| V-06 | Search: CJK/technical recall on synthetic corpus, trigram index size, sub-3-character fallback cost | WP01 | A3-07; gate 1 retrieval |
| V-07 | Secret storage for the approved route outside store/backup/export/logs | WP02 | RV-04 activation |
| V-08 | Independent-destination backup, restore inspection, promotion on a second volume or device approved by the owner | WP05 | Gate 4 |
| V-09 | Exact component and licence inventory of the pinned runtime (and of PySide6 if activated) | WP06 | Distribution |
| V-10 | Owner paired workflow comparison (A2-03) | WP06 + owner | Gate 6 |

## 7. Residual risks [R]

| Risk | Mitigation | Residual |
|---|---|---|
| Tk UX ceiling | Thin UI, early V-02 decision point, bounded fallback | UI rework of 1–2 days if triggered [A] |
| Unverified durability on target hardware | V-03 fault injection; conservative `synchronous=FULL`; receipts and reconciliation | Power-loss on consumer hardware cannot be fully proven; stated explicitly |
| Same-OS-account actor is asserted | One owner principal; domain checks in the service; DEV/real-store separation | No in-app security boundary claim ([S] DS-10 §1, DS-09 §7.4) |
| Runtime support horizon | Pin exact build; upgrade path via side-by-side install and migration tests | Requires a later runtime upgrade task |
| Provider route unavailable | RV-01 raw/pending/manual path stays usable | Assisted R1 held ([S] ADR-0002, A2-04) |
| Packaging surprises on a clean machine | Folder install, no freezer, early WP06 smoke in the 24–48 h slice | Unknown until V-01 runs |

## 8. Not decided here

Provider, model, recipient, price, disclosure scope (owner, separately); repository licence (owner); independent backup target hardware/location (owner); encryption at rest and key custody beyond provider secrets (DS-11 open item, deferred unless a domain requires it before real use); macOS/Linux; mobile capture; multi-device sync.
