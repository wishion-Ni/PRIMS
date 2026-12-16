# R1-U1-B01-A01 | Workspace discovery candidate

Implementer evidence for targeted independent acceptance. Synthetic DEV only.
This is a separate read port. RP01 remains provisional and no WP06 screen has changed.

## Provenance

| Revision | Commit | Tree |
|---|---|---|
| Accepted L1 | `c50c83a10459daac429dce0c1f5d540fd2d1e315` | preserved |
| Frozen wp01-i1/7 | `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8` | `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1` |
| RP01 first parent | `91461bf2f3cf3153c545618f29f08d41bf450865` | `e18f9a7a585152bdc89b4e191272e07ca83dbebb` |
| Main second parent | `2dc9a0da487b313a423ed0b70cd0ba582918b245` | `01a428c209106c0409812984de58dddb886182fc` |
| Governance merge | `f9a49c894cafb3c74500c1f53685ec22b0ccfc77` | `1ab3ebf6aa677f2af2c13253bfd583082c4d9ccf` |
| Tested implementation | `24c0823e305c9f70af114b6981a516502995718f` | `6c703c385def77614216217a8a29a43e4b791e2a` |

Main changed only the claim blob to `3690eeed1a75112ab0ef99b31a52f663913a62c8`.
The merge preserves every RP01 product byte. Its child adds workspace_query.py and
test_workspace_query.py. The next child adds only this evidence. The handoff pins that
final commit and tree on `task/R1-U1-B01-A01-workspace-read`.
Existing clean Foundation implementation Git objects supplied the snapshot. Prior local
edits stayed untouched. The combination of a byte-verified test export, temporary bare
object cache for Git-backed governance checks and remote Git objects avoided creating
a Project or worktree. No review checkout was used.

## Candidate contract

Construct `WorkspaceReadPort(facade.store)` in service composition on the facade's thread.
Each call uses a new coordinated read transaction, with current domain-scoped read,
propose and review together, on an active primary. Missing permission or an invisible
source/revision raises uniform denial. Policy holds remain errors. Never convert errors
to complete empty pages. No cached access rights or session-owned task list.

- `list_workspace_sources(actor, domain_id, after_seq=0, limit=50)` returns
  `Page[WorkspaceSource]` (maximum 200). Rows are ordered by first durable recording
  sequence and source ID. Each row contains the current revision, channel/mode, original
  capture literal/time and clock status, first and current recording UTC and sequence,
  base revision, correction reason, saved/corrected state and bounded preview. Manual
  structured entries have no preview. Show them separately, with original evidence via
  get_source. Identical text and JSON-looking quick notes keep independent identities.
  has_request and has_proposal refer only to this revision. The two latest_prior_source_revision
  fields identify earlier revisions with requests or proposals. They do not enumerate history.
- `list_source_requests(actor, domain_id, source_id, source_revision, after_seq=0, limit=20)`
  returns `Page[WorkspaceRequest]` (maximum 50) for exactly that source version. Rows carry
  request ID and sequence, pinned/current source revisions, source_changed, attempt ID/state,
  terminal outcome and typed error if any, proposal ID/current revision if present, and a
  tuple of WorkspaceGroup (ID, key, generation, state and stored validation). Groups are
  ordered by key. The request's stored_validation summarizes persisted evidence for this
  proposal revision or response. No live revalidation or O-4 resolution. No raw diagnostics,
  claimed-only holds, provider bytes, disclosure, contexts, hashes or approval IDs on pages.
- Each Page contains items, next_after_seq, has_more and complete. Pass the returned
  Cursor(seq, identity) unchanged for the same selection. Integers exclude a whole sequence.
  Complete means no more rows after the given position in this transaction. Start again
  at zero for status refresh. No snapshot guarantee across calls.
- `recover_active_approval(actor, domain_id, request_id, proposal_id, proposal_revision,
  group_id, review_generation, group_digest)` returns only `ApprovalReference(approval_id)`.
  Supply the exact open_review selection. Also requires current admit and the approver's
  current review authority. Checks current source, proposal, binding, generation, group,
  active unconsumed approval, lineage/instance, pins, payload, acknowledgment and digests.
  A historical approved status is distinct from a recoverable reference. The reference
  conveys no admission right. admit_group remains responsible for all write-time checks.

### State and cost

Saved without request, prepared, dispatched, response_received without settlement,
not_sent, timeout, unknown and cancelled are distinct. Dispatched records a past handoff,
never provider liveness. No automatic resend. Settlement is independent (not_sent, held,
rejected or committed). Committed here means proposal persistence. A proposal may have
valid and blocked groups together. The review helper derives pending_review, deferred,
blocked, rejected, approved and admitted individually. Admission is never inferred from
the attempt. Stored validation describes a historical check.

SQLite query plans on synthetic /7 data showed source_capture_order and indexed revision
lookups. Both pages can examine the domain's requests because /7 lacks a source-revision
request index. The bounded request page loads current groups together (V1 cap 16 per
proposal). The exact /7 deferred-decision lookup is batched into one scan per nonempty
proposal page. The remaining helper reads are indexed point/max queries per group.
This optimization depends on the pinned helper query. A focused trace guards against
repeated deferred scans. No new index, persisted projection or fixed latency claim.

## Separate finding B01-SC-01 | P1 | DS-09 §3.5

Existing write services allow stale approval and admission after a proposal has been
persisted. This affects the future correction workflow. It is outside this read change.
Run the five `test_correction_*` cases in tests.wp01.test_workspace_query. Each uses
a real DEV store, the existing synthetic fixture and an explicit revision 2 correction
replacing the measurement text. Prior source rows and receipt rows remain byte-identical.

| Correction point | Observed behavior |
|---|---|
| Before dispatch | REQ_CONTEXT_STALE, not_sent, zero fixture deliveries, no proposal. A new explicit revision 2 request is separate. |
| After response storage, before validation | response_received plus held / REQ_CONTEXT_STALE, one persistent hold, no proposal. |
| After proposal, before approval | Reopen revision 1 after correction. Still pending_review. decide_group approves and admit_group commits against revision 1. |
| After approval, before admission | The stored approval remains active. Submitting the original approval directly succeeds. |
| After admission | Existing admission survives. Original receipt replays exactly, anchors remain on revision 1. |

For the two stale write paths, run joint.commit_response with one measure_group, then
correct before open_batch or immediately after joint.decide. Use joint.admit with the
original selection. Both paths create one record and two relations. Restart still shows
the admitted group pinned to revision 1 alongside current source revision 2. There is
no automatic supersession on review. A corrected observation can therefore be followed
by new records based on obsolete evidence. These tests characterize the pinned behavior
and must be revisited under the later evolution decision. The read port signals the change
and refuses stale approval recovery. It cannot prevent direct writes through other services.

## Verification and handoff

One combined regression on the tested files. Compared discovered RP01 IDs with the
verbose execution logs for each suite. All 1167 prior IDs present, 13 additions,
1180 cases total, 1179 passed, zero failures or errors, one environment skip.

| Suite | Passed | Skipped |
|---|---:|---:|
| WP01 including all 13 new cases | 568 | 1 |
| WP02 | 487 | 0 |
| WP03 | 20 | 0 |
| Integration | 25 | 0 |
| WP06 including withdrawn Tk tests | 24 | 0 |
| Governance | 55 | 0 |

The existing test_hardlinked_database_alias_is_refused skipped. Independent synthetic
hard-link creation returned PermissionError (WinError 5) in both available test locations.
Alias refusal NOT_RUN here. No change to that code or test. The new tests cover duplicate
and manual captures, exact historical pages, limits, mixed states after restart, active
reference matching/refusal, edit and reopen, domain isolation, grant revocation, no raw
response fields and all five correction points. Store observations include total_changes,
schema, full receipts, commit log and integrity results before and after discovery.

Context validate passed (30 requirements, 12 decisions, 19 tasks). DS-12 final_r1_plan
accepted, R1-I01 and R1-I02 proposed, no prerequisite holds. The helper does not index
R1-U1-B01 separately. The exact registered claim and Owner dispatch govern this extension.
R1-I01 packet at the implementation commit had 21 matching SHA-256 fingerprints and 21
verified Git blob identities. Frozen interface, schema and receipt verification passed
in integration and direct recomputation.

- Interface `wp01-i1/7`
- Schema `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d`
- Historical admission receipt `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`

Approximate elapsed effort through evidence preparation was 13 minutes, including
fixture checks and the combined regression. No broad audit or release benchmark.

After targeted independent acceptance and a separate WP06 claim, inject the port into
the workspace adapter. Refresh after reopening or saving. Keep ordinary saved notes
visible even without requests, separate structured sources, page the selected revision's
requests and route proposal selections to open_review. Surface historical status and
source_changed prominently. Keep changed-source reviews historical pending a control
decision. Treat denial, incomplete coverage and unknown outcomes explicitly. Never
automate a resend or admission. No private UI SQL or correction controls.

All pending L1, WP06, HR and evolution obligations remain. No new write path, provider,
real data, spending, dependency, schema or frozen contract change, /8, I-2, L2 or release.

**READY FOR TARGETED READ-ONLY WORKSPACE CONTRACT ACCEPTANCE**
