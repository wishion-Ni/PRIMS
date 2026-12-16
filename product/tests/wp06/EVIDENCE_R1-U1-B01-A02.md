# Evidence — R1-U1-B01-A02 (Integrated Research Workflow Workspace)

**Status:** **READY FOR OWNER INTEGRATED WORKSPACE ACCEPTANCE — R1-U1-B01-A02.**
**Authority:** R1-U1-B01-A02, DSH Engineering, 2026-12-17 JST.
**Publication branch:** `task/R1-U1-B01-A02-workspace-integration`.
**Task branch baseline:** accepted R1-U1-B01-A01/R01 read candidate; RP01
provisional bilingual UI retained.
**Human Owner operation:** **NOT_RUN** — Owner performs the acceptance sequence.

This is a bounded synthetic-only WP06 workspace integration. It does not repair
B01-SC-01, does not change the accepted read port or frozen interface, and does
not claim full HR-01–HR-08 or MVP acceptance.

## 1. Exact identities

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `2b3ac0a60e98fb0a7e2b6171cf1c4c04b36ff6ac` (tree `efd12cfc6f81c68cadc825933487cb8ec7dccbf1`) |
| Claim Blob | `e3fb9d3b4d7cb7cceb2ec850d5b9127758861ada` |
| Claim / attempt | `R1-U1-B01-A02` |
| Accepted read baseline | `876d0c82a261443d68de8a9251dbfb550540e451` (tree `3f7b82ba2ece601749169864d5eb5c11f09093d0`) |
| Baseline branch | `task/R1-U1-B01-A01-workspace-read` |
| Starting local RP01 worktree | RP01 branch at `91461bf2f3cf3153c545618f29f08d41bf450865` (verified clean before branching) |
| Governance-only main merge | `57c4a7aa1168676587babda02e7ec852bc7a0475` (tree `ce6e145c2f1cbf12c16e1326e9f989bc1e6e1efd`; parents accepted read `876d0c8`, main `2b3ac0a`) |
| A02 implementation | `47269c9a7bf143ac1992c87f31855fa434233a72` (tree `4253b3d6ec7f106e7032dcef825500e99d3897b7`; parent merge `57c4a7a`) |
| Frozen interface | `wp01-i1/7`, commit `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` |
| Frozen schema digest | `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` |
| Historical admission receipt digest | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

The governance merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
`git diff 876d0c8 57c4a7a -- product` is empty. No new Project, registered
worktree, reset, rebase, force push, dependency, provider/network call, real
AI/data, spending, PySide6 activation or `/8` work was used. The Engineering
worktree and other local Foundation changes were preserved.

## 2. Absolute authorized scope

Changed/added only:

- `product/prims/ui/common/controller.py` — worker/controller methods for durable
  discovery refresh, cursor paging, workspace source opening, resume and
  approval recovery.
- `product/prims/ui/common/service.py` — WP06 adapter composes the accepted
  `WorkspaceReadPort(facade.store)` on the service worker, refreshes durable
  discovery, exposes the inbox/source/request state, guards review mutations,
  and recovers approvals through exact current selections.
- `product/prims/ui/common/i18n.py` — bilingual resource keys for the new inbox,
  statuses, errors, historical/read-only warnings, recovery and empty/partial
  states (508 keys each currently; parity checked).
- `product/prims/ui/common/presentation.py` — readable source/inbox/request
  presentation, local-time display with offset and human-readable states.
- `product/prims/ui/tk/app.py` — Research Notes source-list improvements,
  persisted work inbox, direct note-to-organizing workflow route, historical
  read-only controls, approval recovery, and preserved bilingual/draft handling.
- `product/tests/wp06/test_workspace_boundaries.py` — permits exactly the
  accepted `prims.service.workspace_query` import in the service adapter while
  retaining all other boundary checks.
- `product/tests/wp06/test_workspace_integrated_workflow.py` — 11 new focused
  integration/UI tests.
- `product/README.md` — A02 launch/reopen and bilingual Owner instructions.
- `product/tests/wp06/EVIDENCE_R1-U1-B01-A02.md` — this evidence (separate
  evidence commit).

Not modified: `product/prims/service/workspace_query.py`,
`product/tests/wp01/test_workspace_query.py`, accepted A01/RP01 evidence,
B01 read evidence, `facade.py`, core/store/schema/authority, existing capture/
request/review/admission services, fixtures, CLI, governance files or prior
tests. No new persistence, database migration, second task list, private UI SQL
or shared read-port contract change was added.

## 3. Read-port integration

`WorkspaceService.__init__` constructs the exact accepted
`WorkspaceReadPort(facade.store)` inside the existing single service worker
composition. The UI/common presentation code does not open SQL, import a store,
or create a second persistent task list. Discovery uses the real accepted
`Page`, `Cursor`, `WorkspaceSource`, `WorkspaceRequest`, `WorkspaceGroup` and
`ApprovalReference` values and the real `list_workspace_sources`,
`list_source_requests` and `recover_active_approval` APIs.

Durable discovery refreshes:

- on service startup and store reopen;
- after successful capture;
- after explicit synthetic fixture requests/resume;
- after review decisions, edits and admission (through `open_review` refresh);
- on the explicit UI/controller refresh action.

Source and request pages are refreshed from zero for changing statuses; the exact
returned `Cursor` objects are retained and passed unchanged for load-more calls
on the same selection. Page size is bounded by the accepted read port (source 50
used by WP06 with port maximum 200; request 20 used with port maximum 50).
`has_more`, `complete`, `sources_error` and `requests_error` remain distinct;
denial/incomplete pages are never rendered as complete empty workspaces. Read
errors are localized and shown, while prior state is not silently relabeled as
complete. No global total is inferred from half a page.

## 4. Research Notes improvements

- The saved note list now uses durable read-port discovery, showing a
  human-readable preview, source category (ordinary note/manual structured entry/
  corrected source), current source revision, local recorded date/time with an
  explicit UTC offset, and actual organizing/request availability.
- The exact original UTC recording time and capture information remain in the
  source detail view; source detail/history navigation remains read-only.
- Manual structured sources are labeled as such and have no raw JSON preview in
  the default list. Their exact original evidence remains available on demand
  through the existing source read.
- JSON-looking ordinary notes remain ordinary text previews; they are not parsed
  into structured records.
- Distinct source identities with identical text remain separate rows.
- When a source has a recorded request but its request page has not been loaded,
  the UI says details are not loaded; selecting the note loads its exact
  revision's requests. It never assigns a fabricated completion state.
- Selecting a note or using **Open Review & Organize for this note** opens the
  exact source/revision context and loads its requests without ID typing.

## 5. Review & Organize persisted work inbox

The Review & Organize tab now contains a persisted work inbox above the existing
human-readable review/actions workspace:

- saved notes without requests;
- notes with recorded requests (details-unloaded indication until loaded);
- notes with recorded proposals;
- requests for the exact selected source revision, including multiple requests;
- pending/deferred/blocked/rejected/approved/admitted/mixed group summaries;
- prepared, dispatched, response_received, held, rejected, not_sent, timeout,
  unknown and cancelled/failed states;
- bounded prior-revision flags and a prior-revision node for historical work;
- paginated requests with an explicit load-more action using the returned cursor.

Dispatched is labelled as the last recorded handoff, not proof of live
processing. Unknown outcomes do not trigger automatic resend. Proposal
persistence is never collapsed into scientific admission; one admitted group does
not mark other groups finished. Selecting a request with a proposal calls
`open_review` and opens its actual result; no request-ID typing is required.
Request rows with no proposal display their recorded outcome honestly.

## 6. Synthetic organization boundary

The only supported proposal generation remains the deterministic DEV fixture
and exact note:

`Synthetic note: Instrument ALPHA measured Specimen BETA once; the signal looked noisy.`

For the supported note, the Owner explicitly uses **Request or resume synthetic
proposal** through the existing authorized path. The adapter prefers an existing
request/proposal:

- an existing proposal is opened through `open_review`;
- an existing request without a proposal is reported without creating a
  duplicate request;
- no new capture is made for an already-saved supported source;
- repeated clicks do not add duplicate requests or dispatch fixture calls.

Arbitrary notes are saved/displayed normally, shown in the inbox, and refused
with a localized explanation that actual AI interpretation is not yet available.
No fake fixture results, model calls or network operations occur.

## 7. Restart and approval recovery

After reopening the same store, the Owner can discover saved sources, load
existing requests, open persisted proposals, see actual group states, resume
review and recover an active approval for the exact current selection.
`recover_active_approval` is invoked only with the current proposal revision,
group ID, review generation and group digest plus current authority. A recovered
reference is stored only as an in-session routing reference and is not admission
authority. `admit_group` still performs the final explicit write-time admission.

Evidence confirms:

- ordinary and manual structured sources are rediscovered after reopen;
- persisted proposals/requests are opened without new capture or fixture
  deliveries;
- active approval recovery succeeds after restart only for exact current
  selection;
- recovered approval then explicit admission produces the actual receipt,
  records and relations;
- missing recovery/approval raises and is not bypassed;
- no unintended scientific writes occur during reads/reopen/recovery (admission
  itself is the only expected write at that step).

## 8. B01-SC-01 containment

B01-SC-01 remains an **open existing P1 write-path finding**. This work does not
claim to repair it. The WP06 service adapter refreshes the authorized source
revision and exact selection before forwarding approve, defer, edit, reject,
reopen, recover-approval and admit. If the fetched request reports a changed
source, a stale/missing selection, or ambiguous state, the adapter fails closed
before forwarding and raises a typed, localized refusal.

Additional containment:

- Changed-source proposals are shown as historical with original and current
  source-revision details.
- All review mutation and admission controls (approve/defer/edit/reject/reopen/
  admit/recover and readable edit apply controls) are disabled in the UI.
- Cached approvals are cleared/refused for changed-source proposals; recovery is
  never guessed from old cache/IDs.
- Already-admitted history and original receipts remain preserved; no source
  correction, supplement or re-proposal control is exposed.
- The guard and button disabling are synthetic UI adapter safeguards, **not a
  transaction-atomic repair against a concurrent external correction**. Real-data
  operation remains prohibited; B01-SC-01 stays in retained obligations.

Tests include changed-source refusal for every listed mutation action, cached
approval refusal, and a source correction occurring after a proposal was opened
but before subsequent actions.

## 9. Research Library

The existing real candidate search, record, relation, revision and exact source
reads remain available with the RP01 readable presentation. Real admission
receipt effects in the current session remain available for source-linked
navigation. The accepted read port reports group/admission status but does not
enumerate every admitted record/relation identity; the UI does not fabricate a
complete cross-restart admitted-object inventory, graph or relationship list. If
an exact public link is unavailable, that limitation is stated rather than
invented.

## 10. Bilingual and presentation preservation

- RP01's Simplified Chinese / English resource dictionary and human-readable
  presentation are retained. New inbox headings, statuses, pagination/coverage,
  denial/error messages, historical warnings, recovery labels and user
  instructions are localized.
- Existing scientific text, quotes, units, identifiers and user comments are
  never translated. Technical IDs/raw JSON/digests remain hidden by default;
  advanced details remain explicitly expandable.
- Language switching does not call the service for writes, change scientific
  state, clear drafts or submit operations. It preserves the selected source/
  request/review context and the existing editor/feedback drafts.
- Collaborative feedback remains explicitly session-only and simulated; no
  fabricated blocking reason or AI reply was added.

## 11. Verification results

One complete combined regression on the A02 implementation tree (committed
`47269c9`, tree `4253b3d…`) with external synthetic lab roots:

| Suite | Result |
|---|---:|
| WP01 (including hard-link test) | **569 PASS** |
| WP02 | **487 PASS** |
| WP03 | **20 PASS** |
| Integration | **25 PASS** |
| Governance | **55 PASS** |
| WP06 (all prior + 11 new A02 tests) | **35 PASS** |
| **Total** | **1191 PASS** |

All **1180 prior test IDs** are retained; **11** new WP06 tests were added.
No prior test was removed or renamed. In this review environment the hard-link
alias test ran and passed (the implementer previously reported an environment
skip; that skip was not reproduced here). The test was not modified.

New tests in `test_workspace_integrated_workflow.py` cover:

1. startup/reopen discovery of ordinary and manual structured sources,
   identical-text source identity, JSON-looking notes, and no-read-write checks;
2. resume-existing synthetic request/no duplicate/arbitrary-note refusal and
   fixture delivery counts;
3. restart discovery, no cached approval, approval recovery, explicit admission,
   record/relation/source navigation and no source/proposal/fixture writes;
4. changed-source fail-closed refusal for approve/defer/edit/reject/reopen/
   recover/admit, cached approval refusal, no writes/fixture deliveries;
5. historical prior-revision request discovery and exact source navigation;
6. 51-source bounded pagination (50 + load more) with has_more/complete;
7. 21-request bounded pagination (20 + load more) with cursor;
8. mixed admitted/approved/deferred/rejected/blocked states through the adapter;
9. current authority revocation producing a distinct discovery error, not an
   empty complete page;
10. reopened Tk inbox → source → request → actual proposal → recovery → explicit
    admission flow with no new fixture deliveries;
11. historical changed-source Tk read-only controls, original/current warning,
    Chinese language switching, draft preservation and unchanged controller
    snapshot.

Additional checks on this tree:

- `scripts/context.py validate` — **OK: 30 requirements, 12 decisions, 19 tasks**
  (structural only).
- `DS-12 --phase final_r1_plan` accepted, no holds; `R1-I01`/`R1-I02` no holds
  (authorization not assessed).
- Frozen interface/schema/historical receipt identity test — **PASS**.
- Existing CLI demo — **DEMO_OK**.
- Completed WP01 run included **569 passed** and no environment skips.
- Combined regression output recorded above: **1191 passed, 0 failures, 0
  errors, 0 skips** in this environment.

## 12. Actual visible Tk launch

- **Automated controller/worker tests:** PASS (retained A01 tests plus new
  controller/discovery service coverage).
- **Automated Tk widget tests:** PASS (retained RP01 tests plus new integrated
  inbox/historical tests; withdrawn-root, actual controller/store flows).
- **Actual visible Tk launch:** EXERCISED on this Windows host (Tk 8.6) with the
  real launcher, a fresh external temp DEV root and `--auto-close-ms 1500`; exit
  0. Reopening the same temp root also exited 0. This was an automated visible
  smoke launch; **human Owner operation/re-acceptance remains NOT_RUN**.
- The Owner's previous acceptance root `C:\Temp\prims-wp06-owner` was not
  modified, recreated or used by automated tests.

## 13. Owner handoff

### Exact launch/reopen command

From the repository root:

```powershell
cd E:\Development\PRIMS-WT\03-engineering
$env:PYTHONPATH = "product"
& "C:\Users\43461\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" -X utf8 product/tests/wp06/launch_workspace.py --dev-root C:\Temp\prims-wp06-owner
```

Reusing the same path reopens the existing synthetic store without overwriting
it. Use a different external root for a fresh demonstration; `--new` refuses to
overwrite an existing store. Tests used separate external roots.

### Short Owner sequence — English

1. Reopen the existing store (`C:\Temp\prims-wp06-owner`) with the command above.
2. In **Research Notes**, confirm previously saved notes appear; manual structured
   entries are separately labeled and do not show raw JSON.
3. Open **Review & Organize**; confirm previously saved work is visible in the
   persisted work inbox.
4. Select a previous synthetic note; load its requests; select a request with a
   proposal and open the actual review without entering an ID.
5. Inspect actual readable proposed information, group states and source quotes.
6. If needed, use **Request or resume synthetic proposal**; confirm existing work
   is resumed rather than duplicated.
7. For an eligible approved group, use **Recover prior approval**, then
   explicitly **Commit approved information to library** as a separate action.
8. Inspect the resulting record/relation/source in **Research Library**.
9. If a source correction exists, confirm the proposal is historical/read-only
   with all mutation controls disabled and original/current revision details.
10. Switch **English / 简体中文** and confirm drafts/selected context remain.

### Short Owner sequence — 中文

1. 使用上面的命令重新打开既有存储（`C:\Temp\prims-wp06-owner`）。
2. 在“科研记录”确认之前保存的笔记仍在；手动结构化条目单独标注，默认不显示原始 JSON。
3. 打开“智能整理”，确认持久化工作收件箱中能看到之前的整理工作。
4. 选择之前的合成笔记，加载其请求；选择带提案的请求，无需输入 ID 即可打开实际审核。
5. 查看可读的提议信息、分组状态和原文引文。
6. 如需使用，点击“请求或恢复合成提案”；确认既有工作被恢复而不是重复创建。
7. 对符合条件的已确认分组，先点击“恢复既有确认”，再单独显式点击“将已确认信息入库”。
8. 在“科研资料库”查看入库记录、关系和来源。
9. 如存在来源更正，确认提案显示为历史只读、所有变更操作禁用，并显示原始/当前修订。
10. 切换 **English / 简体中文**，确认草稿和已选上下文保留。

## 14. Known limitations

- The accepted read port does not enumerate every historical revision/request; the
  inbox exposes the accepted current/latest-prior flags and exact pages only.
- Blocking diagnostics remain limited to stored validation/group state on the
  accepted pages; the UI does not invent detailed block reasons.
- Approval recovery is limited to exact current selections and current authority;
  refusal is visible and never bypassed. A recovered reference is not admission
  authority.
- B01-SC-01 P1 remains open. The WP06 guard is an adapter-level fail-closed
  safeguard, not a transaction-atomic write-service repair against concurrent
  external corrections; real-data operation remains prohibited.
- The read port does not enumerate every admitted record/relation identity; no
  complete cross-restart admitted-object inventory or graph is fabricated.
- Locale preference and drafts remain session-only; no settings/draft persistence
  was added and no network translation is used.
- No real AI/model/provider, public read-port change, schema change, new write
  path, correction workflow, dependency, spending, PySide6 activation, `/8`,
  L2 or release capability was introduced.

Active implementation effort for this bounded integration was approximately
22 minutes of wall-clock work (session clock around 00:30–00:52 JST), including
read-port adapter integration, bilingual inbox/presentation changes, focused
tests, complete regression, actual Tk smoke launch and evidence preparation.

**Disposition: READY FOR OWNER INTEGRATED WORKSPACE ACCEPTANCE — R1-U1-B01-A02.**
