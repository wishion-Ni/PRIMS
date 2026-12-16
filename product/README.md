# PRIMS product — WP06 synthetic interactive workspace

This repository area contains the accepted L1 services and the bounded WP06 Tk
developer-validation workspace. It is synthetic-only: no real research data,
provider, network, AI model, credentials or release capability is present.

## Launch the workspace (Windows)

Use an **external** synthetic DEV root outside the Git repository. From the
repository root:

```powershell
$env:PYTHONPATH = "product"
python -X utf8 product/tests/wp06/launch_workspace.py --dev-root C:\Temp\prims-wp06-demo
```

- `--dev-root` with no store creates a fresh synthetic store, catalog and two
  seeded candidate records.
- Reusing the same `--dev-root` **reopens the same store** without overwriting it.
- `--new` refuses to run if that store already exists. Use a different
  `--dev-root` for a separate fresh store.
- The launcher owns the test-only synthetic route/egress/fixture seams through
  its injected scenario driver. Production WP06 modules import no test code and
  expose no route or authority setup.
- A small `wp06-workspace.json` launcher sidecar next to the store records the
  synthetic owner/domain ids for reopen; it is DEV launcher metadata, not
  scientific data or an authoritative store table.
- The two seeded candidate records also create their own manual-entry source
  captures, so they can appear in the source list alongside notes you capture.

## Owner interactive test sequence

1. **Stream:** type several synthetic notes (including Chinese/English and line
   breaks) and press **Save note (capture)**. Confirm the receipt-backed status
   and open the saved source.
2. **Restart:** close the window and rerun the same command with the same
   `--dev-root`. Confirm the notes are listed and openable.
3. **Search:** search saved notes from the Stream tab; inspect search coverage
   and projection lag.
4. **Synthetic scenario:** in **Review**, choose the supported scenario and
   press **Capture scenario note**. Then press **Request synthetic fixture
   proposal**. This creates a real WP02 proposal from the deterministic DEV
   fixture; it is visibly labelled synthetic.
5. **Review:** inspect the original source text/revision, proposal and group
   states, anchors/evidence, base, pins, unresolved mentions and review codes.
6. **Direct edit:** use the Summary field or the prefilled group JSON editor;
   apply an edit and observe the new proposal revision and approval
   invalidation (all unconsumed approvals, including sibling groups).
7. **Defer / reject / reopen:** use the action buttons; reject/reopen requires a
   reason. A rejected group is locked until reopened.
8. **Approve and admit explicitly:** approve an eligible group (select exact
   review acknowledgment codes when present); admission is a separate button
   and uses the in-session approval ID.
9. **Explore:** search candidates, open the admitted record, inspect attributes,
   evidence, anchors and revisions; use the known relation IDs, open relation
   details, and follow an evidence source reference back to the exact source.
10. **Feedback (simulated):** in the Review feedback sub-tab, choose a target,
    add free-form session comments and simulate the five-part batch response.
    Comments/responses are session-only deterministic templates, never AI
    understanding, and are never applied automatically.

The supported fixture scenario uses this exact synthetic note text:

```text
Synthetic note: Instrument ALPHA measured Specimen BETA once; the signal looked noisy.
```

Arbitrary natural-language interpretation is not available. Other notes can be
saved and searched normally, but the fixture proposal is refused for them rather
than fabricating an unrelated proposal.

## Current interface limitations (visible in the workspace)

- `ReviewBatch` exposes blocked states and review acknowledgment codes, but not
  every persisted blocking diagnostic; blocked reasons are not fabricated.
- There is no durable pending-review discovery queue or historical proposal
  revision browser in the public facade. Open current-session requests or a
  known request ID; approval IDs are available only from an approval performed
  in the current workspace session.
- Feedback is session-only and simulated. No authoritative feedback store exists.
- Unsaved editor drafts are session-only. Capture uses stable operation identity
  and authorized operation lookup for same-text retries; there is no new
  durable editor-draft persistence in this workspace.
- The Tk interface is a bounded developer-validation UI, not the final
  production GUI and not a PySide6 activation.

## Tests

WP06 tests live under `product/tests/wp06/` and cover service integration on
real synthetic DEV stores, controller/worker behavior, launcher metadata,
widget smoke flows and production boundary checks (no test imports, SQL/private
store access, or network/model calls in production UI/common/app modules).
