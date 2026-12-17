# R1-QT-01 — Integrated Bilingual Qt Research Workspace: evidence

Status: **implementer evidence**. Nothing here is an accepted review. Owner
interactive acceptance has not happened yet. No O-2 activation, distribution,
release or real-data use is claimed or authorized.

## 1. Identity

| Item | Value |
|---|---|
| Repository | `wishion-Ni/PRIMS` |
| Claim | `R1-QT-01` (claims blob `9b650ec…` on authoritative main) |
| Product baseline (A02) | `79f580c10cf2559465de2ad25d6edec9ce3d66d5`, tree `d96afab67e93bbc9ea0979c09703d0ad78fb3692` |
| Authoritative main merged | `199bfa54158c1205d6fda5bc482cd4ff5f732da6`, tree `b9601bba3e7531232eeacc93f67916f941d1d10a` |
| Governance-only merge | `45f5e34a4163bd464c985cd1bb25a815135514aa`; it changes only `development/R1_IMPLEMENTATION_CLAIMS.json` |
| Implementation commits | `3eb02f8` (checkpoint), `8a8d1e3`, `f68af98` |
| Regression tree | `f68af9803aa3a3283c42f7804d00b735acd697ae`, tree `cd2c31dc06dd423cdd24cc797b151ba68adda322` |
| Branch | `task/R1-QT-01-workspace` |

After the regression, a final label-only commit changed the edit dialog's
field-selector caption (two Qt files). The WP06 suite, which includes all
Qt tests, was re-run on it: **66 PASS**. No other suite can be affected,
because only `product/prims/ui/qt/` changed.

Note: intermediate commit `8a8d1e3` was committed while one new layout test
failed under the offscreen platform. `f68af98` fixes it. Only `f68af98` is
claimed as passing.

## 2. Scope and boundaries

Changed paths (only):

- `product/prims/ui/qt/`:
  - `__init__`, `app`, `bridge`, `library_page`, `library_port`, `model`;
  - `notes_page`, `organize_page`, `strings`, `textspan`, `widgets`, `window`.
- `product/tests/wp06/qt/`:
  - the launcher, `support`;
  - three test modules;
  - this file.

The following are **not modified**:

- the existing Tk application;
- the shared controller, service, i18n and presentation code;
- the facade, schema, store and AI transport;
- scientific validation;
- every other accepted file.

`git diff 45f5e34 HEAD` touches only the two authorized directories.

Runtime: the existing UI01 runtime, with PySide6_Essentials 6.12.1 and
shiboken6 6.12.1. No installation, download, global configuration change or
UI01 experimental file was used.

Architecture:

- The Qt layer composes the existing `WorkspaceController` (one service worker
  thread, channels, tokens, stale marking, duplicate-submission refusal,
  explicit `close`) and `WorkspaceService`.
- The service in turn uses only the public `PrimsFacade` and the accepted
  workspace read port.
- `WorkspaceBridge` polls results on the GUI thread with a `QTimer`. Widgets are
  never touched off the GUI thread; tests assert `off_thread_deliveries == 0`,
  and that every `resultReady` delivery happens on the GUI thread.
- Pure modules (`model`, `textspan`, `strings`, `library_port`) do not import Qt.
- The boundary tests apply the WP06 rules to the qt package:
  - no store, service, AI, catalog, network, SQL or test imports;
  - no private facade access;
  - admission is reachable only from the explicit "Add to library" confirmation.

## 3. Implemented capabilities

**Research Notes**
- Multiline zh/en editor. Exact raw text is preserved, including NBSP, newlines
  and emoji.
- Save status: empty, draft, saving, saved (with local time), not sure, failed.
- Ctrl+Enter saves.
- An unknown save outcome is re-checked with the *same* operation identity (the
  controller's existing behaviour). Pressing Save again never creates a
  duplicate, and nothing is resubmitted automatically.
- Persistent discovery list, newest first, with readable local dates (en / zh).
- Search with a stated coverage line.
- Reopening a note shows its exact text, version and clock warning.
- Structured entries are labelled with their label and type, never JSON.
- Navigation to the organization of a note.
- "Changes over time" names the four kinds of later information and states
  what each supports today:
  - add later facts: unavailable;
  - correct a mistake: disabled pending B01-SC-01 (UX-F03);
  - revise an interpretation: edit before adding to the library only;
  - revise a library item: unavailable; earlier versions always kept.

**Review & Organize**
- Flat sectioned inbox, built from durable discovery: Needs your review /
  Confirmed–ready / Needs attention / Waiting / Not organized yet / Earlier
  versions / Done.
- Classification rules:
  - blocked never counts as done (UX-F01);
  - unorganized notes are listed prominently (UX-F02);
  - dispatched is shown as "delivery and reply not confirmed", and an unknown
    outcome as "not resent automatically" (UX-F07).
- Three panes, all on resizable splitters with minimum sizes:
  - the inbox;
  - the exact note, where evidence is highlighted only after an exact
    code-point quote check (UTF-16 mapped);
  - suggestion cards.
- Cards show readable item, field and relationship sentences with quoted
  evidence. Evidence that cannot be located is labelled "not found in the
  note". No IDs, digests, JSON or operation names are visible (tested).
- Explicit actions, all in the card header:
  - Confirm, gated by a "Check before confirming" acknowledgement for review
    notices;
  - Later; Reject… with a reason; Reopen… with a reason;
  - Rename…; Edit;
  - Add to library, a separate explicit confirmation that recovers the stored
    confirmation (read) and admits once.
- Blocked suggestions show "Can't be confirmed" and offer no actions. The
  reason is shown only when this session's own validation result recorded it;
  otherwise the card says the detailed reason is unavailable. No reason is
  invented.
- Editing:
  - Field values must be quoted from the note (select the words, then "Use
    selected words"), or marked unknown with a reason (UX-F04).
  - Label and summary edits are supported.
  - Field edits are disabled for suggestions that carry review checks.
  - Time values are editable only as unknown.
  - Each edit creates a new proposal revision. The warning states how many
    confirmations it cancels, and the tests verify the cancellation (UX-F08).
- Next-action guidance banner. Historical (source-changed) organizations are
  read-only with a banner (B01-SC-01 containment is kept by the service guard).
- Stale, unknown and historical write outcomes show distinct messages. Nothing
  is retried; a Refresh is offered.
- Discussion (simulated):
  - target selection (suggestion, field, relationship, selected note words);
  - session-only comments and template replies, marked SIMULATED and "Not
    applied";
  - a banner says that comments are not evidence and that new facts belong in
    a note (UX-F04).

**Research Library**
- Navigation: Samples, Experiments, Instruments, All scientific records,
  Relationships, Evidence & history.
- Name and alias search uses the existing public candidate search, filtered by
  catalog type, with a coverage line.
- Item detail:
  - fields with unknown reasons;
  - "Where this came from" quotes, with "Open the source note";
  - relationships known in this session;
  - every version, readable and openable;
  - relationship detail.
- DATA-01A seam (`library_port.LibraryBrowse`, default
  `UnavailableLibraryReads`): category listing, relationship listing and
  related items are shown as **unavailable**, naming DATA-01A.
- "Added in this session" is labelled as session-only, not a complete
  history. Nothing is invented (UX-F06).

**Shell**
- Persistent navigation rail; Ctrl+1/2/3; Ctrl+K search.
- Runtime en / zh-Hans switching. Drafts, selections, acknowledgements and
  content are kept; on-screen messages re-render in the new language.
- Synthetic, local and demo-organizer badges.
- Technical details dock: hidden by default; View menu or Ctrl+Shift+D.
- Light Fusion theme so the status colours keep their contrast.
- Card actions and counts wrap; nothing is clipped at the 960×600 minimum
  (tested).
- Closing waits for the worker through the controller's explicit `close`.

## 4. Remaining gaps (not implemented, not implied)

- **DATA-01A:** complete category and relationship browsing, related items per
  record, and durable admission history. These need the adopted public read
  contract through the facade; the Qt seam is ready, and no DSH service is
  imported.
- **AI:** organization runs only through the deterministic synthetic scenario
  for the exact demonstration note. Discussion replies are fixed templates. No
  model, provider or network is used.
- **Historical information:**
  - no supplement-with-new-facts linkage;
  - no source correction (B01-SC-01 open);
  - no revision of admitted records;
  - stored blocking diagnostics are not exposed by the review read (a blocked
    reason is shown only for proposals created in the current session).
- **Store clock:** a capture recorded within the same second as earlier records
  can be flagged as a suspect clock and then refused for organization (an
  existing store behaviour). The launcher waits one second after creating a
  fresh store; tests use an aligned fake clock.
- **Retained gates:** DPI, clean-account and licence checks are not performed.
  Accessibility is limited to accessible names, keyboard shortcuts, text plus
  colour states and focusable controls; no screen-reader audit was done.

## 5. Verification

### Automated (on regression commit `f68af98`)

One combined regression, with each suite run by its own runner, on external
synthetic lab roots in the UI01 runtime:

| Suite | Result |
|---|---:|
| WP01 | **569 PASS** |
| WP02 (`run_tests.py`) | **487 PASS** |
| WP03 | **20 PASS** |
| Integration | **25 PASS** |
| Governance (`tests/test_context.py`) | **55 PASS** |
| WP06 (35 prior + 31 new Qt) | **66 PASS** |
| **Total** | **1222 PASS — 0 failures, 0 errors, 0 skips** |

All 1191 prior tests ran and passed, with per-suite counts identical to the A02
record. No prior test file was modified, removed or renamed. The 31 new tests
are all under `product/tests/wp06/qt/`.

Note: running `unittest discover -s product/tests` refuses the namespace
`tests` directory, so each suite was run on its own, matching the A02 suite
breakdown.

New Qt tests (31):

- `test_qt_model` (13):
  - local time in both languages;
  - titles and no JSON;
  - blocked-never-done; dispatched/unknown/held/earlier classification;
  - unorganized discovery;
  - card actions per state, historical and busy;
  - quote-or-unknown edit rules;
  - confirmation cancellation count;
  - UTF-16 spans;
  - zh/en key parity and design vocabulary;
  - B01-SC-01 disablement;
  - library port unavailability.
- `test_qt_boundaries` (6): package presence; the import, call and token boundaries; pure modules;
  explicit admission only.
- `test_qt_workspace` (12, real synthetic DEV stores, offscreen):
  - capture, search and reopen; exact bilingual text; runtime language switch
    keeping the draft;
  - structured entries without JSON;
  - the full review flow:
    - evidence highlight;
    - blocked state;
    - acknowledgement gating;
    - confirm, then quote-backed edit, then approval invalidation, then
      re-confirm, then explicit add;
    - reject and reopen;
    - messages re-render on language switch;
    - unlocated evidence labelled;
    - library search, detail and evidence;
  - session-only simulated discussion;
  - proposal recovery and admission after restart;
  - unknown-outcome and stale states, not retried;
  - unknown capture outcome;
  - stale results ignored;
  - historical review read-only;
  - library unavailable states;
  - resize at three sizes without clipping, GUI-thread delivery, technical
    dock hidden by default;
  - keyboard navigation, accessible names and Ctrl+Enter save.

### Actual visible Qt launch (Windows platform plugin)

- Real launcher, fresh external DEV root outside Git, `--new`: exit 0.
- Reopen of the same root with `--locale zh-Hans`: exit 0; the store was
  reopened, not overwritten.
- `--new` on an existing store is refused (exit 1).
- A DEV root inside a Git checkout is refused (exit 1); nothing was created.
- A scripted visible session on a further external synthetic root covered
  save, organize, evidence, confirm, edit, add, discussion, zh-Hans, library,
  technical details and the minimum size. It produced 11 screenshots. They are
  kept in the external lab folder and not committed; they contain synthetic
  data only.

### Human Owner operation

**NOT RUN.** This is required for acceptance.

## 6. Launch (Windows PowerShell, from the repository root)

```powershell
$env:PYTHONPATH = "product"
& "<UI01 runtime>\Scripts\python.exe" -X utf8 product/tests/wp06/qt/launch_qt_workspace.py --dev-root C:\Temp\prims-qt-owner
```

Add `--locale zh-Hans` to start in Chinese (it can also be switched at
runtime). Reusing the same `--dev-root` reopens that store; `--new` refuses to
overwrite. The DEV root must be outside any Git checkout.

## 7. Owner walkthrough (about 10 minutes)

1. Launch with a fresh `--dev-root`. **Research Notes** shows the two synthetic
   structured entries by label, never JSON.
2. Type a zh/en note and press Ctrl+Enter. You should see "Saved locally" and
   the note appears first in the list. Open **Review & Organize**: it is listed
   under "Not organized yet".
3. Back in Notes, open your note. Organization is not available for arbitrary
   notes in this synthetic build. Clear the editor and press "Insert the
   demonstration note", save it, open it and press "Organize this note
   (synthetic demo)".
4. In Review & Organize:
   - Click a quoted phrase on a card: the exact words are highlighted in the
     note.
   - "blocked: fabricated anchor" shows *Can't be confirmed*, offers no actions
     and is not counted as done.
5. On the duplicate-check suggestion, Confirm stays disabled until you tick the
   check.
6. Confirm "synthetic measurement". Then Edit → Observation: select the word
   "noisy" in the note, press "Use selected words", then Save field. The
   warning says the confirmation is cancelled, and the card returns to *To
   review*. Confirm again.
7. Press **Add to library** and accept the prompt. The card shows *In library*.
8. Open the *Discussion (simulated)* tab, add a comment and press "Simulate
   replies". The replies are marked simulated and not applied.
9. Switch Language to 简体中文 and back. Drafts and content are unchanged.
10. **Research Library** → Experiments: search "measurement" and open it. You
    should see evidence quotes, relationships, versions, and an explicit
    DATA-01A unavailable message.
11. Optional: View → Technical details (hidden by default).

## 8. Disposition

**READY FOR OWNER INTERACTIVE ACCEPTANCE — R1-QT-01**

This is an implementer claim. Independent review and human Owner operation
are still required; no acceptance is claimed.
