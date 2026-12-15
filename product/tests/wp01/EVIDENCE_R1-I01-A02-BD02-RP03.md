# R1-I01-A02-BD02-RP03 | Existing Store commits

## Settlement matrix fixed before implementation

A is committed by the Store. B has the same scoped capture ID but different
canonical bytes. Each lookup requires a matching Store, instance, lineage,
domain and actor, and current authority. No local copy of A is assumed.

| Observation | Checked transition | Publication failure or restart | Claim |
|---|---|---|---|
| Verified completion, equal payload | Acknowledge original receipt | Preserve commitment, repeat authorized lookup if publication fails | J-S01,02,04 |
| Verified completion, different payload | Record conflict attention for B without exposing A | Keep conflict and reconciliation guidance on failure. One successful lookup settles B. Repeat lookup is safe. Replay A through Store | J-S01,02,04 |
| Verified absence | Only the unambiguous original owner can retry explicitly, absent contrary evidence | Retain binding, no automatic retry, repeat lookup after failed publication | J-I01–05,08 |
| Unknown or incomplete | No settlement | Unresolved intent remains isolated | J-S05 |
| Malformed, contradictory or unverifiable | No acknowledgment, conflict or retry | No release on reopen | J-S05 |
| Read denied | No protected result or transfer of ownership | Restore authority, then repeat lookup | J-S03,05 |
| Wrong binding | Refuse recovery before lookup | Retain previous history | J-S03,05 |

For B, exercise normal, ENOSPC, short write, sync error, readback error
and final size-check error, plus denial without a file fault. A visible line cannot prove sync.

## Scope and provenance

Claim R1-I01-A02 at main `2b26e4e2c7aca66c7ea006ac49471d610f760cb2`,
blob `63d5b3c837e5e461dcb536210996c8859bfce28e`, authorizes BD02-R03-01
only. DS-09 §3.3 and J-I06 govern replay. Interface wp01-i1/5 remains unfrozen.

| Revision | Commit | Tree |
|---|---|---|
| Reviewed candidate | `f08ed0d8317149b15afd5abee6fb86e8be26b163` | `c8e905320f137d8b99657293424270090178ba95` |
| Tested direct child | `b6a73516b6848564d51e23879002e2b718ffcfdc` | `79ff2ad0e1702d602c6f7c662bd373218001d853` |

The existing checkout retained stale detached metadata at `a0ef01e`.
An independent index built from the reviewed tree showed no differences or
extra files before editing. Native Git could not resolve the remote host.
GitHub readback verified main and the branch, the implementation parent,
the two changed blobs and their exact contents. The GitHub tree matched
the independently computed tree. The final child adds only this report.
The handoff records final IDs and post-publication verification for
`task/R1-I01-A02-kernel-boundary`.

## Reproduction and correction

On the untouched baseline, a synthetic Store committed A outside the journal.
The first CLI capture of B returned conflict (exit 3), or denial (exit 4)
with read revoked. After restoring read where needed, two fresh CLI processes
reconciled B before any local staging of A. All six pairs returned unknown
(exit 6). A normal conflict needs no reconciliation, so its extra lookups
serve as a control.

| Initial B marker or access | Baseline first exact A | RP03 two lookups of B | RP03 first exact A |
|---|---|---|---|
| Normal | Original receipt | Conflict twice | Original receipt |
| ENOSPC or short write | Unknown, exit 6 | Conflict twice | Original receipt |
| Sync or readback error | Original receipt | Conflict twice | Original receipt |
| Read denied then restored | VAL_INVALID, exit 3 | Conflict twice | Original receipt |

On the baseline, the rejected exact A staged the missing request. Only then
did B resolve to conflict in the denial case. No scenario changed the original
commit. Fresh SQLite connections checked source text and revision, payload
digest, operation scope and state, receipt, commit sequence, log and seal.
Snapshots around each business phase excluded deliberate grant transitions.

- `product/prims/service/capture.py` retains the exact binding gate and fresh
  authorized Store lookup. The Store verifies receipt integrity and effects.
  The journal checks the completed envelope, operation ID, receipt fields,
  source ID, revision, UTC timestamp, committed status and consistent digest
  before comparing with the draft. This removes the local sibling search.
  Occupancy cannot provide a receipt or grant authority.
- Conflict attention now uses the same sync and readback before delimiter
  publication as other records that enable replay. Failed publication keeps
  the conflict code and recovery IDs. A fresh authorized lookup can publish
  again even after a failed size check left a complete line visible.
- `product/tests/wp01/test_journal_rp02.py` extends the existing binding
  fixture. The two new targeted tests passed separately and cover the six
  scenarios above, five wrong binding fields, 16 invalid or incomplete
  views, a receipt integrity error, repeated publication faults (sync,
  readback, delimiter and final size check) and read revocation after
  settlement. Fault helpers require actual hits. The baseline used readback
  as its last attention check because it had no separate delimiter step.
- `product/tests/wp01/EVIDENCE_R1-I01-A02-BD02-RP03.md` is this report.
  No Store, CLI, kernel, protocol version, public signature or DDL change.

## Regression evidence

Windows, CPython 3.12.16 and SQLite 3.54.1. Synthetic fixtures only.
The two full suites ran once each. Subsets overlap.

| Check | Observed result |
|---|---|
| WP01 discovery | 503 run in 168.597 s, 502 passed, 1 skipped, zero failures. Prior 501 test entries retained |
| BD-T09, BD-T11, CO-1, RP01 and extended RP02 Journal subset | 47/47 passed within WP01, including both RP03 tests |
| Transaction outcomes | 15/15 passed, three paths by five faults |
| Journal history | 9/9 original scenarios, 17/17 additional faults and three marker sync cases passed |
| R02 controls | Both binding regressions, all three terminal publication cases, lawful absence retry, distinct IDs, capture-only first write and ambiguous legacy isolation passed |
| Historical RP02 probes | 51/51, zero defects, output matched R03 |
| Governance | 55/55 passed in 20.562 s |
| Context | Validation passed for 30 requirements, 12 decisions and 19 tasks. R1-I01 proposed, no prerequisite holds. Main A02 claim controls authority |

Recomputed physical schema
`sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
and historical admission receipt
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`
match the required values.

Hard-link creation returned PermissionError, WinError 5. Alias refusal remains
**NOT_RUN**. Restarts used fresh CLI processes. Storage faults were injected.
Physical power loss, large benchmarks and installed acceptance were **NOT_RUN**.
The same local cooperating-writer restriction applies. No mixed-version or
multi-host guarantee. Prior independent closures, 16 passing BD-T criteria,
seven passing J-I invariants and deferred obligations remain in place.
Pending independent BD02-R04 on J-I06, J-S01–05 and BD-T11/CO-1 interactions.
No self-acceptance, interface freeze or integration.
