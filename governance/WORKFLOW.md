# Workflow & authority (candidate)

## Single source of truth
Git accepted baseline is the project authority; task branch/PR contains proposed changes. User intent is source, requirements are versioned interpretations, accepted ADRs are design authority. Task registry is authoritative state; PR/CI/commit are evidence, not duplicate task state. README and any generated status/handoff are views. Raw discussion is retained privately outside the public repository as provenance, not automatically accepted. Public-safe intent summaries preserve stable source IDs; see publication policy. If records conflict, stop affected action and propose explicit correction.

## Handoff and task protocol
A task has ID, objective, required IDs, dependency IDs, allowed scope, risk, acceptance, owner/attempt (when claimed), baseline HEAD, evidence, state, next action. Only one active writer per task/shared contract; use separate branches/worktrees for independent scopes. Reserve claim through a serialized coordinator or reviewed registry update before work, verify freshness before merge. No automation is installed in v0.1; manual control is required. Offline tasks may continue on known snapshot but cannot claim current global status or merge before reconciliation.

States: proposed -> ready -> in_progress -> review -> accepted; review -> revision -> review; any active state -> blocked/deferred with reason; resume after recorded resolution. Accepted requires review and merged/integrated evidence appropriate to the task (or explicit design acceptance), not just author claim. No silent scope growth. Each state change recorded in Git; no simultaneous conflicting updates. Task IDs persist even if task canceled.

At start, checkpoint, scope conflict, review submission, acceptance and handoff, refresh state (or record offline) and record exact revision, completed/pending, tests pass/fail/not_run, blockers, next action. No stale summary is authority. New session needs bootstrap + current task + relevant original source; model switches do not require re-reading whole history.

## Risk and stop rules
- Fast: small UI/text/template change, automated checks, normally 0–1 revision; no cross-boundary operations.
- Standard: scoped implementation + independent review where needed; normally at most 2 revisions.
- Critical: data integrity, migrations, restore, deletion, sync, security, permissions, external transmission; independent design/implementation review and relevant negative tests; after 3 revisions reassess approach. Unresolved blocker must prevent affected release.
- Research: bounded exploration (typically 1–2 prototypes), then choose/defer; no endless comparison.

Review issues: P0 = loss/leak/irreversible damage/authority violation; P1 = unmet acceptance/core function; P2 = nonblocking defect with safe workaround; P3 = optimization. P0/P1 block affected task; P2/P3 go to backlog with rationale. Review cites specific requirement, file/line or reproducer and severity. Scope freeze at task start; a new essential requirement is separately approved, not silently imposed. On repeated failure of same issue or exhausted budget: checkpoint, identify root cause, change approach, split, defer or escalate. No auto-pass for budget exhaustion. Reopen accepted decision only on new evidence, changed requirement, or explicit user direction; record replacement.

## Evidence, learning and reporting
Record meaningful lessons as problem/cause/rule/applicability/evidence; prefer executable regression test, validator or safeguard over prose. Keep confirmed experience separate from design precaution. Promote reusable rules to policy or ADR only through review. Avoid duplicate summaries; measure time to first usable workflow, coverage of must-have requirements, rework, unresolved blockers, human attention. Do not invent numeric metrics.

## Approval and release
The user approves major goals/scope, external data transfer, paid spending, real data operations and high-impact architecture changes. Routine scoped implementation can proceed under explicit delegated task authority. No current blanket authorization. Production code/data are separated; release requires offline core verification, non-destructive data registration and backup/restore. Unknown permission = do not access or transfer. Never expose research data to an unapproved model.

## Development delegation refinement (owner direction; candidate implementation)
Prefer task-level authorization for routine code changes/build/test within isolated development scope instead of repeated approvals for each safe command. Synthetic fixtures may be freely reset under that scope; actual host/sandbox capabilities must be checked. Separate development and real-use authority. Critical gates, public repository safety, approved dependencies/network scope, no new paid spend, and explicit authorization for real-data operations/external disclosure remain unchanged. A development blocker should trigger diagnosis and scoped recovery, not a blanket policy bypass. See I09 and DS02_VERSION_AUTHORITY.md §10; no current global permission change or production implementation authorization.
