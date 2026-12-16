# PRIMS product — WP06 synthetic interactive workspace

This repository area contains the accepted L1 services and the bounded WP06 Tk
developer-validation workspace. It is synthetic-only: no real research data,
provider, network, AI model, credentials or release capability is present.
The researcher-facing workspaces are **Research Notes / 科研记录**, **Review &
Organize / 智能整理**, and **Research Library / 科研资料库**. The interface
defaults to English and can be switched to Simplified Chinese from the language
selector; the preference is session-only and switching preserves scientific
state and drafts.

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

## Owner interactive test sequence — English

1. **Research Notes:** type synthetic notes (including Chinese/English and line
   breaks) and press **Save note**. Confirm the receipt-backed status and open
   the saved source from the readable list.
2. **Restart:** close the window and rerun the same command with the same
   `--dev-root`. Confirm the notes are listed and openable.
3. **Search:** search saved notes from the Stream tab; inspect search coverage
   and projection lag.
4. **Synthetic scenario:** in **Review & Organize**, choose the supported scenario and
   press **Capture scenario note**. Then press **Request synthetic fixture
   proposal**. This creates a real WP02 proposal from the deterministic DEV
   fixture; it is visibly labelled synthetic.
5. **Review:** inspect the readable proposed activities, research objects,
   relations, quantities/unknowns, evidence, exact source quotes and unresolved
   information. Select a group to see its state and review notices.
6. **Direct edit:** use the readable Summary field or the selected
   activity/object name field; the JSON editor is an advanced tool hidden by
   default. After an edit, observe the new proposal revision and approval
   invalidation (all unconsumed approvals, including sibling groups).
7. **Defer / reject / reopen:** use the action buttons; reject/reopen requires a
   reason. A rejected group is locked until reopened.
8. **Approve and admit explicitly:** approve an eligible group (select exact
   review acknowledgment codes when present); admission is a separate button
   and uses the in-session approval ID.
9. **Research Library:** search readable candidates, open the admitted record
    from the session list, inspect attributes, evidence and revisions; open a
    relation and follow its evidence source reference back to the exact source.
    Known-ID lookup and raw details are available in the collapsed advanced
    controls.
10. **Feedback (simulated):** select a scientific item in Review & Organize to
    populate a feedback target automatically (or choose proposal/group target),
    add free-form session comments and simulate the five-part batch response.
    Comments/responses are session-only deterministic templates, never AI
    understanding, and are never applied automatically. Switch the language
    selector at the top to compare the Chinese and English presentation without
    losing your drafts or scientific selection.

## Owner interaction sequence — 中文

1. **科研记录**：输入合成的科研笔记（可包含中文、英文和换行），点击“保存笔记”。确认出现有回执的保存状态，并在可读列表中打开原始来源。
2. **重新打开**：关闭窗口后，用同一个 `--dev-root` 再次运行同一启动命令，确认之前的记录仍在。
3. 在“科研记录”中搜索已保存的记录；在高级区域可查看原始覆盖信息。
4. **智能整理**：选择受支持的合成场景，点击“保存场景笔记”，再点击“请求合成示例提案”。
5. 阅读实际提议的活动、科研对象、关系、数量/未知信息、证据、原文引文和待澄清信息；选择分组查看状态与审核提示。
6. 使用可读的“分组摘要”或所选活动/对象名称字段进行直接编辑；JSON 编辑器默认折叠在高级详情内。编辑后观察新提案修订和确认失效（包括其他未改动分组的未使用确认）。
7. 使用“稍后处理”“拒绝”“重新打开”；拒绝/重新打开需要填写原因。
8. 对合适分组勾选所需审核提示后点击“确认该科研信息”；再单独点击“将已确认信息入库”。两者始终是两个显式步骤。
9. **科研资料库**：搜索候选记录，打开本次会话入库的条目，查看属性、证据和历史修订；打开关系并沿证据来源回到确切原始文本。已知 ID 与原始详情位于折叠的高级控件中。
10. 在“智能整理”的协作反馈页选择科研条目（自动填充反馈目标），添加自然语言评论并模拟五段批量回复。反馈仅为当前会话的确定性模板，不是 AI，也不会自动应用。
11. 使用顶部语言选择器在 English / 简体中文之间切换；切换不会修改科研内容、清空草稿或自动提交操作。

## Historical source presentation (RP01 scope)

Source details are read-only and show the revision, recorded time, correction
reason, base revision and a previous/current revision navigation action when
lawful through the existing public source read. RP01 exposes no source
correction, supplement or re-proposal action. A future late-information
evolution contract remains U1-B01 work; old sources and admitted records are
never overwritten or silently changed.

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
- There is no durable pending-review discovery queue or historical proposal
  revision browser in the public facade. Open current-session requests or use
  the advanced known request ID; approval IDs are available only from an
  approval performed in the current workspace session.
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
  full record inventory or project statistics.
- The Tk interface is a bounded developer-validation UI, not the final
  production GUI and not a PySide6 activation.

## Tests

WP06 tests live under `product/tests/wp06/` and cover service integration on
real synthetic DEV stores, controller/worker behavior, launcher metadata,
widget smoke flows, bilingual presentation/locale switching, selection-based
feedback targeting, historical source revision display and production boundary
checks (no test imports, SQL/private store access, or network/model calls in
production UI/common/app modules).
