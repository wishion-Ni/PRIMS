# DS-12-A01 — first checkpoint evidence (implementer record, not review or acceptance)

Status: the CLI vertical slice and the optional minimal Tk screen work, and their automated tests pass on one Windows host. The Tk screen was added after the first checkpoint, and both live on the same branch. This is an implementer claim; independent review has not run. DS-12 remains `proposed`, `final_r1_plan` stays HELD, and nothing here is self-accepted.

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

## Limitations (measured or known; do not read as R1 evidence)
- **Fixture only.** No actual AI, provider route, entitlement, cost or disclosure was exercised. Fixture output is not RV-04 or gate-1 assisted evidence.
- **Same-volume recovery only.** Backup, restore and verification ran on the same host volume. This proves no independent failure domain, no power-loss durability and no disk-full or cancellation handling. Directory fsync after rename was not done. `synchronous=FULL` is set, but its crash durability is unverified.
- **No promotion.** Restore produces an inspection copy only. Handoff, disaster replacement and activation are not implemented. The restore's identity rewrite and suspension are accounted writes on the isolated copy.
- **Writer exclusion.** The OS byte-range lock on a sidecar file holds only against processes that use this code. Direct SQLite access by other tools is not excluded, and there is no anti-clone or distributed fence.
- **Native path envelope.** The envelope is lexical plus per-component reparse checks followed by `resolve`. A check-then-use race remains, and handle-based verification is not used. 8.3 short names or case aliases may be held as unsupported rather than resolved. Verifying a reference hashes the whole file, unbounded for large files.
- **Lookup scale.** Candidate and note search use a `LIKE` scan within one domain. Behaviour at 10k–500k records, warm/cold latency and Chinese tokenization quality were not measured. The fixture surface match is exact-string and deterministic, which is not recall.
- **Authority model.** Domains and grants are a minimal local table with no policy versioning or external-rights evidence. Grants are created at genesis with no separate setup intent record.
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
