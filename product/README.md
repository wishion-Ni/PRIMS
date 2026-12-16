# PRIMS product — WP06 synthetic interactive workspace

This repository area contains the accepted L1 services and the bounded WP06 Tk
developer-validation workspace. It is synthetic-only: no real research data,
provider, network, AI model, credentials or release capability is present.
The researcher-facing workspaces are **Research Notes / 科研记录**, **Review &
Organize / 智能整理**, and **Research Library / 科研资料库**. The interface
defaults to English and can be switched to Simplified Chinese from the language
selector; the preference is session-only and switching preserves scientific
state and drafts.
The workspace consumes the accepted read-only `WorkspaceReadPort` for durable
source, request and review-state discovery. **Research Notes** shows saved notes
and manual structured entries; **Review & Organize** exposes a persisted work
inbox and reopens existing proposals without request-ID typing.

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
- `C:\Temp\prims-wp06-owner` is the Owner's previous synthetic acceptance store;
  reusing that path with this command reopens it without overwriting or
  recreating it. Automated tests use separate synthetic roots and do not modify
  that Owner store.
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

## Owner interactive test sequence — English

1. **Reopen the existing store:** close the previous window and rerun the launch
   command with the same `--dev-root` (for example `C:\Temp\prims-wp06-owner`).
   Confirm previously saved notes appear; manual structured entries are labelled
   separately and do not show raw JSON in the default list.
2. **Discover existing work:** open **Review & Organize**. The persisted work
   inbox lists saved notes and notes with recorded requests/proposals. Select a
   saved note to load requests for that exact source revision; select a request
   with a proposal to open its actual review. No request ID is required.
3. **Resume and inspect:** inspect the readable proposed activities, research
   objects, relations, quantities/unknowns, evidence and exact source quotes.
   Mixed states (pending, deferred, blocked, rejected, approved, admitted) are
   shown truthfully; a committed proposal is not an admission.
4. **Synthetic request:** for the exact supported note, use
   **Request or resume synthetic proposal**. An existing request/proposal is
   resumed rather than duplicated; arbitrary notes are saved but cannot use the
   deterministic fixture.
5. **Review actions:** edit the readable summary or selected object name if
   lawful; confirm/defer/reject/reopen as appropriate; approval and admission
   remain separate explicit actions.
6. **Restart recovery:** after reopening, find an approved group and use
   **Recover prior approval** for the exact current selection, then explicitly
   **Commit approved information to library** if eligible. A recovered reference
   is not admission authority.
7. **Historical source:** if the source was corrected, the proposal is shown as
   historical with original/current revision details and all review mutation and
   admission actions disabled. Preserve the original pinned source; the app
   does not offer correction/supplement controls.
8. **Research Library:** search candidates, open records/relations and follow
   their evidence back to the exact source. Cross-restart admitted-object
   inventory is not fabricated; use supported search or admission receipt effect
   navigation where available.
9. **Bilingual check:** switch **English / 简体中文** and confirm headings,
   inbox states, errors and historical warnings change while drafts, selected
   source/request and scientific content are preserved.
10. **Simulated feedback:** select a scientific item to populate the feedback
    target, add comments and simulate the batch response. Feedback remains
    session-only, deterministic and never applied automatically.

## Owner interaction sequence — 中文

1. **重新打开既有存储**：关闭之前的窗口，用同一个 `--dev-root`（例如 `C:\Temp\prims-wp06-owner`）再次运行启动命令。确认之前的笔记仍在；手动结构化条目单独标注，默认列表不显示原始 JSON。
2. **发现既有工作**：打开“智能整理”。持久化工作收件箱会列出已保存笔记以及已有请求/提案的笔记。选择笔记以加载该确切来源修订的请求；选择带提案的请求以打开实际审核，无需输入请求 ID。
3. **恢复并检查**：阅读实际提议的活动、科研对象、关系、数量/未知信息、证据和原文引文；分组状态如实显示待审核、稍后处理、受阻、已拒绝、已确认、已入库；提案已提交不等于已入库。
4. **合成请求**：对于精确支持的笔记，使用“请求或恢复合成提案”。已有请求/提案会被恢复而不是重复创建；任意笔记可正常保存，但不能使用确定性示例。
5. **审核操作**：在合法时编辑可读摘要或所选对象名称；按需要使用确认、稍后处理、拒绝、重新打开；确认与入库始终是两个显式步骤。
6. **重启恢复**：重新打开后，找到已确认分组，对精确当前选择使用“恢复既有确认”，如符合条件再显式点击“将已确认信息入库”。恢复的引用不是入库权限。
7. **历史来源**：如果来源已被更正，提案显示为历史状态，显示原始/当前修订，并禁用所有审核变更与入库操作；保留原始固定来源；界面不提供更正/补充控件。
8. **科研资料库**：搜索候选、打开记录/关系并沿证据回到确切来源。不会伪造跨重启入库对象清单；在可用时使用受支持搜索或本次入库回执效果导航。
9. **双语检查**：切换 **English / 简体中文**，确认标题、收件箱状态、错误与历史警告变化，同时草稿、所选来源/请求和科研内容保留。
10. **模拟反馈**：选择科研条目自动填充反馈目标，添加评论并模拟批量回复；反馈仍仅限当前会话、确定性且不会自动应用。

## Historical source presentation and B01-SC-01 containment

Source details are read-only and show the revision, recorded time, correction
reason, base revision and a previous/current revision navigation action when
lawful through the existing public source read. RP01 exposes no source
correction, supplement or re-proposal action. A future late-information
evolution contract remains U1-B01 work; old sources and admitted records are
never overwritten or silently changed.

B01-SC-01 remains an open existing P1 write-path finding: source corrections can
leave previously persisted proposals or approvals usable through existing write
services. This workspace does not repair that defect. In the WP06 service
adapter, every approve/defer/edit/reject/reopen/admit/recover action refreshes
the authorized source revision and exact selection and fails closed before
forwarding when the source is historical/changed, denied, stale or ambiguous.
Changed-source proposals are read-only and all mutation controls are disabled.
This is a bounded synthetic UI safeguard, not a transaction-atomic repair
against a concurrent external correction; real-data operation remains
prohibited. A recovered approval reference never authorizes admission by
itself; `admit_group` remains the final authority.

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
- Normal views hide raw identifiers, digests, pins, raw payloads and diagnostic
  strings; known-ID lookup and raw details are available after explicitly
  expanding the advanced/developer controls.
- The read port exposes saved sources, exact source-revision requests, current
  request/proposal/group states and bounded latest-prior revision flags. It is
  not a complete historical proposal/revision browser and does not enumerate
  every historically earlier request/revision. Request details are loaded from
  a bounded page and the UI states when only the first page is loaded.
- Approval recovery is available only for an exact current selection with
  current authority and active unconsumed approval; it can refuse and the
  refusal is shown without bypass. Approval IDs are not listed in ordinary
  discovery pages.
- Feedback is session-only and simulated. No authoritative feedback store exists.
- Unsaved editor drafts are session-only. Capture uses stable operation identity
  and authorized operation lookup for same-text retries; there is no new
  durable editor-draft persistence in this workspace.
- The locale choice is session-only; no new settings persistence was added and
  no network translation is used. Scientific text, quotes, units, symbols,
  identifiers and user comments are preserved regardless of locale.
- Source-correction/supplement/re-proposal workflows are not implemented here;
  historical source presentation is read-only. The full late-information
  evolution contract belongs to U1-B01.
- The Research Library shows actual bounded search results and this session's
  admitted items; it does not fabricate a complete graph, relationship list,
  full cross-restart admitted-object inventory or project statistics.
- Blocking diagnostic detail remains limited: pages expose stored validation and
  group state, not every individual stored blocking diagnostic code/path; the
  UI reports that limitation rather than inventing reasons.
- The Tk interface is a bounded developer-validation UI, not the final
  production GUI and not a PySide6 activation.

## Tests

WP06 tests live under `product/tests/wp06/` and cover service integration on
real synthetic DEV stores, controller/worker behavior, launcher metadata,
widget smoke flows, bilingual presentation/locale switching, selection-based
feedback targeting, historical source revision display and production boundary
checks (no test imports, SQL/private store access, or network/model calls in
production UI/common/app modules). B01-A02 tests additionally cover durable
discovery on startup/reopen, manual versus ordinary sources, multiple requests
and pagination, mixed states, authority revocation, approval recovery, explicit
admission, historical source navigation, changed-source refusal for every
mutation action, cached-approval refusal and source-linked library navigation.
The accepted read port is composed only in the WP06 service adapter on the
worker; the UI imports no store/private SQL, tests, network or model modules.
