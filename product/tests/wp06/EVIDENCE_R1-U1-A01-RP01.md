# Evidence — R1-U1-A01-RP01 (Researcher-oriented bilingual workspace refinement)

**Status:** **READY FOR OWNER INTERACTIVE RE-ACCEPTANCE — R1-U1-A01-RP01.**
**Authority:** R1-U1-A01 repair `R1-U1-A01-RP01`, DSH Engineering, 2026-12-16 JST.
**Task branch:** `task/R1-U1-A01-workspace` (normal non-force descendant of A01).
**Preserved evidence:** `product/tests/wp06/EVIDENCE_R1-U1-A01.md` is unchanged.

This is a bounded presentation and interaction refinement for the synthetic DEV
workspace. It does not claim full HR-01–HR-08 acceptance, an MVP release or
human Owner operation.

## 1. Exact identities and baseline

| Item | Identity |
|---|---|
| Repository | `https://github.com/wishion-Ni/PRIMS` |
| Authoritative main | `7c2bc3d01549d67a18c7e8aef40e26930ffb0282` (tree `30ffdf217a37012b9df51b2fe3ea6ab5a6ed79b0`) |
| Authoritative Claim Blob | `bbc518b910d124092111f367822e7ca873c3c82d` |
| Claim / repair | `R1-U1-A01` / `R1-U1-A01-RP01` |
| Starting local/remote HEAD | `9117ed63ecdf0c409cde3176b3ea6b677734aaad` (tree `9af3a88e29886f1d6a6c14fa1016ef99586c111d`) |
| Reused branch | `task/R1-U1-A01-workspace` |
| Accepted L1 | `c50c83a10459daac429dce0c1f5d540fd2d1e315` |
| Frozen interface | `wp01-i1/7` |
| Governance-only main merge | `4212f0a62eedbeceb9692ccda8172b458e6e2653` (tree `d03d5e1798100e55552f13b0fe8c1acead8d13ad`; parents `9117ed6`, `7c2bc3d`) |
| RP01 implementation | `fcf81f92542ae15a511860ac3ed53a622046cd8d` (tree `666ba8510057790d39c1a5682f3df107fe5f5ed0`; parent `4212f0a`) |
| Remote integration expected | `c50c83a10459daac429dce0c1f5d540fd2d1e315` (unchanged) |
| Remote main expected | `7c2bc3d01549d67a18c7e8aef40e26930ffb0282` (unchanged) |

The merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
`git diff 9117ed6 4212f0a -- product` is empty. No new Project, worktree,
reset, rebase, force push, dependency installation, provider/network call,
real AI/data, spending, PySide6 activation or `/8` work was performed.

## 2. Changed files (all within allowed paths)

Production/UI presentation (WP06 only; no accepted core/service/facade/schema/
store/catalog/AI validator/transport/CLI/fixture edits):

- `product/prims/ui/common/i18n.py` — new toolkit-neutral Simplified Chinese /
  English resource dictionary, locale fallback and known typed-error explanations.
- `product/prims/ui/common/presentation.py` — new human-readable renderer for
  actual proposal groups, source history, records, relations and coverage.
- `product/prims/ui/common/service.py` — WP06 adapter now resolves context
  catalog/candidate labels and readable admitted identities through public reads.
- `product/prims/ui/common/scenarios.py` — optional localized scenario title/description.
- `product/prims/ui/common/feedback.py` — structured localization keys for the
  existing deterministic simulated responses; no semantic change.
- `product/prims/ui/tk/app.py` — bilingual researcher navigation, human-readable
  default views, selectable scientific items, collapsed advanced details,
  readable bounded editing, read-only source revision navigation and coverage.
- `product/tests/wp06/scenario_driver.py` — localized synthetic scenario title/description.
- `product/tests/wp06/test_workspace_tk.py` — two presentation string assertions
  updated to the new human-readable/localized output; prior safety checks retained.
- `product/tests/wp06/test_workspace_researcher_refinement.py` — 7 new focused tests.
- `product/README.md` — bilingual launch/reopen/use instructions and limitations.

`product/tests/wp06/EVIDENCE_R1-U1-A01.md` is preserved.

## 3. Before / after usability changes

**Before:** English-only tabs named Stream / Review / Explore. The Review and
Explore default views were dominated by raw JSON, UUIDs, SHA-256 digests,
pins/base bindings, source IDs and diagnostic codes. The JSON editor was visible
by default; the source list exposed source IDs; ownership of feedback targets
was manual; no source revision history action was presented.

**After:**

- Default researcher workspaces are **Research Notes / 科研记录**, **Review &
  Organize / 智能整理**, **Research Library / 科研资料库**, each with a short
  purpose explanation and next-action guidance. The actual working Stream
  input and controller/worker architecture are retained.
- **Review & Organize** presents actual proposal groups as readable scientific
  cards/sections: proposed activity/research object, catalog type labels,
  attributes and typed values, explicit unknowns, proposed relations with named
  endpoints, qualifiers, exact source quotes, evidence basis/certainty/epistemic
  status, unresolved mentions, review notices and state. Blocked groups explain
  honestly that not every persisted blocking reason is exposed; no reason is
  fabricated.
- Raw IDs, digests, pins, base bindings, raw payloads, diagnostic strings and
  the lawful JSON editor are in a collapsed **advanced/developer** panel.
  Normal view hides technical identifiers; advanced text remains exact and
  copyable.
- A selectable scientific item tree includes whole proposal, group, activity/
  object, each attribute, relation and evidence item. Selecting an item
  automatically populates the feedback target; proposal/group targets remain
  available. Comments and deterministic simulated replies also display in the
  chosen language while preserving user comment text exactly.
- Readable direct editing is bounded to the group summary and a selected
  activity/object name; both still use the existing lawful `edit_group` path,
  approval invalidation and material-edit restrictions. No generic schema editor
  or new revision contract was added.
- **Research Library** shows readable candidate search rows (name/type/match),
  this session's actually admitted records/relations, readable record
  attributes/evidence/revisions, relation details and exact source navigation.
  Search coverage now names searched fields/modes and unsupported modes.
  Known-ID lookup and raw details are collapsed advanced controls.
- **Research Notes / Library** source viewers show original/current revision,
  recorded time, correction reason, base revision, and previous/current source
  revision buttons using existing public source reads. No correction,
  supplement or re-proposal action is exposed as working functionality.

## 4. Implemented bilingual behavior

- A toolkit-neutral resource dictionary in `prims.ui.common.i18n` provides
  English and Simplified Chinese (427 keys each, parity checked) for navigation,
  headings, buttons, labels, help/workflow guidance, statuses, known typed error
  explanations, known scientific category/attribute/relation/role/evidence
  labels, synthetic/simulation limitations and diagnostic explanations.
- `Localizer` has a deterministic fallback and preserves unknown spellings
  honestly; unknown catalog entries are presented as unrecognized/other with raw
  catalog keys available in the advanced panel rather than invented translations.
- Exact scientific content, user comments, source quotes, units, symbols,
  identifiers and catalog keys are not automatically translated. The underlying
  store and scientific state are unchanged by a locale switch.
- The language selector is in the workspace header. Switching language rebuilds
  only visible presentation resources while preserving drafts, selected group/
  item context, acknowledgment selections, toggled advanced state and session
  feedback state. It performs no service call and submits no operation.
- Locale preference is session-only; no settings persistence infrastructure was
  added. No network translation or new dependency was used.

## 5. Automated verification

Run on the RP01 implementation tree (commit `fcf81f9`, tree `666ba85…`) with an
external synthetic lab root:

| Suite | Result |
|---|---:|
| WP01 retained | **556 PASS** |
| WP02 retained | **487 PASS** |
| WP03 retained | **20 PASS** |
| Governance retained | **55 PASS** |
| Integration retained | **25 PASS** |
| WP06 (all, including new RP01) | **24 PASS** |
| Total | **1167 PASS** |

All **1160 prior test IDs** are retained (1,143 pre-A01 retained + 17 original
A01 WP06 tests) and **7** focused RP01 tests were added. No existing test was
deleted or renamed. Two old WP06 presentation assertions were updated to match
human-readable/localized output (the capture refusal message and readable record
type label); their refusal/no-write/exact-content safety assertions remain. No
old safety assertion was weakened.

New RP01 focused coverage in `test_workspace_researcher_refinement.py`:

1. Bilingual navigation/scientific labels, typed value/quantity/unknown/
   actor/interval rendering and known error localization.
2. Actual proposal groups rendered readably in both locales with exact source/
   quote preservation, blocked honesty, duplicate review notice, hidden by
   default technical IDs/digests and advanced raw preservation.
3. Historical source revision displaying recorded time, correction reason, base
   revision, exact text and previous/current navigation, including Chinese switch.
4. Locale switching preserving drafts, selected group/acknowledgment, session
   comments/responses and full controller snapshot unchanged.
5. Human Review default view, collapsed advanced details, blocked state and
   duplicate review notice in the real Tk widget path.
6. Selection-based feedback targeting for proposal/group/attribute/activity,
   exact Chinese comment preservation, and lawful readable activity-name editing
   through the real service/controller path.
7. Research Library readable search, session admitted items, coverage display
   and collapsed known-ID/raw controls, plus real approval/admission navigation.

Additional checks on this tree: `scripts/context.py validate` **OK: 30
requirements, 12 decisions, 19 tasks** (structural only); `DS-12 --phase
final_r1_plan` accepted with no holds; `R1-I01`/`R1-I02` no holds
(authorization not assessed); explicit hard-link alias refusal **PASS**; existing
CLI demo **DEMO_OK**; frozen interface/schema/historical receipt tests retained.

## 6. Actual launch and Owner handoff

### Commands (repository root, Windows PowerShell)

```powershell
cd E:\Development\PRIMS-WT\03-engineering
$env:PYTHONPATH = "product"
& "C:\Users\43461\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" -X utf8 product/tests/wp06/launch_workspace.py --dev-root C:\Temp\prims-wp06-owner
```

- A new external `--dev-root` creates a fresh synthetic store; rerun the same
  command with the same root to reopen that exact store.
- `--new` refuses to overwrite an existing store. Use another root for a fresh
  demonstration.
- Language selector: **English / 简体中文** at the top; the default is English
  and the choice is session-only. Advanced controls are collapsed by default.
- Supported fixture note remains exactly:
  `Synthetic note: Instrument ALPHA measured Specimen BETA once; the signal looked noisy.`

### Actual launch result

- **Automated controller/worker tests:** PASS (retained A01 tests).
- **Automated Tk widget tests:** PASS (A01 + RP01 tests, withdrawn-root real
  controller/store flows).
- **Actual visible Tk launch:** EXERCISED on this Windows host (Tk 8.6). Real
  launcher with a fresh external root, `--auto-close-ms 1200`, exit 0; the same
  command reopened the same store and exit 0. This is an automated visible smoke
  launch, not a human Owner session.
- **Human Owner interactive operation / re-acceptance:** **NOT_RUN** — Owner
  performs the sequence below.

### Owner interaction sequence — English

1. In **Research Notes**, type/save synthetic notes (try mixed Chinese/English
   and line breaks); open a saved note and inspect readable source details.
2. Switch **English / 简体中文** at the top; confirm the navigation, labels and
   help change while drafts and selected scientific context remain.
3. In **Review & Organize**, capture the supported scenario and request the
   synthetic fixture proposal; inspect the readable groups, exact source quotes,
   evidence, unresolved information and blocked/duplicate states.
4. Select a group and an activity/object; observe the feedback target auto-fill;
   add a comment, simulate the batch reply and confirm it is clearly simulated,
   session-only and unapplied.
5. Use the readable summary or object-name editor; confirm the new revision and
   approval invalidation rule. Advanced JSON remains collapsed.
6. Confirm one eligible group, then explicitly commit it to the library as a
   separate action. See the blocked group's honest state.
7. In **Research Library**, search candidates, open admitted items, inspect
   attributes/evidence/revisions/relations, and follow a source reference back
   to the exact source. Expand advanced controls only if known IDs/raw details
   are needed.
8. If a corrected source exists, use the source viewer's previous/current
   revision actions and inspect recorded time, correction reason and base
   revision. No correction/supplement write action is offered.

### Owner interaction sequence — 中文

1. 在“科研记录”输入并保存合成笔记（可含中英文与换行），打开已保存笔记查看可读的来源信息。
2. 在顶部切换 **English / 简体中文**，确认导航、标签与帮助文字变化，同时草稿和已选科研上下文仍保留。
3. 在“智能整理”选择受支持场景并请求合成示例提案；查看可读的分组、确切原文引文、证据、待澄清信息以及受阻/重复提示。
4. 选择分组和活动/对象，确认反馈目标自动填充；添加评论、模拟批量回复，确认其明确标注为模拟、仅限当前会话且未应用。
5. 使用可读的摘要或对象名称编辑，确认新修订与确认失效规则；高级 JSON 默认折叠。
6. 确认符合条件的分组，再以单独操作显式入库；查看受阻分组的诚实状态。
7. 在“科研资料库”搜索候选、打开本次会话入库条目、查看属性/证据/修订/关系，并从来源引用追溯到确切原始文本；仅在需要已知 ID/原始详情时展开高级控件。
8. 若存在已更正来源，使用来源查看器的上一/当前修订操作，查看记录时间、更正原因和基础修订；本界面不提供更正或补充写入功能。

## 7. Known limitations and deferred work

- Locale is session-only and default is English; no new settings persistence,
  network translation, automatic scientific translation or new dependency.
- Scientific content, source quotes, identifiers, units, symbols, user comments
  and catalog keys are preserved; unknown catalog labels fall back honestly and
  raw values remain in advanced details.
- No new source-correction, supplement, re-proposal or historical-evolution
  workflow was implemented. The full late-information evolution contract remains
  U1-B01 work; old sources and admitted records are never overwritten or
  silently changed.
- No durable pending-review discovery queue, historical proposal revision
  browser, approval-ID rediscovery, full blocking diagnostics, durable feedback,
  durable editor-draft persistence, full graph/relationship listing or full
  record inventory was added or faked. Known-ID/raw access stays in advanced
  controls.
- PySide6 activation, real provider/network/AI, real research data, spending,
  `/8`, L2, I-2, release capability and broad Foundation review remain out of
  scope. R01/R02/WP02/WP03/I-2/later U1-B01/A1-P01 deferred obligations remain.

Active implementation effort for this bounded refinement was approximately
14 minutes of wall-clock work (session clock 17:05–17:19 JST), including
inspection, bilingual/readable implementation, focused tests, full regression,
actual visible Tk smoke and documentation.

**Disposition: READY FOR OWNER INTERACTIVE RE-ACCEPTANCE — R1-U1-A01-RP01.**
