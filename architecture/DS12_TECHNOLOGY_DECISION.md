# DS-12 technology decision — ADR-0007 candidate (DS-12-P01, revised DS-12-P02)

Status: **candidate recommendation for final bounded delta confirmation. Not accepted.** ADR-0007 remains `candidate` in `architecture/decisions/registry.json`. This document does not edit the registry and does not select a provider. It does not authorize dependency download or installation, product implementation, real data, spending or release. Nothing was downloaded or installed in DS-12-P01 or DS-12-P02.

Inputs (exact):
- accepted main `9acb4c3fe824d5546b9ad707990be79fe8267352`;
- accepted design content `9538dd03c712c257542000ca0a70e083682a7138`;
- integrated exploration tree `67eaa14495d1d5ad8f9ee50915dfbc734ea204d0` (`experiments/ds12/`; synthetic evidence, not accepted);
- the proposed DS-10 §5.6 amendment (DS-12-P02, not accepted).

Source retrieval evidence is in `architecture/DS12_R1_ENGINEERING_PLAN.md` §1. Companion documents: `DS12_PHYSICAL_STORE_CONTRACT.md`, `DS12_R1_ENGINEERING_PLAN.md`, `development/R1_IMPLEMENTATION_PACKAGES.md`.

**DS-12-P02 changes:**
- The formal R1 UI recommendation moves from Tk/ttk to **PySide6 Qt Widgets**. Activation is conditional on owner dependency approval (O-2) and a bounded spike (§5). Tk/ttk is kept for debug, validation and bounded fallback.
- The dependency principle becomes "smallest appropriate set" rather than "zero dependencies at any cost".
- The AI route prefers the integrated HTTPS adapter, with the manual bridge kept for validation and fallback.
- The ADR text (§4), triggers (§5) and validations (§6) are revised accordingly.

## 0. Evidence classes used in this document

| Mark | Meaning |
|---|---|
| **[M]** | Measured or executed: in the accepted exploration tree (`experiments/ds12/EVIDENCE.md`, 156/156 tests at `f3524f2`, integrated as tree `67eaa14`) or by a read-only probe in DS-12 planning (noted). Small timings are not benchmarks. |
| **[S]** | Stated in a pinned design source at `9538dd0` (path and section given). A source-recorded measurement made elsewhere is marked [S] with its own limits. |
| **[A]** | Unverified assumption or general public knowledge not checked here. Must not be quoted as evidence. |
| **[V-nn]** | Required validation; IDs defined in §6. Each blocks only the decision or gate it names. |
| **[R]** | Recommendation of this task. |

Read-only probes on the single development host (no installation, no network):
- The bundled SQLite reports FTS5 and trigram tokenizer support. One CJK substring `MATCH` over a one-row trigram table returned the expected hit [M, probe only, not a benchmark].
- JSON functions are available in the bundled engine [M].
- No Qt binding, web-UI toolchain or Python packaging tool is installed in the development environment [M].
- The runtime ships a `LICENSE.txt` that lists the PSF licence plus bundled third-party component notices (bzip2, Tcl/Tk and others) [M].
- DS-12-P02 in-memory probes of specific store mechanisms are recorded in the plan §13 [M, mechanism probes only].

Host inventory beyond these facts is withheld under the publication policy.

## 1. Decision summary [R]

1. **Core runtime:** CPython 3.12, one process, one modular monolith with a single domain service boundary. The UI, CLI, manual entry and the AI path all call that boundary (`DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §§1–2 [S]). The domain core, store, canonicalization, validation and AI adapter use only the standard library. The UI package is the only place a third-party runtime dependency is proposed.
2. **Dependency principle:** use the smallest *appropriate* dependency set. A dependency is admitted when it removes a measured or clearly stated product risk that the standard library cannot reasonably cover. Each admitted dependency needs owner approval, an exact pinned version and hash, a licence inventory, offline installability, and containment to one package behind the service boundary. Zero dependencies is not a goal in itself.
3. **Authoritative metadata engine:** SQLite as bundled with the pinned runtime.
   - One database per authoritative StoreID.
   - `STRICT` tables, WAL journal, `synchronous=FULL`, foreign keys on.
   - One in-process writer connection serialized through the service; `BEGIN IMMEDIATE` short transactions.
   - OS-level store exclusion on a sidecar lock held for the process lifetime.

   Physical schema: `DS12_PHYSICAL_STORE_CONTRACT.md`.
4. **Files:** native files are referenced in place by default. Managed bytes (explicit checkpoint or attachment) live in a store-owned directory outside the database, with create-exclusive staging and no-replace finalization (`RESILIENCE_IMPLEMENTATION_CONTRACT` A4-01/A4-03 [S]).
5. **Search:** typed indexed lookup for identifiers and aliases, plus a derived, rebuildable, **per-domain** SQLite FTS5 trigram index for text. Queries shorter than three code points use a bounded escaped-substring fallback (DS-09 §5.3 [S]).
6. **UI (formal R1, conditional):** PySide6 Qt Widgets, dynamically linked under LGPLv3, restricted to service calls. It uses model/view tables for long lists. Database and IO work runs off the UI thread. Activation requires owner approval of the dependency (O-2) and a passing bounded spike S-UI1 (§5) **before** extensive WP06 screen work.
7. **UI (debug, validation, bounded fallback):** Tk/ttk from the standard library over the same service.
   - It serves developer and validation screens, and the gate checks that must run on the bare runtime.
   - It is the R1 UI if O-2 is withheld or S-UI1 fails, within the limits recorded by S-UI1 and V-10.
8. **AI transport:** one provider-neutral interface with two implementations, both with no vendor SDK and no multi-provider router (`DS10_R1_MINIMUM_CONTRACT` §1 [S]).
   - The **integrated standard-library HTTPS adapter** is the preferred daily route once a route is approved.
   - The explicitly labeled **manual transport bridge** is kept for genuine synthetic validation and as fallback.
9. **Distribution:** per-user, offline, administrator-free folder installation.
   - Contents: a pinned relocatable CPython runtime (a build that includes Tcl/Tk and SQLite), the PRIMS package, a launcher and, when activated, hash-pinned PySide6 wheels installed offline into the application's private package directory.
   - Side-by-side versioned install directories allow rollback.
   - The data root is chosen at first launch and is never inside the install directory or a Git checkout.

Rejected for R1: Tauri/Rust+web, Electron/TypeScript, .NET (Avalonia/WPF) and local-browser-plus-backend (§3.2). None is rejected permanently; none is justified for the R1 critical path by the evidence available now.

## 2. Why this stack (criteria from A3-04/05, REQ-DEV-008, PROJECT_SCOPE "Open integration")

| Criterion | Evidence | Assessment |
|---|---|---|
| Correctness of the hard parts (capture, proposal validation, review, admission, receipts, backup/restore) | [M] 156/156 tests, including B-F02 negative sweeps, confinement and a real-process CLI smoke test. The strict parser, typed validators, generic denial and receipt idempotency are all fast deterministic tests. | Python and SQLite carried every required negative case without a dependency. This is the strongest available evidence of any candidate. |
| Contract fit | [S] DS-10 §3.1: the canonical profile is `prims.canonical/python-sorted-json/1` ("not RFC 8785 JCS"); any other language must reproduce the vectors byte-exactly | Python is the reference implementation of the frozen digest profile. A different core language would add a cross-language canonicalization risk to the critical path. |
| Relational integrity | [M] DS-12-P02 probes: deferred composite FKs, domain-consistent keys, catalog membership, trigger-enforced lifecycle (plan §13) | The bundled engine expresses the required integrity rules. The whole schema is not yet executed. |
| Transactions and durability | [M] WAL + `synchronous=FULL` + `BEGIN IMMEDIATE` exercised. [M] Crash durability is **unverified** (EVIDENCE "Limitations"). | Engine semantics are adequate for one local writer. Power-loss and disk-full behaviour remain open under [V-03]. |
| Consistent backup | [M] SQLite online backup API, manifest and completion marker, strict restore inspection; same-volume only | The mechanism is adequate. An independent destination and promotion are new work [V-08]. |
| Writer exclusion | [M] An OS byte-range lock on the sidecar holds against cooperating processes only. | Meets DS11_LOCAL_STORE_WRITER §4 "OS-supported process/store exclusion" for the supported scope. It is not anti-clone protection and not distributed fencing; accepted ADR-0008 makes no such claim. |
| Scale of metadata and search | [S] SCIENTIFIC_STORAGE_ALTERNATIVES Linux probe at 50k rows: typed-column filter median 0.060 ms, hybrid indexed JSON 0.062 ms, unindexed JSON 18.6 ms, typed EAV 4.4 ms. The source notes "No full revisions/FKs … cold IO, memory … Windows GUI". | Typed columns and the indexed hybrid are adequate; unindexed JSON and EAV are not. Windows behaviour at 10k–500k is **not measured** [V-05]. |
| Chinese and technical text search | [M] Probe: trigram FTS5 matches a CJK substring. [M] The exploration uses `LIKE` scans only. | Plausible; recall and latency at scale are unmeasured [V-06]. |
| GUI quality for daily scientific use | [M] The Tk screen works over the service, and a static boundary test proves no DB access from the UI. **All work ran synchronously on the UI thread.** [M] No Qt binding is available to measure. [A] Qt Widgets offers model/view virtualization, native IME integration, per-monitor high-DPI scaling and accessibility support. | Daily review and query work over thousands of rows, with Chinese input, favours Qt Widgets. The claim must be proven by S-UI1 before screen work, not assumed. |
| Clean offline Windows install | [M] none | This is the highest-uncertainty item for every candidate. Folder install is the least-moving-parts option. Adding PySide6 enlarges the bundle and must be shown to install offline without administrator rights [V-01, S-UI1d]. |
| Licence and distribution | [M] The runtime ships the PSF licence and bundled component notices. [S] PUBLICATION_POLICY: the repository licence is an owner decision. [A] PySide6/Shiboken6 are LGPLv3 for the core modules. | Obligations are known in kind. The exact wheel inventory is part of S-UI1e and V-09. |
| Effort for the ~7-day objective | [S] The I12 seven-day figure is an objective, "not measured capacity" | Reusing the validated language and patterns minimizes critical-path risk. The UI spike is bounded and runs early. |
| Exit path | [R] Data in SQLite (an open, documented format) plus versioned JSON/JSONL export; domain core independent of the UI; no vendor SDK | Low lock-in. The UI toolkit, the transport or the core language can be replaced later behind the export format and the service contract. |

## 3. Option evaluation

### 3.1 Core language and engine

| Option | For | Against | Verdict |
|---|---|---|---|
| **CPython 3.12 + stdlib `sqlite3`** | [M] Validated slice. Reference implementation of the canonical profile. No core runtime dependency. The scientific ecosystem is available later without being required. | The GIL limits CPU parallelism (not a bottleneck for metadata work [A]). Packaging needs a relocatable runtime [V-01]. The 3.12 security support horizon must be confirmed when pinning [A: upstream schedule]. | **Primary [R]** |
| .NET 8/9 core + SQLite | Strong Windows packaging; typed language | Full rewrite of the validated core; byte-exact canonical vectors to re-prove; no measured evidence | Not for R1 |
| Rust core (with Tauri) | Performance; single binary | Full rewrite; cross-language boundary; effort far beyond the objective | Not for R1 |
| Other engines (embedded document/graph stores, server DBs) | — | [S] ADR-0006 and SCIENTIFIC_STORAGE_ALTERNATIVES recommend typed hybrid relational. ADR-0008 sets a single local writer. A server DB violates the offline, no-service core. | Rejected |

### 3.2 UI toolkit

| Option | For | Against / unknowns | Verdict |
|---|---|---|---|
| **PySide6 Qt Widgets** | `QTableView`/`QAbstractTableModel` virtualization for long review/query/file lists [A]; platform IME and high-DPI support [A]; accessibility; mature widgets. [S] A3-04/05 lists it as a plausible first comparison. LGPLv3 permits use in a separately licensed application when dynamically linked with notices and relinkability [A]. Python binding, so the same language and service boundary. | New dependency (owner approval O-2). Larger bundle [A]. LGPL obligations to discharge. Wheel availability for the pinned runtime is to be confirmed [A]. Not installed, so not measurable now. | **Formal R1 UI [R]**, conditional on O-2 and S-UI1 |
| **Tk/ttk (stdlib)** | [M] Works over the same service. [M] The static boundary test proves no DB access from the UI. No dependency, smallest install. | No virtualized table widget (paged `Treeview` instead). Limited visual polish. CJK IME composition and high-DPI rendering unverified. Synchronous UI in the exploration. | **Debug, validation and bounded fallback [R]** |
| Tauri (web frontend + Rust) | MIT/Apache framework; system WebView2 [S A3-04/05] | Second language and IPC boundary; WebView2 offline install path; Rust core or a Python sidecar ("no default cross-language sidecar", A3-04/05 [S]) | Rejected for R1 |
| Electron (TypeScript) | Rich UI ecosystem | Bundled Chromium footprint, separate runtime, IPC security, notices; core rewrite or sidecar | Rejected for R1 |
| .NET Avalonia/WPF | Native Windows UI (WPF is Windows-only) | Core rewrite or interop | Rejected for R1 |
| Local browser + minimal backend | Fast UI iteration with a Python core | Local listening port and session security surface; [S] DS11 "no implied network listener or service"; weaker native file-picker and file-open integration | Rejected for R1 |

**Rationale for the P02 change.** The R1 UI is small in number of screens (Stream, review groups, records/query, files, system/recovery: `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §3 [S]). It is used daily for reviewing and searching, with Chinese text and scientific symbols, on high-DPI displays. Those are exactly the areas where Tk is weakest and unverified.

The service boundary already keeps the UI thin [M], so adopting Qt Widgets does not touch the domain core. It costs one dependency in one package. Deciding early, before extensive WP06 screen work, avoids building the screens twice.

### 3.3 Packaging and clean Windows offline install

| Option | Notes | Verdict |
|---|---|---|
| **Folder install of a pinned relocatable CPython build (incl. Tcl/Tk, SQLite) + PRIMS package + (when activated) hash-pinned PySide6 wheels installed offline into a private package directory + launcher (`pythonw -X utf8 -B -m prims`) + per-user Start-menu shortcut** | No admin, no network at install, no freezer. Runtime, wheels and app versions are pinned and hashed. Side-by-side install directories give rollback. Uninstall never touches the data root. | **Primary [R]**; [V-01], S-UI1d |
| Official python.org Windows embeddable package | Does not ship Tcl/Tk [A: documented upstream; confirm in WP06] | Rejected: Tk is still needed for debug and fallback |
| Freezers (PyInstaller, Nuitka, cx_Freeze, Briefcase) | Produce exe-style bundles; add a build dependency and licence review; not needed for personal R1 | Deferred |
| MSI/MSIX installer | Integrates with Windows tooling; signing and admin/packaging overhead; not required for R1 | Deferred |

**Install contract** (planning, not implementation):
- Installation writes only under a per-user programs directory.
- First launch distinguishes create / open known / restore / repair (`DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §7 [S]).
- The data root is chosen explicitly and verified local. It must not be a sync or network folder where that is detectable, and must not be inside the install directory or a Git checkout [M: the exploration already refuses Git-checkout targets].
- Updates install side by side, never replace user data, and keep the prior version runnable until the owner removes it.
- Wheels are fetched once by an owner-approved build step (not in P02) and verified by hash. They are never fetched at install or run time.

### 3.4 Licence and distribution obligations

| Component | Licence (as shipped) | Obligation |
|---|---|---|
| CPython runtime | PSF License v2 [M: shipped `LICENSE.txt`] | Retain licence and notices |
| Bundled third-party components (Tcl/Tk, bzip2 and others listed in the runtime notices) | Permissive (BSD-style and similar) [M: listed in shipped notices; full per-component list captured at pin time, V-09] | Ship the notices with the bundle |
| SQLite | Public domain [A: standard upstream statement] | None |
| PySide6, Shiboken6 and the Qt libraries they ship (UI, when activated) | LGPLv3 for the modules R1 would use; some Qt add-on modules are GPL or commercial-only [S: A3-04/05 links; A: module-level detail] | Dynamic linking; ship licence texts and notices; allow replacement of the LGPL libraries (relinkability); use no GPL-only module; inventory the exact wheels and bundled Qt components before adoption [S-UI1e, V-09] |
| PRIMS code itself | **No repository licence selected** [M: no licence file at `9acb4c3`; S: PUBLICATION_POLICY] | Owner decision O-3. Personal installation does not need it; distributing binaries to third parties or setting code-reuse terms does. |

No GPL component is proposed. The application licence stays independent of Qt through LGPL dynamic linking.

### 3.5 Storage, search, Unicode and scientific text

- Typed columns hold identity, domain, time, revision, references, security and lifecycle. Schema-validated JSON is used only for catalog-declared domain attributes. There is no universal EAV, graph or document authority ([S] DS02_CORE_MODEL §3; SCIENTIFIC_STORAGE_ALTERNATIVES; projection §1).
- Original literals are stored byte-exactly, with no normalization ([S] DS-10 §2.4: anchors are code-point ranges over the unnormalized text).
  - Search uses a **derived** normalized projection (NFKC + casefold) [R].
  - The projection never feeds identity or anchors ([S] DS02_IDENTITY "Search normalization is not identity equivalence").
- Quantities are decimal strings with unit, definition and original literal ([S] DS-10 §2.3.1). Scientific values are never stored as floats [R].
- FTS5 trigram: substring semantics suit CJK and technical tokens (λ, µm, sample codes) [A]. Index cost and latency at 10k–500k are covered by [V-05]/[V-06].
- There is one FTS table per authorization domain, so matching never computes over another domain's rows ([S] DS11_AUTHORITY_DOMAINS §2, §7.1 "No post-filter of globally computed restricted results").

### 3.6 Background IO and GUI responsiveness [R]

- One **service worker thread** owns the store's single writer connection and executes all service calls in order.
  - The UI submits commands through a bounded queue and receives results on the UI thread: Qt queued signal connections, or a Tk-polled queue for the debug/fallback UI.
  - The UI thread never blocks on SQLite, hashing, copy, backup or the network.
- A **bounded IO pool** (default 2 workers [A, to be measured]) runs hashing, copy/checkpoint, backup transfer and the provider call, with cooperative cancellation and deadlines.
  - It never holds a database transaction.
  - Each effect follows intent → stage → verify → short admission transaction ([S] A4-01, DS03_PRESERVATION_LIFECYCLE §3).
- Long lists use a model over paged service queries (`QAbstractTableModel` with fetch-more in Qt; paged `Treeview` in Tk). The UI never loads an unbounded result.
- Read-only UI queries may use a second WAL read connection once [V-02] shows the single worker is a latency bottleneck. Until then, one connection keeps reasoning simple.
- No startup scan; paged lists (DS-09 page limits [S]); explicit pending, held and unknown states.

### 3.7 Portability and recovery

- The database file, managed-bytes directory and manifests are portable across Windows machines. The live database and its WAL/SHM sidecars are never synced ([S] ADR-0008, DS11_LOCAL_STORE_WRITER §1).
- Backup uses the engine-consistent online backup API into an owned staging directory on an independently authorized destination, plus a destination-side manifest and completion evidence. Restore always goes to a separate inspection location first; promotion goes only through a recovery candidate ([S] DS11_BACKUP_RECOVERY_MIGRATION §§4–5; store contract §§3.2, 14).
- Export is versioned JSON/JSONL plus permitted native files and an inert HTML/CSV view. The database schema is not the export API ([S] SCIENTIFIC_STORAGE_ALTERNATIVES; DS03_INTAKE_RECONCILIATION §4).
- Secrets for an approved provider route are stored per user, outside the repository, the store, backups, exports and logs. They are protected by the Windows per-user data-protection API through `ctypes` [R; A: feasible from the stdlib; V-07].

## 4. Proposed ADR-0007 decision text (exact candidate; not accepted)

> **ADR-0007 — Technology selection for R1 (candidate, proposed by DS-12-P01, revised by DS-12-P02).**
>
> **Decision.** R1 is one local Windows desktop application, built as a modular monolith on CPython 3.12. The domain core, store, canonicalization, validation and AI transport use only the standard library. The project admits the smallest appropriate set of further dependencies, each owner-approved, pinned, hash-verified, licence-inventoried, offline-installable and confined to one package.
>
> SQLite, as bundled with the pinned runtime, is the authoritative metadata engine:
> - one database per authoritative StoreID;
> - STRICT typed tables, with schema-validated attribute JSON only where the versioned catalog declares it;
> - WAL journaling with full synchronous commits and foreign keys enforced;
> - one in-process writer serialized through the domain service, short transactions, and OS-level store exclusion.
>
> Native research files stay in place by reference. Managed bytes live outside the database under create-exclusive staging and no-replace finalization. Search is typed indexed lookup plus a derived, rebuildable, per-domain full-text projection.
>
> The formal R1 desktop UI is PySide6 Qt Widgets under LGPLv3 dynamic linking. It calls only the domain service, and database, file, backup and network work runs off the UI thread. This UI is activated only after owner approval of the dependency and a bounded spike on the target platform. The spike must show Chinese input-method entry, high-DPI rendering, a responsive model/view table of about ten thousand rows, offline administrator-free installation, and a pinned wheel, component and licence inventory. Tk/ttk from the standard library serves debug and validation screens. It is also the bounded fallback UI if the dependency is not approved or the spike fails.
>
> The model route is one provider-neutral interface. Its preferred implementation is an integrated standard-library HTTPS adapter for a separately approved route. An explicitly labeled manual transport bridge serves synthetic validation and fallback.
>
> Installation is a per-user, offline, administrator-free folder containing a pinned relocatable CPython runtime, the PRIMS package and any approved pinned wheels. The data root is chosen at first launch, outside the installation.
>
> **Scope.** R1 single-primary-writer local operation, the six R1 gates and the RV-01/RV-04 slices on Windows. Applies to synthetic development immediately upon acceptance, and to real use only after the separate gate-6 approvals.
>
> **Exclusions.** No provider, model, price or disclosure is selected or authorized. None of the following is adopted: a database server, network listener, sync engine, graph or vector store, EAV or event-sourcing core, plugin runtime, vendor AI SDK, freezer or MSI installer. No macOS, Linux or mobile support is claimed. No repository licence is selected. Multi-writer operation, RV-05/06, full DS-06/08 and agentic automation remain later decisions.
>
> **Consequences and exit.** The domain core is independent of the UI toolkit and of any provider. Data leave through a versioned open export and a documented SQLite file. The UI, the transport or the core language can be replaced later behind the service and export contracts without data conversion.
>
> **Residual risks.**
> - PySide6 bundle size and supply chain; LGPL compliance; Qt and runtime version coupling.
> - The Tk usability ceiling if the fallback is used.
> - Unmeasured Windows crash and power-loss durability, metadata scale, CJK search recall and installer behaviour.
> - GIL-bound CPU work; the runtime security-support horizon.
> - Actor identity remains asserted within one OS account; there is no in-app security boundary.
>
> Each is tied to a named validation in the DS-12 plan.

## 5. UI spike S-UI1, activation rule and fallback [R]

**Purpose:** decide the formal R1 UI before extensive WP06 screen work, on evidence rather than assumption.

**Preconditions:**
- Owner approval O-2 to obtain and evaluate the exact PySide6 wheels for the pinned runtime. P02 performs no download or install.
- A synthetic data generator from WP01 (no real data).

**Bound:** one throwaway prototype window over the real service interface (I-1) or a stub of it. At most about 1 developer-day of active effort [A]. Its code is not product code unless re-reviewed in WP06.

| ID | Check (recorded with build ID, display scale and evidence) | Pass criterion |
|---|---|---|
| S-UI1a | Chinese entry through a Windows IME in note and edit fields: composition in place, candidate selection, mixed CJK/Latin/µ/λ, paste | No lost, duplicated or corrupted characters; stored text equals typed text byte-for-byte |
| S-UI1b | High DPI at the owner's display scaling and at 100 %/150 %/200 %, including a move between monitors if available | Text and controls legible, unclipped, no blurry bitmap scaling of text |
| S-UI1c | A `QTableView` over a paged model of ~10,000 synthetic review/query rows with sort and filter, while a background hash/backup runs on the IO pool | Scrolling and selection stay interactive. Max UI-thread stall and median page-fetch latency are recorded (baseline, no fixed threshold, A3-03). |
| S-UI1d | Offline, administrator-free install of runtime + wheels + prototype into a per-user folder on a clean Windows account with network disabled; launch; uninstall | Succeeds without admin or network; no writes outside the install folder and the chosen data root |
| S-UI1e | Pinned inventory: exact wheel names, versions and hashes; bundled Qt libraries and plugins; licence texts; confirmation that no GPL-only module is used; bundle size | Complete inventory recorded; LGPL obligations listed with how each is met |

**Activation rule.**
- PySide6 becomes the formal R1 UI only when O-2 is approved **and** S-UI1a–e pass.
- The decision is recorded in WP06's evidence before WP06 builds more than the first screen.
- If O-2 is withheld, or any of S-UI1a/b/d/e fails, Tk/ttk remains the R1 UI. The failure is recorded, and the Tk UI must itself pass the same a–d checks (V-02). Owner usability (V-10) then decides whether R1 ships with Tk or waits for a remedy.
- An S-UI1c failure first triggers a model or worker fix; it is not, by itself, a toolkit verdict.
- In every case the domain core, store, packaging approach and contracts are unchanged. Only the UI package differs.

**Tk/ttk role in any case:** developer and validation screens, gate checks that must run on the bare runtime, and the fallback above. Tk code never becomes a second product UI that must be kept in feature parity.

## 6. Required validations

| ID | Validation | Owner package | Blocks |
|---|---|---|---|
| V-01 | Clean, non-admin, offline Windows account: install from the bundle (including approved wheels); first launch create/open/restore/repair; install path and data root with spaces and non-ASCII characters; side-by-side upgrade; uninstall leaves the data | WP06 | Gate 2; installed R1 |
| V-02 | S-UI1a–d on the selected UI toolkit, measured on the installed runtime | WP06 | Formal UI activation; gate 2 |
| V-03 | Process kill and simulated disk-full/receipt-write failure at each transaction and effect stage; WAL recovery and receipt/operation-state reconciliation; power-loss limits documented as unverified unless tested | WP01/WP05 | Gates 3/4 |
| V-04 | Path semantics: long paths, UNC (rejected or supported explicitly), junction/reparse points, case/Unicode aliases, reserved names, placeholders | WP04 | Gate 3 |
| V-05 | Metadata scale: synthetic 10k/100k/500k objects and relations, warm/cold candidate lookup, DB/WAL size, backup time | WP01 (harness), WP05 (backup) | A3-03 baseline (no fixed threshold) |
| V-06 | Search: CJK/technical recall on a synthetic corpus, trigram index size, cost of the sub-3-character fallback | WP01 | A3-07; gate 1 retrieval |
| V-07 | Secret storage for the approved route outside store, backup, export and logs | WP02 | RV-04 activation |
| V-08 | Independent-destination backup, restore inspection, recovery candidate and promotion on a second volume or device approved by the owner | WP05 | Gate 4 |
| V-09 | Exact component and licence inventory of the pinned runtime and of every approved wheel (S-UI1e) | WP06 | Distribution; formal UI activation |
| V-10 | Owner paired workflow comparison (A2-03) | WP06 + owner | Gate 6 |

## 7. Residual risks [R]

| Risk | Mitigation | Residual |
|---|---|---|
| PySide6 dependency (size, supply chain, LGPL, version coupling) | Owner approval; exact pinned hashes; offline wheel set; S-UI1e inventory; confined to the UI package | Upgrades need a re-run of S-UI1d/e |
| Spike fails or O-2 withheld | Tk/ttk fallback over the same service; V-02 on Tk; owner decision via V-10 | Tk usability ceiling |
| Unverified durability on target hardware | V-03 fault injection; conservative `synchronous=FULL`; receipts, operation states and reconciliation | Power loss on consumer hardware cannot be fully proven; stated explicitly |
| Actor identity asserted within the same OS account | One owner principal; domain checks in the service; DEV/real-store separation; restore authority from outside the restored copy | No in-app security boundary claim ([S] DS-10 §1, DS-09 §7.4) |
| Runtime support horizon | Pin the exact build; upgrade path via side-by-side install and migration tests | Requires a later runtime upgrade task |
| Provider route unavailable | Manual bridge with genuine synthetic validation; the RV-01 raw/pending/manual path stays usable | Assisted R1 held ([S] ADR-0002, A2-04) |
| Packaging surprises on a clean machine | Folder install, no freezer, early S-UI1d and WP06 smoke tests in the 24–48 h slice | Unknown until V-01 runs |

## 8. Not decided here

- Provider, model, recipient, price and disclosure scope (owner, separately).
- Product-provider entitlement and cost (owner O-1; separate from development-model allocation; plan §4).
- Repository licence (owner O-3).
- Independent backup target hardware and location (owner).
- Encryption at rest and key custody beyond provider secrets (DS-11 open item; deferred unless a domain requires it before real use).
- macOS and Linux support; mobile capture; multi-device sync.
