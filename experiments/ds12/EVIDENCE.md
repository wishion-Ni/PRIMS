# DS-12-A01 — first checkpoint evidence (implementer record, not review or acceptance)

Status: the CLI vertical slice and the optional minimal Tk screen work, and their automated tests pass on one Windows host. The Tk screen was added after the first checkpoint, and both live on the same branch. A targeted hardening pass followed, committed as `d826b0199675689cfa4bcde24e0079cd13e794dc`. A diagnostic logging foundation came after it (see "Targeted hardening" and "Observability supplement" below). This is an implementer claim; independent review has not run. DS-12 remains `proposed`, `final_r1_plan` stays HELD, and nothing here is self-accepted.

## Identity and authority
- Task/attempt: DS-12 / DS-12-A01, package B (Claude Core). Branch: `task/DS-12-A01-exploration`.
- Claim source: `development/ACTIVE_CLAIMS.json` on `coordination/r1-development-bootstrap` @ `7caf97293e1a2c52d05f0b074c105878eaef0d28`, `claim_state: reserved_authorized`. Also read from that commit: `BATCH_AE_DISPATCH.md` §B, `DS12_EXPLORATION_DRAFT.md` (technical scope only; authorization and model superseded) and `DS12_PREFLIGHT_RECEIPT.md`.
- Baseline and initial HEAD: `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388`. Before the switch, the remote task branch was at exactly this commit and the worktree was clean and detached. A local tracking branch was then created; no existing branch or worktree was overwritten. Accepted main is `80fc6efb…` and was not touched.
- Allowed path: `experiments/ds12/` only. No other repository path changed.
- Executor model: Claude Opus 5.5 in Claude Code. The reasoning-effort tier ("High") and the remaining subscription quota cannot be verified from inside the session, so both are recorded as unknown. No provider API, product AI call, DCO, paid service or dependency was used.

## Sources consulted (SHA-256 of working-tree file at baseline, matching the `context.py build DS-12` manifest where listed)
| Source | SHA-256 |
|---|---|
| architecture/DS02_CAPTURE_ADMISSION.md | fa1bb14294d89edee021243481dd3092e55db37b7b509f86b65396af36434133 |
| architecture/DS03_DS11_R1_IMPLEMENTATION_PROJECTION.md | 379c2c33aedd475d1618afcd4d029f1c3ee7228cf41fceef82691b3607099296 |
| architecture/RESILIENCE_IMPLEMENTATION_CONTRACT.md | bc5a8e45ed5f2746170cce9b21d6c93ff476be46f6bc26bc88a0c21df074ae33 |
| architecture/ENGINEERING_IMPLEMENTATION_CONTRACT.md | 6f057c63e82588dfc40a4bea7ec7486728c293b2e647d3418e38a2ba3b887918 |
| architecture/DS02_VERSION_AUTHORITY.md (fingerprint only; §10 not re-read in full) | 7d12868f837a1b73bd10edc4f64c1d6a6744534fe984e6cf38ccbca1ec6c31c6 |
| architecture/DS11_LOCAL_STORE_WRITER.md §§2–4 | 3d59a5c914a090ac06d50bd203700c930ed5bb875ee56a3b926f3dc627fc82c4 |
| architecture/DS11_BACKUP_RECOVERY_MIGRATION.md §§4–5 | 1d5abd5c95b57da60f5972710404dc085aec49a6b3dc9c1e5819e67ac62a87c5 |
| architecture/DS03_FILE_IDENTITY.md §§1–5 | b005cd9b2abba885b51f19534e3249dabe9c481686fba8df24e96db4bf8a1071 |
| AGENTS, WORKFLOW, RESOURCE_POLICY, PUBLICATION_POLICY, PROJECT_SCOPE, IMPLEMENTATION_CORE_CONTRACT | embedded in the DS-12 packet (fingerprints in packet) |

## Environment (sanitized)
Windows 11 host, uv-managed CPython 3.12.16, bundled SQLite 3.54.1, `-X utf8 -B`. All files are read and written with explicit UTF-8. Generated stores, backups, restores and logs live in a separately designated synthetic runtime directory outside the repository. Its path is withheld under the publication policy. Every test and demo creates a fresh run subdirectory there.

## Commands and results (actual)
| Command (from repo root unless noted) | Exit | Result |
|---|---|---|
| `uv python find 3.12 --managed-python --no-cache` | 0 | interpreter found |
| (in `experiments/ds12`) `python -X utf8 -B -m unittest discover -s tests -t tests -v` with `PRIMS_DS12_RUNTIME` set | 0 | 72/72 pass, 0 skipped (CLI checkpoint, commit 53a2776) |
| same, after adding the Tk screen | 0 | 82/82 pass, 0 skipped (10 Tk tests; hidden root plus a real `ui` subprocess launch) |
| same, with `PRIMS_DS12_RUNTIME` unset (system temp fallback) | 0 | 71/71 pass (run before the raw-note search test was added) |
| (in `experiments/ds12`) `python -X utf8 -B -m prims_ds12 demo --runtime <external>` | 0 | demo_complete |
| per-command CLI sequence (init, add-object, capture, candidates, request, fixture-respond, approve, admit ×3, query, search-notes, backup, restore-inspect, status), each a separate process | 0 except the deliberate conflict, which returned 3 | as expected |
| `python -X utf8 -B scripts/context.py validate` | 0 | OK: 30 requirements, 12 decisions, 13 tasks |
| `python -X utf8 -B scripts/context.py check DS-12` | 0 | ordinary readiness |
| `python -X utf8 -B scripts/context.py check DS-12 --phase final_r1_plan` | 1 | expected HOLD (phase prerequisites) |
| `python -X utf8 -B -m unittest discover -s tests` (governance suite, sources unchanged) | 0 | 29/29 pass |
| (in `experiments/ds12`) prototype suite after targeted hardening, `PRIMS_DS12_RUNTIME` set | 0 | 103/103 pass, 0 skipped (82 previous + 19 `test_hardening` + 2 Tk) |
| same, `PRIMS_DS12_RUNTIME` unset (system temp fallback) | 0 | 103/103 pass |
| `demo --runtime <external>` after hardening | 0 | demo_complete |
| per-command CLI sequence after hardening (init, capture, request, fixture-respond as stranger then as requester, review as stranger then as requester, admit before approval, approve, admit, fixture-respond again, status), separate processes | 3 for each deliberate denial or hold, 0 otherwise | stranger `denied/not_found_or_denied`; admit before approval `held/no_matching_approval`; re-respond `held/request_not_sendable`; `review` without `--actor` exits 2 (argparse) |
| governance `validate` / `check DS-12` / `check DS-12 --phase final_r1_plan` / governance unittest, after hardening | 0 / 0 / 1 / 0 | unchanged; final R1 plan still HELD; 29/29 |
| prototype suite after the diagnostics supplement, `PRIMS_DS12_RUNTIME` set, `-v` | 0 | 123/123 pass, 0 skipped (103 previous + 18 `test_diagnostics` + 2 Tk diagnostics) |
| same, `PRIMS_DS12_RUNTIME` unset (system temp fallback) | 0 | 123/123 pass |
| `--log-level DEBUG demo --runtime <external>` | 0 | demo_complete; 115 events in one per-run file (73 DEBUG, 51 INFO, 1 WARNING) |
| `--log-dir <external>/logs ui <demo store> --close-after-ms 1500` (real Tk window) | 0 | ui_closed; `ui.started` / `ui.closed` events correlated to the CLI command |
| governance `validate` / `check DS-12` / `check DS-12 --phase final_r1_plan` / governance unittest, after the supplement | 0 / 0 / 1 / 0 | unchanged; final R1 plan still HELD; 29/29 |

## Batch B acceptance mapping (test module :: test)
| Requirement | Evidence |
|---|---|
| Durable capture before enrichment, offline, no network | capture_lookup :: test_capture_persists_before_any_enrichment_and_without_network (socket patched to fail) |
| Same text → distinct source identity | capture_lookup :: test_identical_text_captures_are_distinct_sources; CLI demo `distinct_capture_ids` |
| Same specimen name → distinct identity, not auto-linked | capture_lookup :: test_same_specimen_name_distinct_identities, test_same_name_mention_left_unresolved_not_linked |
| Two-character CJK, escaped metacharacters, bounded coverage, scope | capture_lookup :: test_two_character_cjk_substring, test_like_metacharacters_are_escaped, test_candidate_lookup_is_bounded_with_explicit_coverage, test_scope_filter_and_denied_other_domain |
| Explicit time/offset, unknown not guessed or fabricated | capture_lookup :: test_time_offset_kept_and_never_guessed, test_unknown_values_not_fabricated |
| Malformed / oversized / duplicate-key / non-finite / depth | proposal_validation :: test_malformed_json, test_oversized, test_duplicate_key, test_nonfinite_numbers, test_excessive_depth |
| Unknown fields/ops/types/attributes; model cannot grant authority | proposal_validation :: test_unknown_top_level_field_cannot_grant_authority, test_unknown_operation_and_fields, test_embedded_instruction_is_inert |
| Wrong ID, out-of-scope ID, wrong revision, wrong source hash/domain | proposal_validation :: test_wrong_or_out_of_scope_identifier, test_wrong_expected_revision, test_wrong_source_hash_rejected, test_wrong_domain_rejected |
| Stale request, source, base or catalog → held | proposal_validation :: test_wrong_request_id_held_not_matched_by_content, test_stale_source_revision_held, test_stale_base_revision_held, test_catalog_mismatch_held; review_admission :: test_stale_base_after_approval_held_at_commit, test_stale_source_after_approval_held_at_commit |
| Source grounding / dependency closure | proposal_validation :: test_anchor_must_match_pinned_source, test_temp_reference_must_be_closed_within_group |
| Unauthorized review/admission, revoked authority | review_admission :: test_unauthorized_actor_cannot_approve_or_admit, test_revoked_authority_denies_admission_and_receipt_lookup |
| Exact approval digest; edit invalidates approval | review_admission :: test_approval_with_wrong_digest_conflicts, test_admission_requires_matching_approval, test_review_edit_invalidates_prior_approval, test_invalid_edit_rejected_and_revision_unchanged |
| Atomic, source-linked admission with qualified receipt | review_admission :: test_admission_is_source_linked_and_receipt_qualified |
| Injected failure rolls back (three stages) | review_admission :: test_injected_failure_rolls_back_every_stage |
| Duplicate operation, no duplicate records (also after restart) | review_admission :: test_duplicate_operation_returns_receipt_without_duplicates, test_duplicate_operation_after_restart_returns_same_receipt, test_same_group_new_operation_id_does_not_duplicate |
| Changed payload, same operation ID → conflict | review_admission :: test_changed_payload_same_operation_conflicts |
| Query and raw-note retrieval | capture_lookup :: test_raw_note_search_without_ai; native_recovery :: test_reference_does_not_copy_or_modify_native_bytes |
| Native bytes unchanged, no copy | native_recovery :: test_reference_does_not_copy_or_modify_native_bytes (tree bytes, size and mtime_ns compared) |
| Unsupported paths held; missing/changed reference | native_recovery :: test_unsupported_relative_paths_held, test_unsupported_roots_held, test_long_relative_path_held, test_reparse_point_held (real NTFS junction), test_missing_and_changed_reference_reported |
| Writer exclusion, restart, store identity | native_recovery :: test_second_writer_is_refused, test_restart_preserves_source_record_receipt, test_descriptor_mismatch_holds_open, test_genesis_never_reuses_existing_target, test_store_inside_git_checkout_refused |
| Consistent backup; non-overwrite; authority; tamper/incomplete | native_recovery :: test_backup_complete_and_verified, test_backup_never_overwrites_destination, test_backup_requires_authority, test_tampered_or_incomplete_backup_held |
| Isolated restore, new instance/lineage, no promotion | native_recovery :: test_restore_is_isolated_with_new_instance_and_lineage, test_restore_never_overwrites_target, test_old_approval_not_reusable_in_restore |
| Delayed/unmatched fixture response after restore, incl. request after cutoff; no replay/resend | native_recovery :: test_delayed_response_after_restore_never_admitted_or_replayed, test_request_after_cutoff_unknown_in_restore_held; proposal_validation :: test_late_duplicate_and_unmatched_responses_held, test_response_after_rejection_is_not_accepted_as_retry |
| Local core usable after inspection | native_recovery :: test_primary_remains_usable_after_inspection |
| Optional Tk screen over the same service | ui_tk :: test_save_note_persists_and_clears_draft, test_failed_save_keeps_draft_and_says_not_saved, test_review_approve_admit_retry_uses_same_operation, test_reject_keeps_note_and_blocks_admission, test_pending_proposal_visible_after_restart, test_inspection_store_disables_writes, test_ui_has_no_direct_database_access, test_cli_ui_launch_smoke |

## Failures and rework (actual)
1. The first suite run had 69/71 pass. Both failures were wrong test expectations, not code defects: restore suspends *all* historical approvals, consumed ones included, which is the conservative contract reading. The expected counts were corrected and the code was unchanged.
2. Before the first run, fixture keyword regexes were made case-insensitive, and native relative paths are now stored in POSIX form for portability.
3. A self-review against C1 §6 / RV-01 found that raw-note retrieval was missing. `search_sources` was added with a test (72 tests).
4. For the Tk screen, two read-only service queries were added: `recent_sources` and `source_status`. All 10 Tk tests passed on the first run, with no rework.

## Elapsed effort (host clock observations, +09:00)
The CLI implementation phase ran from 11:19:09, after preflight and contract reading, to the final suite at 11:30:24. The Tk screen followed, with its full suite run at 11:35:44–11:36:06. Preflight and reading were not separately timed. Model active time against waiting time is not measurable from inside the session. No installation or dependency cost was incurred. Suite runtime was about 4.3 s for the prototype and about 7.3 s for governance. These small timings are not benchmarks.

## Targeted hardening (Project Control B-P1, checkpoint after cb46a1b)
Input: `development/BATCH_AE_CHECKPOINT_01.md` on the coordination branch @ `926efe7a10d3128bd10649400ad8a4f4fa60d88a` (static findings, not run by the coordinator), plus the owner's hardening brief. The baseline for the reproductions was the pushed tip `cb46a1bd41497bf1cf7298ff9e3c58ac65e084bd`.

**Reproduction method.** A valid fixture response was built for a real request, one field was mutated, and the result was re-encoded as actual UTF-8 JSON bytes. The bytes went through `service.ingest_response`, and table counts were compared before and after. Surrogate cases edit the JSON text directly, for example writing the six characters `\ud800`.

| Case (actual bytes) | At cb46a1b (observed) | After hardening (observed) |
|---|---|---|
| `group_key` = `["g1"]` / `{"k":1}` | uncontrolled `TypeError: unhashable type`; no rows written | `rejected/invalid_proposal`; response held inert, request consumed, no proposal/object |
| create `temp_id` = `["t"]` | uncontrolled `TypeError` | `rejected/invalid_proposal` |
| `unresolved[].candidate_ids` = `[["x"]]` | uncontrolled `TypeError` | `rejected/invalid_proposal` |
| relation `subject.temp_id` = `{}` | uncontrolled `TypeError` | `rejected/invalid_proposal` |
| integer attribute = `{"unknown": 1}` / `{"unknown": 1.0}` | **accepted** as explicit unknown → `proposal_ready` | `rejected/invalid_proposal` |
| `source.revision` = `true` / `1.0` | **accepted** (`True == 1`) → `proposal_ready` | `rejected/invalid_proposal` |
| `"\ud800"` in a label, `"\udfff"` in a summary | uncontrolled `UnicodeEncodeError` inside ingest; no rows written | `rejected/malformed_response` ("unpaired surrogate") |
| valid escaped pair `"\ud83d\ude00"` | accepted | accepted, stored as U+1F600 |
| `capture_source` text with a lone surrogate (UI/API input) | uncontrolled `UnicodeEncodeError` | `rejected/invalid_text`, no write |

In the cases that raised at cb46a1b, the exception escaped before any write. The SQLite transaction was not opened, so no partial state was observed; the failure was an uncontrolled crash, not a corruption. The bool and float cases did create a proposal, but no admission happened without separate review.

**Fixes (prototype scope only).**
- `canonical.strict_loads` rejects unpaired surrogates in keys and strings. It then re-serializes the parsed value canonically, turning any `ValueError`/`TypeError` into `StrictJSONError`, so later digests cannot fail.
- `proposal.validate` type-checks every identifier (`type(x) is str`, non-empty) before any set or dict use. `_is_int` now uses exact `type(v) is int`, so bool and float are excluded. The unknown marker must be exactly `{"unknown": true}`, with `true` the JSON boolean. Candidate IDs and references are text-checked before membership tests. Rejection messages no longer echo attacker-chosen non-text values.
- `service`:
  - `check_id` runs at every lookup boundary (actor, domain, source, request, proposal, object, group key, digest, operation ID, revision type). Native root and reference IDs get the same check.
  - `require_text` gives typed rejection for non-text, over-long or surrogate text in capture, correction, label, alias, text attributes and search terms.
  - `native` holds paths containing NUL or a surrogate as `unsupported`.
  - `reject_group` now rejects an unknown group before writing.
- `ui_tk.from_tk` joins valid UTF-16 surrogate pairs that some Tk builds return, and leaves lone surrogates for the service to reject.

**Fuzz evidence.** `ValidatorFuzzTests` replaced every node of a valid payload with each of 20 hostile JSON values: 1220 mutations, no exception raised. 27 mutations were accepted, all exact-type substitutes: text for text, int for int, an exact unknown marker in an attribute slot, or an empty list where the schema allows one. Each accepted payload re-serializes canonically. Negative integers and NUL characters inside text are still accepted, since the catalog sets no range or character class; see the limitations below.

**Current-authority boundary: review and repair.** Observed at cb46a1b:
- `build_context(store, request_id)` returned the full source text and candidates after the requester's grants were revoked. It also rebuilt context for a request already answered, and for a request suspended in a restored inspection store, which is a resend risk.
- `ingest_response(store, request_id, raw)` produced `proposal_ready` after revocation.
- `review(store, proposal_id)` disclosed quotes and operations after revocation.
- Any caller could add held rows for arbitrary request IDs.
- The calling paths alone (CLI `fixture-respond`/`review` without `--actor`, Tk) were **not** sufficient, because the functions themselves carried no actor.

`query`, `source_view`, `source_status`, `recent_sources`, `search_sources` and every write path already checked a current grant.

Repairs:
- `proposal_request.requested_by` was added, and `SCHEMA_VERSION` went from 1 to 2. Stores created at v1 are refused at open; no migration is provided.
- `build_context(store, actor, request_id)` requires requester == actor, a current `propose` grant in the request's domain, a writable store, status `pending`, and the same store instance and lineage. Otherwise it gives `denied/not_found_or_denied` (unknown and unauthorized look identical) or `held/request_not_sendable`.
- `ingest_response(store, actor, request_id, raw)` denies a caller with no current `propose` grant anywhere before any write. A different grantee delivering for someone else's request gets `held/unmatched_request`, recorded as digest and size only, with no proposal and no disclosure. The requester's domain grant is re-checked.
- `review(store, actor, proposal_id)` requires a current `review` grant in the proposal's domain, with identical denial for unknown and unauthorized.
- The CLI `fixture-respond`, `ingest` and `review` now require `--actor`.

After the repair, every reproduction was rerun and showed `denied` or `held` with zero table delta. These are covered by `AuthorityBoundaryTests` (8 tests, including a separate-process CLI check).

**Tk boundary.** These checks are static:
- `TkBoundaryStaticTests` parses `ui_tk.py`. It finds no `sqlite3`/`os`/`shutil`/`subprocess` import, no `.conn`/`execute(`/`begin`/`commit`/`rollback`/`log` use, and no SQL statements.
- Every `service`/`recovery`/`fixture_model` attribute is on an allowlist, and `create_object_manual` is absent, so there is no review bypass.
- Every routed call passes `self.store` and, where the service takes an actor, `self.actor`.

These are live:
- Admission before approval stays held (`test_review_approve_admit_retry_uses_same_operation`).
- A revoked actor gets typed denial with the draft kept and no writes.
- An astral character round-trips, and a lone surrogate is a typed rejection.

The screen's System tab calls `counts`, a diagnostic without an actor (see the limitations).

The hardening checkpoint was committed as `d826b01` and pushed. The observability supplement was implemented next, on owner direction (below).

## Observability supplement (owner direction; `development/DS12_OBSERVABILITY_SUPPLEMENT.md`)
Source: coordination commit `926efe7a10d3128bd10649400ad8a4f4fa60d88a`, file SHA-256 `24df709b0aa44daca59b9235d4c1ac1d8fedb2df87cf03cf6a046a10b6909329`. The text is unchanged at the later coordination tip `c59e811`, which only adds a Control-01 handoff record. The claim and allowlist were unchanged. Implementation baseline: `d826b01`.

**What was built.** `prims_ds12/diagnostics.py` uses standard-library `logging` only.
- **Logger.** One non-propagating `prims_ds12.diag` logger. It carries a permanent `NullHandler`, so it never falls back to `logging.lastResort` on stderr.
- **Events.** One JSON Lines event per line, with schema `prims.ds12.diag/1`. The envelope is `schema`, `ts` (UTC, milliseconds, `Z`), `level` and `run`, the per-process run ID.
- **Lifecycle.** `configure()` and `shutdown()` are explicit. Reconfiguring first removes the previous handlers, so handlers are never duplicated. INFO is the default, and DEBUG is explicit (`--log-level`, `PRIMS_DS12_LOG_LEVEL`).
- **Correlation.** `operation()` / `@instrumented` scopes carry an opaque `corr` and `parent` (`op-<uuid4 hex>`), an elapsed time from `perf_counter` (monotonic), outcome, code, transaction state, commit count and `commit_seq`.
- **Outcomes.** `committed`, `rolled_back`, `replayed`, `held`, `rejected`, `denied`, `conflict`, `unsupported`, `unavailable`, `locked`, `unknown`, `ok`, `started`, `degraded`. Expected typed outcomes are WARNING; unexpected exceptions are ERROR.
- **Transaction hooks.** `Store.begin/commit/rollback` report transaction state. `committed` is emitted only after `COMMIT` returned. A failed COMMIT is `unknown` (ERROR), and an unexpected exception reports `rolled_back` only when the rollback was observed, otherwise `unknown`. Never `committed`.
- **Instrumented.** Startup and close of CLI, Tk and diagnostics; store genesis/open/close and lock acquire/release; capture and correction; manual create/revise; candidate, query and note search, with item counts and the truncation flag; request and context building; response ingress and `proposal.validated` (rejected/held/group counts); review, approve, edit, reject; admission, with DEBUG stage markers `after_objects`/`after_relations`/`before_receipt`; native bind, reference and verify; backup, verify and restore inspection; sink failure.
- **Field allowlist.** Every field has a declared kind (enumeration, code-like constant, opaque ID, int, number, bool, class name, package-relative frame). Values of the wrong shape become `<redacted>`, unknown fields are dropped, and both are counted.
- **Never recorded.** Actor, domain, object, source and request identifiers; note text; query terms; responses; paths; exception messages; SQL bindings. Exceptions are recorded as class name plus up to 8 `prims_ds12/<file>.py:<function>:<line>` frames.
- **Sink.** Per-run file `ds12-<UTC>-<pid>-<run>.jsonl`, created exclusively. It rotates through `RotatingFileHandler` at 5 MiB with 3 retained files, and only this run's own oldest rotation is discarded. There is no shared multi-process append and no cleanup of other runs.
  - A log directory inside any Git checkout is refused (`sink: refused`, nothing created).
  - A missing parent gives `sink: unavailable`.
  - Neither case affects the operation, and both produce one sanitized stderr notice.
  - A write failure mid-run counts the dropped events, prints one stderr notice and never re-raises. The business operation is neither retried nor rolled back.
- **CLI.**
  - Global `--log-dir` (or `PRIMS_DS12_LOG_DIR`; `demo` defaults to `<runtime>/logs`), plus `--log-level` and `--log-stderr`, which mirrors WARNING+ events as JSON to stderr.
  - stdout stays a single JSON document; `status` additionally returns the local diagnostics status.
  - Unexpected exceptions now print sanitized JSON to stdout (`outcome: unknown`, `code: unexpected_exception`, class name, correlation reference) with exit code 4. There is no traceback or raw message on stderr.
- **Tk.** Every routed call is a `ui_<action>` operation, parent of the service operation. `report_callback_exception` is replaced: it records a sanitized event and shows "Unexpected error (Class, ref …): outcome unknown". The System tab shows the diagnostics status. There is no diagnostics GUI.

**Representative sanitized events.** These were taken from the DEBUG demo run; IDs are synthetic, per-run and opaque:
```
{"commit_seq":11,"commits":1,"component":"service","corr":"op-38299c1c85324400b26d563f90503a41","count_created":1,"count_relations":2,"elapsed_ms":2.27,"event":"admission.finish","level":"INFO","op":"admission","outcome":"committed","parent":"op-3547c79e37e74b39bfb089cf5481d998","result":"admitted","run":"run-9fe36badc7b64358a36f2acf1e508daf","schema":"prims.ds12.diag/1","ts":"2026-12-11T03:01:15.580Z","txn":"committed"}
{"component":"service","corr":"op-889c191f690e44bdb4fca87cdf765652","count_created":1,"count_relations":2,"elapsed_ms":0.379,"event":"admission.finish","level":"INFO","op":"admission","outcome":"replayed","parent":"op-3547c79e37e74b39bfb089cf5481d998","result":"admitted","run":"run-9fe36badc7b64358a36f2acf1e508daf","schema":"prims.ds12.diag/1","ts":"2026-12-11T03:01:15.581Z","txn":"rolled_back"}
{"code":"request_not_current_instance","component":"service","corr":"op-246f53149a4e40b08316b7e081db5e71","elapsed_ms":0.278,"event":"ingest_response.finish","level":"WARNING","op":"ingest_response","outcome":"held","parent":"op-3547c79e37e74b39bfb089cf5481d998","persisted":false,"result":"held","run":"run-9fe36badc7b64358a36f2acf1e508daf","schema":"prims.ds12.diag/1","ts":"2026-12-11T03:01:15.696Z","txn":"none"}
```
On a replay, `txn: rolled_back` is the read-only lookup transaction that was opened and closed without commit. The receipt itself came from the earlier commit (`commit_seq` 11).

**Tests (`tests/test_diagnostics.py`, 18; plus 2 in `test_ui_tk.py`).**
- **Schema.** Envelope and allowlist on a full admission flow, with strict UTF-8 decoding.
- **Hostile values.** CJK, emoji, a lone surrogate, a path, free text, a bool-as-int, a bad ID and a non-package frame all become `<redacted>` (8 redacted, 1 dropped).
- **Levels.** INFO excludes DEBUG.
- **Expected rejection.** WARNING, `rejected`, with counts; the held row shows `txn: committed`; there is no ERROR.
- **Holds.** Held unmatched response.
- **Rollback.** Fault injection before the receipt: `rolled_back`, ERROR, class name and package frames, no `store.txn.committed` for that correlation, and `commit_log` unchanged.
- **Replay.** Committed, then replayed.
- **Correlation.** CLI scope → admission → store transaction, with `commit_seq` reconciled against the `commit_log` row kind `admission`.
- **Native and recovery.** Mismatch reported as held/WARNING; restore reports `inspection_ready` with `semantic_match`.
- **Handlers.** No duplicates and no propagation after three configurations.
- **Rotation.** 4 KiB limit with 2 backups gives exactly 3 files, each line valid JSON.
- **Unavailable destination.** The operation still commits once, and the stderr notice contains no path.
- **Inside-repository directory.** Refused, and not created.
- **Mid-run sink failure.** Two captures commit exactly once each, the status is degraded with a dropped count, and there is a single notice.
- **Separation.** No `.jsonl` in the store directory, and no diagnostic tables or `commit_log` kinds.
- **Redaction canaries.** Note text, token-like strings, `password=`, query, provider-like payload, exception message, private directory, actor, domain label and ID, source and request IDs: absent from the log and stderr, across capture, query, candidates, search, invalid ingress, native bind/reference and an injected unexpected exception.
- **CLI.** stdout is a single JSON document with and without DEBUG plus `--log-stderr`, and the stderr mirror contains only JSON events. An unexpected `FileNotFoundError` gives exit 4, sanitized stdout, no traceback and no path; the ERROR event carries a `prims_ds12/cli.py` frame and the same correlation.
- **Tk.** `ui_save` → capture → transaction correlation with no note text in the log. A callback exception raised through Tk's real callback wrapper is sanitized, nothing is printed to stderr, and the status line has no message text.

**Diagnostics limitations (exploration).**
- **Not transaction authority.** Diagnostics are not audit. Reconcile through `commit_log` and receipts.
- **Unconfigured means no file sink.** Without `--log-dir` / `PRIMS_DS12_LOG_DIR` (and outside `demo`) there is no file sink. `status` reports `sink: none`; there is no stderr notice.
- **Code fields are checked by shape.** Code-like fields (`code`, `result`, `role`, `availability`) are validated by shape, not by an enumerated registry. Current callers pass only source constants. A future caller passing a short lowercase user string into such a field would not be caught.
- **No actor attribution.** No actor or entity pseudonymization is implemented, so diagnostics cannot attribute operations to actors. That needs an approved pseudonymization and access policy.
- **Not addressed:**
  - Log-file access control (files inherit the directory ACL).
  - Retention across runs (left to the owner).
  - A support bundle.
  - Crash-safe flushing (no `fsync`).
  - Measured overhead.
  - Concurrent multi-process logging to one file (by design, one file per process).
- **Rotation loses the oldest lines.** Bounded rotation discards this run's oldest lines beyond 3 rotations, by design.
- **Fewer debugging details.** Suppressing exception messages and tracebacks also removes them for developers. The correlation ID, class and frames are the only debugging handles.
- **Tk evidence is limited.** The Tk evidence is a hidden-root harness plus one real window launch, not usability evidence.

## Limitations (measured or known; do not read as R1 evidence)
- **Fixture only.** No actual AI, provider route, entitlement, cost or disclosure was exercised. Fixture output is not RV-04 or gate-1 assisted evidence.
- **Same-volume recovery only.** Backup, restore and verification ran on the same host volume. This proves no independent failure domain, no power-loss durability and no disk-full or cancellation handling. Directory fsync after rename was not done. `synchronous=FULL` is set, but its crash durability is unverified.
- **No promotion.** Restore produces an inspection copy only. Handoff, disaster replacement and activation are not implemented. The restore's identity rewrite and suspension are accounted writes on the isolated copy.
- **Writer exclusion.** The OS byte-range lock on a sidecar file holds only against processes that use this code. Direct SQLite access by other tools is not excluded, and there is no anti-clone or distributed fence.
- **Native path envelope.** The envelope is lexical plus per-component reparse checks followed by `resolve`. A check-then-use race remains, and handle-based verification is not used. 8.3 short names or case aliases may be held as unsupported rather than resolved. Verifying a reference hashes the whole file, unbounded for large files.
- **Lookup scale.** Candidate and note search use a `LIKE` scan within one domain. Behaviour at 10k–500k records, warm/cold latency and Chinese tokenization quality were not measured. The fixture surface match is exact-string and deterministic, which is not recall.
- **Authority model.** Domains and grants are a minimal local table with no policy versioning or external-rights evidence. Grants are created at genesis with no separate setup intent record. The actor is an asserted string: there is no authentication, and anyone able to open the store file can claim any actor. Boundary checks cover in-process callers only; the store file itself is not access-controlled. `counts`, `Store.identity` and `status` are diagnostics without an actor. `domain_by_label` reveals whether a label exists. `restore_inspect` takes no actor, because current authority would have to come from independent evidence, which is not implemented. Failed authorization attempts are not audited. A different grantee's response for someone else's request is still recorded as an inert held row (digest and size only).
- **Value domains.** Integer attributes accept any value up to ±2^53, negatives included, and text accepts any Unicode scalar, NUL included. No range or character-class constraints exist in the catalog.
- **Schema and catalog.** This is an exploration DDL and catalog. Migration and upgrade (gate 5) and open export were not implemented.
- **Tk screen.** Tests drive the handlers on a hidden root, plus one real window launch. No human or visual usability review, screenshot, keyboard or IME check, or high-DPI check has been done. Work runs synchronously on the UI thread, so A3-03 bounded workers and cancellation are not shown. Admission operation IDs live in memory: after a crash, a retry gets a new ID and is refused as `group_already_disposed`. That refusal is safe (no duplicate), but the original receipt is not looked up automatically.
- **Untested.** No installed-runtime test, clean-machine install, long-path or UNC positive support, or concurrent multi-process write contention under load.

## Outstanding R1 evidence (six gates unchanged; none satisfied here)
1. Actual authorized AI proposal/review/admission path (RV-04) with a genuine synthetic response. Fuller scientific scenario (sample, configuration, experiment, dataset, analysis, figure).
2. Installed Windows runtime and a disconnected end-to-end run.
3. Authority, domain-isolation and path tests on the installed runtime, plus actual provider egress checks.
4. Independent backup destination, restore and promotion procedure, plus fault injection: interruption, disk-full, cancellation.
5. Open export, upgrade/migration with rollback and preservation of newer work.
6. Owner real-use approval and representative workflow comparison.
Before the final R1 plan: GI01 phase inputs (DS-03/04/05/07/09/10/11, ADR-0010 and others) stay held.

## Recommendation (implementer view; for independent review)
A standard-library Python/SQLite/native-filesystem core is a workable basis for the capture → proposal → review → admission → query → backup/restore slice. It added no dependency, and all the required negative cases were expressible as fast deterministic tests. No alternate prototype is warranted by this evidence. The minimal Tk screen layered onto the same service with no service changes beyond two read-only queries. That supports keeping the UI technology open (ADR-0007), because the core does not depend on it. The next bounded steps are independent critical review of this branch, then measured scale probes and a comparison against a second UI candidate, as separately authorized. No stack freeze, ADR-0007 decision or production implementation is claimed.
