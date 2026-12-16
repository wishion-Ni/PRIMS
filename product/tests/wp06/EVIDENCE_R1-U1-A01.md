# Evidence — R1-U1-A01 (Bounded Interactive L1 Research Workspace)

**Status:** **READY FOR OWNER INTERACTIVE ACCEPTANCE — R1-U1-A01.**
**Authority:** R1-U1-A01, DSH Engineering, 2026-12-16 JST.
**Task branch:** `task/R1-U1-A01-workspace`.
**This is a bounded developer-validation workspace, not full HR-01–HR-08 acceptance, a polished production GUI or an MVP release.**

## 1. Identities

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `b1d4e6db112e4bfa0cea868a473db7e0ac7bfc53` (tree `f5c7950a3e4fa7c26ba55980e57e32266e9f4b5c`) |
| Authoritative Claim Blob | `82a9a0378393be6791bc121ae624d6626004ad15` |
| Accepted L1 baseline | `c50c83a10459daac429dce0c1f5d540fd2d1e315` (tree `a916594b5bbffaa3508bea62285dce72dc7fed3f`) |
| Baseline branch | `integration/r1-l1` (preserved; not advanced) |
| Governance-only main merge | `45f94fdc72811b7b7fd19403d6ab4516dfdd3897` (parents `c50c83a`, `b1d4e6d`; tree `c9853ef2cd994ce3d3b90ba9a3e59a98f4a4ebc1`) |
| WP06 implementation | `db8c08f624f26925d4cd572782977720c2a402b1` (tree `1e51c5cb8103826b907c7ba5871fac229a60b0f8`; parent `45f94fd`) |
| Remote integration expected | `c50c83a10459daac429dce0c1f5d540fd2d1e315` (unchanged) |
| Pinned `/7` | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` (tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1`) |
| Frozen interface | `wp01-i1/7` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

The task branch was created from the exact accepted L1 tip after verifying clean worktree and remote refs.
The normal `--no-ff` governance merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
`git diff c50c83a 45f94fd -- product` is empty. No reset, rebase, force, new Project/worktree, main write
or accepted integration/source-branch write was used.

## 2. Authorized scope and changed files

All changes are new WP06 files, README documentation or the one-time governance merge. No accepted
Foundation, store, core, schema, service/facade, WP02, WP03, CLI, fixture, old test, governance or
experimental UI01 file was modified.

Production:

- `product/prims/ui/common/errors.py` — sanitized typed user errors.
- `product/prims/ui/common/scenarios.py` — narrow injected synthetic scenario-driver protocol/descriptor.
- `product/prims/ui/common/feedback.py` — session-only deterministic simulated feedback.
- `product/prims/ui/common/worker.py` — single service worker, queued results, explicit shutdown.
- `product/prims/ui/common/controller.py` — toolkit-neutral asynchronous controller, duplicate prevention,
  stale-result tracing, capture operation identity, snapshot delivery.
- `product/prims/ui/common/service.py` — synchronous public-facade workspace operations.
- `product/prims/ui/tk/app.py` — Tk/ttk Stream, Review and Explore workspace and feedback sub-tab.
- `product/prims/ui/tk/__init__.py`, `product/prims/ui/common/__init__.py` — package exports.
- `product/prims/app.py` — launch entry point receiving a configured controller.
- `product/README.md` — exact launch/reopen instructions, Owner sequence, limitations.

Tests/DEV harness:

- `product/tests/wp06/dev_setup.py` — test-only fresh synthetic store/catalog/candidate initializer.
- `product/tests/wp06/scenario_driver.py` — test-only route/egress/fixture registration and response take.
- `product/tests/wp06/launch_workspace.py` — DEV launcher with external-root metadata/reopen handling.
- `product/tests/wp06/test_workspace_service.py` (7 tests), `test_workspace_controller.py` (3),
  `test_workspace_launcher.py` (1), `test_workspace_boundaries.py` (4), `test_workspace_tk.py` (2).

## 3. Implemented functionality

### Architecture and service worker

- All production application/UI operations go through `WorkspaceController` and the public `PrimsFacade`.
  Production modules contain no SQL, no private store access, no test imports, no route/authority setup
  and no network/provider/AI calls.
- One worker thread owns the synchronous facade/service. Results are queued and applied on the Tk main
  thread by polling; the GUI remains responsive while work runs.
- Explicit worker/service shutdown is implemented and tested. Duplicate submissions per channel are
  refused; explicit supersession marks older results stale and prevents snapshot overwrite. Errors are
  sanitized typed `UserError` values; raw unexpected exception text is not forwarded.
- The test-only scenario driver is injected by the DEV launcher. Route creation, egress grant and
  fixture registration/take exist only under `product/tests/wp06`.

### Stream workspace

- Real multiline Tk editor accepts arbitrary synthetic notes, including mixed Chinese/English/scientific
  text, leading/trailing whitespace, newlines and Unicode.
- Explicit Save calls the actual capture service with a stable capture operation identity. Receipt-backed
  saved status shows source/revision. Multiple notes and intentionally duplicated text are separate
  captures; same-text retry after failure uses the same operation identity and authorized `get_operation`
  lookup before retrying.
- Saved source capture list (recorded order, pages) and actual `search_sources` search with coverage and
  projection-lag display. Exact source revisions are opened through `get_source`.
- Reopening the same external DEV root restores the store and saved sources; launcher metadata is a small
  test-only sidecar for synthetic owner/domain ids, not authoritative/scientific data.
- Unsaved editor text is session-local. The accepted public boundary provides operation lookup and replay,
  not a durable editor-draft journal; no new draft persistence was invented. Capture failure preserves the
  editor text (verified with an oversized note refusal); no blind new operation id is used for same-text
  retry.

### Real Proposal workflow

- The launcher injects one explicitly supported synthetic scenario whose exact note text is the accepted
  `SOURCE_TEXT` from the L1 fixture:
  `Synthetic note: Instrument ALPHA measured Specimen BETA once; the signal looked noisy.`
- Requesting the fixture proposal first verifies exact source-text match, then runs the actual public
  enrichment/dispatch/raw-response/validation path. The deterministic fixture produces two measurement
  groups (`g1` valid, `g3` duplicate-content advisory with a review code), one blocked group (`g2`) and
  one unresolved `noisy` mention; the resulting proposal is actual WP02-persisted content.
- Every fixture proposal is visibly labelled **SYNTHETIC FIXTURE PROPOSAL — DEV ONLY**. Arbitrary entered
  notes can be saved/searched but fixture proposal is refused unless the exact supported scenario text is
  current; no unrelated fixture is fabricated or silently substituted.

### Review workspace

- Opens current-session or known request IDs through `open_review`; displays source text and exact source
  revision, proposal identity/current revision, group states, complete group payload (operations, fields,
  anchors, field evidence), base, pins, unresolved mentions and review acknowledgment codes.
- Owner-driven group selection, direct summary edit, direct prefilled structured JSON edit, approve, defer,
  reject, reopen and explicit admission all use the public review/admission services.
- Approval and admission remain separate. Admission requires an in-session approval ID obtained by an actual
  approval; no automatic admission occurs.
- Exact acknowledgment selection is required for approval; missing/incorrect acknowledgments are refused.
  Blocked groups cannot be approved; rejected groups are locked until reopened; diagnosed material edits
  are refused; admitted groups remain terminal through the service.
- Successful edits show the new proposal revision and `invalidated_approvals`; all unconsumed approvals,
  including sibling groups, are shown as cleared/reverted to pending review. Stale revision/generation
  refusals reload the authorized current batch and explain the conflict; the stale edit is not reapplied.
- Blocked states are shown honestly. `ReviewBatch` does not expose every persisted blocking diagnostic;
  the UI states this rather than inventing reasons. No fake pending-review queue or historical proposal
  revision browser was created.

### Explore workspace

- Actual `find_candidates` search with coverage/truncation/scan-cap display; selecting a result opens the
  actual record via `get_record`.
- Displays attributes, unknowns, evidence, anchors, labels, aliases, identifiers and `list_revisions`
  results; selecting a revision opens the exact historical record revision.
- Opens actual relation details by known relation ID. After admission, actual receipt record/relation IDs
  are captured and offered to Explore (relationship graph/list traversal is not fabricated).
- Record/relation evidence source references populate the source viewer; opening the source calls the
  actual `get_source` at the exact source revision.

### Human–AI collaborative review demonstration (session-only)

- Target selection supports entire proposal, group, entity/operation, attribute/field, relation and source
  evidence; comments are free-form and multiple comments are collected in memory.
- Simulated batch replies demonstrate explanation, clarifying question, alternative representations,
  illustrative candidate correction/diff and continued discussion. Every response is explicitly marked
  simulated, deterministic, not AI, not applied, and no scientific writes occur.
- No authoritative feedback store, provider call, real AI disclosure, arbitrary re-proposal or persistent
  collaborative-review contract was implemented; these are shown as limitations for U1-B01.

## 4. Simulation-only and unsupported operations

Simulation-only: the DEV fixture scenario and deterministic proposal builder; the test-only route/egress/
fixture driver; the session-only feedback templates; launcher metadata and seeded synthetic candidates.
No real provider, real research data, network, external model, spending or PySide6 activation is present.

Unsupported/known gaps surfaced to the Owner: arbitrary natural-language interpretation; durable pending-
review queue discovery; historical proposal revision browser; approval-ID rediscovery across sessions;
full blocked diagnostic exposure via `ReviewBatch`; durable feedback persistence; durable unsaved editor
draft recovery; a full relation explorer/graph traversal; later U1 read extensions; real AI revision;
U1-B01 collaborative-review contracts; A1-P01 design work; production release packaging.

## 5. Verification results

Run on the committed implementation tree `db8c08f` (tree `1e51c5cb...`) with an external synthetic lab root:

| Suite | Result |
|---|---:|
| WP01 retained | **556 PASS** |
| WP02 retained | **487 PASS** |
| WP03 retained | **20 PASS** |
| Governance retained | **55 PASS** |
| Integration retained | **25 PASS** |
| WP06 new | **17 PASS** |
| Total | **1160 PASS** |

All **1143** previously accepted test IDs are preserved; 17 WP06 tests were added. WP06 tests use actual
synthetic DEV stores and public facade services for business paths, plus a fake service for worker/controller
queue/error behavior, static production boundary checks, and two withdrawn-root Tk widget tests. No old test
or fixture was modified.

WP06 coverage includes: free-text capture and exact readback; multiple/duplicate/whitespace/Unicode/newline
notes; source search/coverage; capture retry recovery; actual fixture proposal and arbitrary-note refusal;
direct edit and approval invalidation across siblings; material-edit refusal; defer/reject/reopen;
explicit approval/admission; stale revision reload and no-write behavior; source-linked record/relation
reads and source follow; feedback session-only no-write behavior; controller single-worker/duplicate/
stale/shutdown/sanitization; launcher fresh/reopen metadata; production no-test/no-SQL/no-network boundary;
Tk capture and fixture-review/admission/explore widget flows.

Other checks: `scripts/context.py validate` **OK: 30 requirements, 12 decisions, 19 tasks** (structural
only); `DS-12 --phase final_r1_plan` accepted with no holds; `R1-I01`/`R1-I02` checks no holds
(authorization not assessed); explicit hard-link alias test **PASS** on this host; existing CLI demo
**DEMO_OK**; frozen interface/schema/historical receipt identity verified in retained integration tests.
The R01 reviewer mutation scripts were not available and were not claimed as rerun.

## 6. Actual launch and Owner handoff

### Commands (repository root, Windows PowerShell)

```powershell
cd E:\Development\PRIMS-WT\03-engineering
$env:PYTHONPATH = "product"
& "C:\Users\43461\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" -X utf8 product/tests/wp06/launch_workspace.py --dev-root C:\Temp\prims-wp06-owner
```

- A new external `--dev-root` creates a fresh synthetic store.
- Rerun the same command with the same `--dev-root` to reopen the exact existing store.
- `--new` refuses if that store already exists; never overwrite an existing store. Use another
  `--dev-root` for a separate fresh demonstration.
- The supported fixture scenario note is the exact `SOURCE_TEXT` above. Load it through the Review tab's
  synthetic scenario controls; arbitrary notes can be saved/searched but fixture interpretation is refused.

### Actual launch result

- **Automated controller tests:** PASS (`test_workspace_controller.py`, 3 tests).
- **Automated widget tests:** PASS (`test_workspace_tk.py`, 2 tests, withdrawn Tk root, actual controller/store).
- **Actual visible Tk launch:** EXERCISED on this Windows host (Tk 8.6, display 1600×1000) with the real
  launcher and a fresh external DEV root, `--auto-close-ms 1200`, exit 0; rerunning the same command
  reopened the same store and exited 0. The launcher displayed the workspace window; automated smoke
  launch, not a human operation session.
- **Human Owner interactive operation:** NOT_RUN — the Owner performs the sequence below. No human
  acceptance is claimed.

### Owner test sequence

1. Type and save several synthetic notes, including Chinese.
2. Close the window and rerun the same command with the same `--dev-root`; confirm reuse of the store.
3. Find previously saved notes in the Stream list/search.
4. In Review, choose the supported synthetic scenario and press **Capture scenario note**.
5. Press **Request synthetic fixture proposal**; inspect the visibly labelled synthetic proposal.
6. Inspect the original source text/revision, anchors/field evidence, base/pins and unresolved mention.
7. Add natural-language comments in the feedback sub-tab.
8. Press **Simulate batch response** and read the clearly simulated responses.
9. Select g1 (or another group) and apply a direct edit (summary or structured JSON).
10. Observe the new proposal revision, approval invalidation across sibling groups and refreshed states.
11. Defer, or reject then reopen a group (provide a reason where required).
12. Select an eligible group, tick any required review acknowledgments, **Approve**, then press **Admit
    (explicit)**; approval and admission remain separate steps.
13. Open Explore, find/open the admitted record and a known relation, then open its source reference and
    verify the exact original source text.

The Owner does not need SQL, internal scripts or manually constructed JSON for ordinary actions; direct
structured editing is available as a prefilled JSON editor plus the summary edit field.

## 7. Effort and limitations

Active implementation effort for this bounded turn was approximately 19 minutes of wall-clock work
(session clock 16:29–16:48 JST), including inspection, implementation, tests, actual Tk launch smoke
and documentation. This is a partial product functionality increment; no full HR-01–HR-08 acceptance or
MVP release is claimed. All retained deferred obligations, including R01 O-1–O-3, R02 O-4, WP02 F-1–F-5,
WP03 F-2–F-5, I-2 and later U1-B01/A1-P01 work, remain. No automatic repair after Owner findings, no new
authority/persistence/shared-interface change, no dependency installation, no real provider/data, no /8
and no release are authorized under this evidence handoff.

**Disposition: READY FOR OWNER INTERACTIVE ACCEPTANCE — R1-U1-A01.**
