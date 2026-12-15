# R1-I01-A02-BD02-RP02 | Persistent operation binding

## Transition matrix fixed before implementation

Scope is store, instance, lineage, domain, actor, capture and operation ID.
A is the original draft and canonical request digest. B is a different draft
with equal or changed payload. Eligibility is per draft. Only the authorized
Store can establish database outcome. Every row applies after reopen too.

| Checked history and event | Allowed transition and observable result | Claim |
|---|---|---|
| Fresh v2, no intent | Stage is inert. First complete intent before callback binds A regardless of staging order. Failed intent makes zero calls. | J-I01,07,08 |
| A intent or unknown, any B | Block ordinary submission and replay for that scope. Require authorized lookup. | J-I01,04,08 |
| Authorized absence or verified no effect | Permit explicit retry of A only, preserving bytes and ID. No automatic resend. | J-I03,04 |
| A denied or binding mismatch, including within a replay batch | Attention keeps A bound. No B callback, even if authority returns or B predates A. Independent IDs continue. | J-I02,04,07 |
| Correct binding and restored authority | Explicit reconciliation of A. Absence permits A retry. Matching completion returns the Store receipt. Denial or insufficient evidence cannot transfer the ID. | J-I03,05 |
| Confirmed commit | Preserve A. Store checks current rights on replay. Equal request returns the same receipt, changed request conflicts without writing. | J-I06 |
| Terminal write or final check fails | Keep known business truth and original IDs. Allow repeat authorized lookup and checked publication even when ack, retry or attention is already visible. | J-I05,08 / R02-02 |
| Legacy indeterminate, including several possible originals | No ordinary replay. A unique candidate needs authorized lookup. Absence alone cannot select among ambiguous originals. Matching completion can be verified. | J-I08 |

## Candidate and scope

Implementer evidence for BD02-R03. Authority is claim R1-I01-A02 at main
`5c34c97555d3e76d36a7bd77ea906ec4575b420f`. Interface wp01-i1/5 remains unfrozen.

| Revision | Commit | Tree |
|---|---|---|
| Reviewed baseline | `b9e588a6a01e844359b3cab5bc00be0fffe193bb` | `bc4a17e5175a6f514e68414178e51f3dcfd25fb0` |
| Tested implementation, direct child | `3ae4c363d9cf4cfc0f3aff00fc5327317d155dc3` | `668bf6d511451f27829a9735e83408de37e70cab` |

The final candidate adds only this report to the tested implementation.
The handoff records the resulting commit, tree and live branch verification
for `task/R1-I01-A02-kernel-boundary`. The reused checkout retained detached
RP01 metadata at `a0ef01e`. Before editing, comparison using a separate
baseline index verified all files against the reviewed revision with no
extra untracked paths. Native status still includes prior RP01 changes.

Changed paths under `product/` are `prims/service/capture.py` (history,
submission, replay and reconciliation), `prims/cli/main.py` (typed conflict),
`tests/wp01/test_journal_rp01.py` (publication fault coverage),
`tests/wp01/test_journal_rp02.py` (regressions) and
`tests/wp01/EVIDENCE_R1-I01-A02-BD02-RP02.md`. No kernel, schema, wire
format or journal lock change.

## Reproduction and repair

- **BD02-R02-01.** On the reviewed baseline, A had an uncertain pre-commit
  result. A CLI capture staged B under the same ID. Authorized absence
  enabled retry of A. Both revocation and a mismatched caller moved A to
  attention. Ordinary replay after restoration wrote different-B in both
  cases. The paired control without denial wrote original-A. The repaired
  history fold retains the first intent's draft and digest. Both replays
  now leave the Store unchanged. Explicit reconciliation and replay commit
  original-A exactly once. Tests also exercise equal siblings, reversed
  staging order, batch denial, distinct IDs, capture-only authority, denied
  lookup, ambiguous legacy history and lost sibling conflict publication.
- **BD02-R02-02.** Final size-check errors after the line terminator on
  acknowledgment and retry, plus an attention sync error, each produced
  reconciliation guidance followed by CLI exit 3 (`VAL_INVALID`) on the
  baseline. All three recovery commands now work in fresh processes with
  appropriate authority. A readable terminal line cannot prove sync success.
  Reconciliation checks the binding, performs a fresh authorized lookup and
  repeats checked publication. Commitment stays committed and uncertainty
  stays unknown. A verified sibling conflict returns `CAP_OPERATION_CONFLICT`.
- Oracles use fresh CLI processes, callback observations, fault-hit assertions
  and separately opened SQLite snapshots. The positive checks recompute the
  request hash with the standard library, join operation, source, receipt,
  commit log and seal, verify IDs, text, revision and sequence links and run
  foreign-key checks. They do not use the journal eligibility predicate.

## Regression results

Windows, CPython 3.12.16, SQLite 3.54.1, synthetic fixtures only. Counts overlap.

| Check | Result |
|---|---|
| BD-T09, BD-T11, CO-1, Journal RP01 and RP02 | 45/45 passed |
| Original transaction faults | 15/15 passed |
| Original journal cases and additional faults | 9/9 passed, 17/17 passed (5 intent, 6 acknowledgment, 6 retry), 3 additional marker sync faults passed |
| Full WP01 discovery | 501 run, 500 passed, 1 skipped, 0 failed. All 491 prior test names retained |
| Historical RP02 probes | 51/51, zero defects |
| Governance discovery | 55/55 passed |
| Context validation and R1-I01 status/check | 30 requirements, 12 decisions, 19 tasks, no prerequisite holds |

Recomputed physical schema `sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
and historical admission receipt `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`
both match. Prior independent BD-T01–T17 evidence stands. BD02-R01-01 remains closed.

## Limitations and disposition

Hard-link creation returned WinError 5. Alias refusal was skipped and is
**NOT_RUN**. The supported model remains cooperating local clients sharing
one journal and its writer lock. Process restarts were real. Injected faults
do not test physical power loss, device behavior or loss of synced history.
Those checks and the large benchmarks were **NOT_RUN**. All RP01 deferred
obligations and release gates remain. Awaiting independent BD02-R03.
No acceptance, freeze or integration.
