# V1 vector traceability (R1-I02-A02, early pure checkpoint)

<!-- GENERATED from product/fixtures/ai/vector_matrix.json by product/tests/wp02/wp02_support/matrix_doc.py; do not edit by hand. -->

Source of expected results: `architecture/DS10_R1_MINIMUM_CONTRACT.md` section 10. Test names are `module.Class.method` under `product/tests/wp02/`.

Tests that use the labeled test double of the shared digest/catalog services show WP02's orchestration agrees with the double and the DS-10 vectors; they are not production catalog-engine acceptance.

This matrix is an implementer claim. It says which part of each vector WP02's pure logic executes; it does not say a vector is accepted, and no entry claims full WP02 acceptance.

## Classes

- **executed_pure**: The vector's expected result is decided by WP02 pure validation and every such assertion was executed; any listed not_covered item is outside WP02's pure scope.
- **partial**: Only part of the vector is decidable in pure validation, or the pure portion relied on a labeled test double standing in for a WP01 shared service; the remainder is listed in not_covered.
- **deferred**: Nothing of the vector is a WP02 pure-validation obligation; it needs the shared engine, Store, service or runtime. No test claims it.

Totals: 44 vectors - executed_pure 9, partial 19, deferred 16.

## Summary

| Vector | Class | Tests | Dependency |
|---|---|---|---|
| V1-P01 | deferred | 0 | WP01 |
| V1-P02 | deferred | 0 | WP01 |
| V1-P03 | partial | 14 | WP01 / WP03 |
| V1-P04 | partial | 7 | WP01 / WP02 integration |
| V1-P05 | deferred | 0 | WP03 |
| V1-P06 | deferred | 0 | WP03 |
| V1-P07 | deferred | 0 | WP03 |
| V1-P08 | partial | 2 | WP01 shared engine / WP03 |
| V1-P09 | partial | 1 | WP01 / WP04 / WP03 |
| V1-P10 | deferred | 0 | WP01 shared engine |
| V1-P11 | partial | 3 | WP01 / WP04 / WP03 |
| V1-P12 | partial | 2 | WP01 / WP04 / WP03 |
| V1-P13 | executed_pure | 7 | WP01 / WP03 |
| V1-N01 | executed_pure | 2 | WP01 / WP03 |
| V1-N02 | executed_pure | 2 | - |
| V1-N03a | partial | 3 | WP01 / WP03 |
| V1-N03b | partial | 1 | WP01 / WP03 |
| V1-N04 | deferred | 0 | WP03 |
| V1-N05 | deferred | 0 | WP03 |
| V1-N06 | partial | 8 | WP01 / WP02 integration |
| V1-N07 | partial | 2 | WP01 / WP02 integration |
| V1-N08 | partial | 2 | WP01 |
| V1-N09 | partial | 5 | WP01 / WP02 integration |
| V1-N10 | executed_pure | 9 | WP01 |
| V1-N11 | deferred | 0 | WP01 / WP03 |
| V1-N12 | partial | 4 | WP01 / WP05 |
| V1-N13 | deferred | 0 | WP05 |
| V1-N14 | deferred | 0 | WP01 / WP03 |
| V1-N15 | partial | 7 | WP01 |
| V1-N16 | deferred | 0 | WP01 shared engine / WP03 |
| V1-N17 | deferred | 0 | WP01 shared engine |
| V1-N18 | deferred | 0 | WP01 shared engine |
| V1-N19 | deferred | 0 | WP03 / WP01 |
| V1-N20 | partial | 2 | WP01 / WP03 |
| V1-N21 | deferred | 0 | WP01 |
| V1-N22 | executed_pure | 6 | - |
| V1-N23 | executed_pure | 2 | - |
| V1-N23b | executed_pure | 7 | - |
| V1-N24 | partial | 7 | WP01 / WP04 |
| V1-N25 | partial | 4 | WP01 / WP04 |
| V1-N26 | executed_pure | 2 | - |
| V1-N27 | partial | 4 | WP01 / WP05 |
| V1-N28 | partial | 3 | WP01 / WP04 |
| V1-N29 | executed_pure | 4 | WP03 / WP01 |

## Detail

### V1-P01 - deferred

- Vector: Capture same operation/payload twice
- Spec expected: same source/revision ack; one source
- Not covered here: Capture operation/replay and one-source ack are Store/service behavior (WP01 capture; WP02 consumes the committed source only).
- Depends on: WP01

### V1-P02 - deferred

- Vector: Capture different operation, same text
- Spec expected: two distinct sources
- Not covered here: Distinct capture operations with equal text are Store/service behavior.
- Depends on: WP01

### V1-P03 - partial

- Vector: Recompute §3.5 fixture
- Spec expected: all eleven digests match
- Covered by WP02 pure logic: 7 of the 11 section 3.5 values: source literal, catalog, context, authority binding, proposal payload, g1 and g2 group digests; the section 3.4 vectors. Recomputed with the labeled test double and WP02's own context/preimage assembly. RP01: historical trusted context/digests unchanged; labeled untrusted-clock variant (test-double digests, not accepted values). RP02/RP03: candidate label/aliases validated even when a digest matches; a requested digest verification cannot pass without a usable port, and malformed digest values never verify even when equal.
- Not covered here: Capture-request, approval, admission-operation and receipt digests (not WP02 objects); recomputation against the WP01 canonicalization engine.
- Depends on: WP01 / WP03
- Tests:
  - `test_spec_fixtures.Section35DigestTest.test_catalog_context_authority_and_payload_digests`
  - `test_spec_fixtures.Section35DigestTest.test_group_digests_use_locally_derived_base`
  - `test_spec_fixtures.SourceTextTest.test_section35_source_text_and_anchors`
  - `test_context_builder.ExactAssemblyTest.test_section62_context_is_reproduced_exactly_with_its_accepted_digests`
  - `test_context_builder.ExactAssemblyTest.test_authority_binding_digest_matches_the_accepted_values`
  - `test_spec_fixtures.DoubleSelfCheckTest.test_section34_canonical_vectors`
  - `test_rp01_repairs.P104AndI09ContextVariants.test_historical_trusted_variant_is_unchanged`
  - `test_rp01_repairs.P104AndI09ContextVariants.test_labeled_untrusted_fixture_matches_construction_and_digest_rules`
  - `test_rp02_boundaries.PreservedContextEvidence.test_historical_trusted_context_passes_the_shape_and_digest_checks`
  - `test_rp02_boundaries.PreservedContextEvidence.test_the_labeled_untrusted_variant_is_still_accepted`
  - `test_rp02_boundaries.CandidateShape.test_a_matching_digest_does_not_repair_a_malformed_context`
  - `test_rp03_digest.PortFaults.test_raising_accessor_is_contained`
  - `test_rp03_digest.MalformedValues.test_malformed_recomputed_digest_is_never_verified_even_when_equal`
  - `test_rp03_digest.ValidAndMismatching.test_valid_matching`

### V1-P04 - partial

- Vector: Valid proposal; `g1` valid, `g2` blocked
- Spec expected: proposal stored; `g1` reviewable, `g2` blocked
- Covered by WP02 pure logic: Exact section 2.5 proposal classified: g1 valid/reviewable with exact base, g2 blocked with primary GROUP_ANCHOR and no secondary defect; sibling independence in both orders. RP01: absent/invalid anchors and wrongly typed operation containers block only the owning group; genuine envelope key faults still reject.
- Not covered here: Persisting the proposal and per-group statuses; typed-value validation by the shared engine (test double used).
- Depends on: WP01 / WP02 integration
- Tests:
  - `test_envelope.ExactShapeTest.test_section25_envelope_is_reviewable_with_one_valid_and_one_blocked_group`
  - `test_groups.ValidGroupTest.test_g1_valid_with_exact_base_and_pins`
  - `test_groups.ValidGroupTest.test_g2_blocked_for_fabricated_anchor_only_with_no_secondary_defect`
  - `test_groups.SiblingAndAggregateTest.test_defective_group_never_invalidates_an_unrelated_valid_sibling`
  - `test_rp01_p1_reproduction.P101GroupLocalAnchorAndContainers.test_absent_create_object_anchor_blocks_only_its_group`
  - `test_rp01_p1_reproduction.P101GroupLocalAnchorAndContainers.test_invalid_containers_are_group_local_semantic_faults`
  - `test_rp01_p1_reproduction.P101GroupLocalAnchorAndContainers.test_unknown_operation_key_still_rejects_the_envelope`

### V1-P05 - deferred

- Vector: Approve/admit `g1`; replay operation
- Spec expected: one receipt; no duplicate
- Not covered here: Approval, admission and receipt replay (WP03/WP01).
- Depends on: WP03

### V1-P06 - deferred

- Vector: Edit `g2` after `g1` admitted
- Spec expected: `g1` terminal; `g2` requires fresh review; all unconsumed approvals invalidated
- Not covered here: Post-admission edit and approval invalidation (WP03).
- Depends on: WP03

### V1-P07 - deferred

- Vector: Approve `g1`/`g3`, then edit `g2`
- Spec expected: both unconsumed approvals invalid; no old-approval admission
- Not covered here: Approval invalidation on sibling edit (WP03).
- Depends on: WP03

### V1-P08 - partial

- Vector: Complete C-F01/C-F02 group with ambiguous 11:30 boundary
- Spec expected: `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate; not an automatically admissible disjoint-interval example; both bindings admitted only after explicit review records the uncertainty; typed observation resolved
- Covered by WP02 pure logic: The exact section 2.8 group passes WP02's structural checks (anchors, pins, evidence, unknown slots, trusted context) against a test profile reconstructed from the section 2.7 tables; the pure layer neither admits it as disjoint nor invents a conflict.
- Not covered here: GROUP_ACTUAL_USE_OVERLAP_UNKNOWN classification (needs typed interval semantics and the actual-use engine), review and admission.
- Depends on: WP01 shared engine / WP03
- Tests:
  - `test_groups.UnknownSlotTest.test_complete_cf01_group_passes_the_pure_structural_checks`
  - `test_groups.UnknownSlotTest.test_cf01_ambiguous_boundary_is_not_decided_here`

### V1-P09 - partial

- Vector: Binding with no configuration edge but explicit `unknowns` entry `configuration_ref` with reason
- Spec expected: admitted with explicit unknown; no latest/template fallback; no duplicate endpoint attribute
- Covered by WP02 pure logic: Edge-xor-unknown rule for configuration_ref with explicit reason and field evidence; no fallback pin invented.
- Not covered here: Admission with the explicit unknown; real catalog slot declarations (test-double slot rules used).
- Depends on: WP01 / WP04 / WP03
- Tests:
  - `test_groups.UnknownSlotTest.test_p09_binding_with_explicit_configuration_unknown_and_no_edge`

### V1-P10 - deferred

- Vector: Separate static positive vector: two printed ranges plus an anchor on an explicit shared-transition expression
- Spec expected: `[start,end)` accepted as non-overlapping with boundary evidence; no seconds/finer precision invented
- Not covered here: Needs typed half-open interval semantics and boundary-evidence interpretation in the shared engine.
- Depends on: WP01 shared engine

### V1-P11 - partial

- Vector: cf01 binding with no calibration edge (`tmp_b1`/`tmp_b2`)
- Spec expected: admitted; `calibration_refs` optional; absence is not valid calibration, not unnecessary calibration and not proof no calibration was used
- Covered by WP02 pure logic: Absent optional calibration slot is structurally valid and creates no calibration pin or negative fact.
- Not covered here: Admission; catalog declaration of the optional slot (test-double slot rules used).
- Depends on: WP01 / WP04 / WP03
- Tests:
  - `test_groups.UnknownSlotTest.test_p11_absent_optional_calibration_slot_is_valid_and_not_a_negative_fact`
  - `test_rp01_p1_reproduction.P103PendingAndSlots.test_positive_controls_optional_calibration_absent_or_explicitly_unresolved`
  - `test_rp01_repairs.P103PendingAndMandatoryEdges.test_edge_or_unknown_slot_is_exactly_one`

### V1-P12 - partial

- Vector: Binding with explicit `unknowns` entry `calibration_refs` and FieldEvidence, no calibration edge
- Spec expected: admitted with unresolved calibration; no template/latest/adjacent-run fallback
- Covered by WP02 pure logic: Explicit calibration_refs unknown with reason and field evidence and no edge is structurally valid; no fallback pin. RP01: contradictory known and unknown calibration assertions are refused.
- Not covered here: Admission; catalog slot declaration.
- Depends on: WP01 / WP04 / WP03
- Tests:
  - `test_groups.UnknownSlotTest.test_p12_explicit_calibration_unknown_with_evidence_and_no_edge`
  - `test_rp01_p1_reproduction.P103PendingAndSlots.test_known_and_unknown_assertions_for_one_optional_slot_are_contradictory`

### V1-P13 - executed_pure

- Vector: §5.6 group pinning `cfg_syn_pump_700` revisions 2 and 3 (proposed DS-12-P02 amendment)
- Spec expected: valid; `base` = `{"cfg_syn_pump_700":[2,3]}`; both exact pairs preserved; group/approval/operation digests as §5.6
- Covered by WP02 pure logic: Exact V1-P13 context reproduced byte-for-byte; group valid; both exact pins preserved; base derived locally as {cfg_syn_pump_700:[2,3]}; revision 2 not stale; undisclosed revision 1 unavailable; group/approval/operation/context/authority/payload digests recomputed with the labeled double.
- Not covered here: Digest recomputation against the WP01 engine; approval creation and admission (WP03); persistence of one row per pair.
- Depends on: WP01 / WP03
- Tests:
  - `test_revision_set.V1P13ValidationTest.test_group_is_valid_with_exact_pins_and_base`
  - `test_revision_set.V1P13ValidationTest.test_revision_2_is_not_stale_while_revision_3_is_current`
  - `test_revision_set.V1P13ValidationTest.test_undisclosed_revision_1_is_unavailable_and_never_retargeted`
  - `test_spec_fixtures.P13DigestTest.test_p13_digests`
  - `test_spec_fixtures.P13DigestTest.test_p13_group_digest_over_canonical_base`
  - `test_context_builder.ExactAssemblyTest.test_p13_context_is_reproduced_exactly_with_its_accepted_digests`
  - `test_revision_set.DeriveBaseTest.test_singleton_is_an_integer_and_multi_is_a_strictly_ascending_list`

### V1-N01 - executed_pure

- Vector: Duplicate `group_key`/`group_id`
- Spec expected: envelope reject
- Covered by WP02 pure logic: Duplicate group_key in a response and duplicate group_key/group_id in a revision snapshot are envelope rejections (RESP_SCHEMA).
- Not covered here: Authoritative group_id assignment and store-level uniqueness.
- Depends on: WP01 / WP03
- Tests:
  - `test_envelope.ExactShapeTest.test_duplicate_group_key_rejects_the_envelope`
  - `test_envelope.GroupIdentityContinuityTest.test_duplicate_key_or_id_in_a_revision_is_an_envelope_reject`

### V1-N02 - executed_pure

- Vector: Cross-group temp/`depends_on`
- Spec expected: group blocked / envelope reject
- Covered by WP02 pure logic: Cross-group temp reference blocks only its group (GROUP_INDEPENDENCE) with the sibling untouched; depends_on at any level rejects the envelope.
- Tests:
  - `test_groups.TempIdTest.test_cross_group_temp_reference_blocks_only_that_group`
  - `test_envelope.ExactShapeTest.test_depends_on_anywhere_is_an_envelope_reject`

### V1-N03a - partial

- Vector: Re-key admitted group inside its proposal
- Spec expected: `GROUP_IDENTITY_MISMATCH`; no new identity
- Covered by WP02 pure logic: Envelope-level GROUP_IDENTITY_MISMATCH for re-key/add/remove against a caller-supplied group_id->group_key mapping; no new identity is produced.
- Not covered here: Authoritative mapping and admitted-group state come from local state; pure layer is given them.
- Depends on: WP01 / WP03
- Tests:
  - `test_envelope.GroupIdentityContinuityTest.test_rekey_is_group_identity_mismatch_with_no_new_identity`
  - `test_envelope.GroupIdentityContinuityTest.test_swapping_keys_between_groups_is_a_rekey`
  - `test_envelope.GroupIdentityContinuityTest.test_added_or_removed_group_is_a_mismatch`

### V1-N03b - partial

- Vector: New distinct group/proposal with identical content
- Spec expected: allowed; duplicate-review candidate only; no content-based rejection
- Covered by WP02 pure logic: Equal-content groups inside one response are advisory GROUP_DUPLICATE_CANDIDATE only, never blocked or merged.
- Not covered here: Cross-proposal/cross-request duplicate-review candidates (authorized store query).
- Depends on: WP01 / WP03
- Tests:
  - `test_groups.SiblingAndAggregateTest.test_equal_content_groups_are_advisory_only_n03b_n20`

### V1-N04 - deferred

- Vector: New operation/revision on same admitted group
- Spec expected: `ADM_GROUP_ALREADY_ADMITTED`
- Not covered here: ADM_GROUP_ALREADY_ADMITTED is an admission-transaction result.
- Depends on: WP03

### V1-N05 - deferred

- Vector: Reject group, edit/approve without reopen
- Spec expected: `GROUP_REJECTED_LOCKED`; historical rejection remains
- Not covered here: GROUP_REJECTED_LOCKED is review-lifecycle state.
- Depends on: WP03

### V1-N06 - partial

- Vector: Wrong request/source/catalog/instance/lineage
- Spec expected: envelope held/rejected; no proposal
- Covered by WP02 pure logic: Echoed request/source/hash/catalog/domain mismatches classified per section 4.2; no proposal. RP01: an echo mismatch is reported as parsed (never as never-parsed); documented echo ordering is tested.
- Not covered here: Instance/lineage comparison and request suspension are caller-supplied LocalState facts, not computed.
- Depends on: WP01 / WP02 integration
- Tests:
  - `test_envelope.EchoBindingTest.test_wrong_request_id_is_held_req_binding`
  - `test_envelope.EchoBindingTest.test_wrong_source_id_or_revision_is_held_req_source`
  - `test_envelope.EchoBindingTest.test_source_hash_mismatch_is_rejected_integrity`
  - `test_envelope.EchoBindingTest.test_stale_catalog_is_held`
  - `test_envelope.EchoBindingTest.test_wrong_domain_is_rejected`
  - `test_classification.Section42RowsTest.test_binding_rows`
  - `test_rp01_repairs.P2ReceivedRequestLifecycle.test_echo_mismatch_of_an_already_parsed_response_is_not_labeled_never_parsed`
  - `test_rp01_repairs.I04GateOrderAgreesWithTheDocumentedRanking.test_post_parse_echo_order`

### V1-N07 - partial

- Vector: Unknown vs hidden vs unauthorized candidate
- Spec expected: same `GROUP_REF_UNAVAILABLE`; no ID echo; internal distinction only in authorized diagnostics
- Covered by WP02 pure logic: Nonexistent, undisclosed-revision and wrong-id references yield one identical outward GROUP_REF_UNAVAILABLE with no ID echo.
- Not covered here: Distinguishing hidden vs unauthorized needs authoritative lookups; authorized-diagnostics split not implemented.
- Depends on: WP01 / WP02 integration
- Tests:
  - `test_groups.ReferenceTest.test_nonexistent_and_undisclosed_revision_and_wrong_id_all_the_same_outward_code`
  - `test_classification.NonDisclosureTest.test_hidden_and_nonexistent_candidates_are_indistinguishable_outwardly`

### V1-N08 - partial

- Vector: Global unauthorized vs unknown
- Spec expected: same `AUTH_NOT_FOUND_OR_DENIED`; no write
- Covered by WP02 pure logic: Authority absence is classified denied/AUTH_NOT_FOUND_OR_DENIED before content; one outward form.
- Not covered here: The authority decision itself and no-write enforcement.
- Depends on: WP01
- Tests:
  - `test_envelope.LocalGateTest.test_authority_absent_is_denied_with_no_write_and_precedes_content`
  - `test_envelope.LocalGateTest.test_unknown_and_unauthorized_are_indistinguishable_at_this_layer`

### V1-N09 - partial

- Vector: Mixed/all blocked
- Spec expected: mixed stored; all blocked held/no proposal
- Covered by WP02 pure logic: Mixed: reviewable with per-group status. All blocked: held/NO_REVIEWABLE_GROUP, no proposal.
- Not covered here: Actually storing (or not storing) the proposal and consuming the attempt.
- Depends on: WP01 / WP02 integration
- Tests:
  - `test_groups.SiblingAndAggregateTest.test_all_groups_blocked_is_held_no_reviewable_group`
  - `test_groups.SiblingAndAggregateTest.test_defective_group_never_invalidates_an_unrelated_valid_sibling`
  - `test_classification.Section42RowsTest.test_mixed_vs_all_blocked`
  - `test_rp01_p1_reproduction.P101GroupLocalAnchorAndContainers.test_every_group_missing_an_anchor_is_held_not_rejected`
  - `test_rp01_p1_reproduction.P101GroupLocalAnchorAndContainers.test_positive_control_two_valid_groups`

### V1-N10 - executed_pure

- Vector: Float/duplicate key/lone surrogate/oversize/2^53+1
- Spec expected: reject; no proposal
- Covered by WP02 pure logic: Float, duplicate key, lone surrogate, oversize and 2^53+1 each rejected as rejected/RESP_STRUCTURE; no proposal value produced. RP02: byte-level failures stay parse_failed; a decoded response rejected by a count limit keeps RESP_STRUCTURE and reports the parsed stage.
- Not covered here: Agreement with the WP01 shared canonicalization engine on the same inputs.
- Depends on: WP01
- Tests:
  - `test_response_parse.NegativeVectorN10Test.test_float`
  - `test_response_parse.NegativeVectorN10Test.test_duplicate_key`
  - `test_response_parse.NegativeVectorN10Test.test_lone_surrogate`
  - `test_response_parse.NegativeVectorN10Test.test_oversize`
  - `test_response_parse.NegativeVectorN10Test.test_integer_range`
  - `test_response_parse.OutcomeMappingTest.test_all_structure_faults_are_rejected_resp_structure_with_no_proposal`
  - `test_rp02_reproduction.ResidualC_ParseLifecycle.test_a_decoded_response_rejected_by_the_group_count_limit_is_not_a_parse_failure`
  - `test_rp02_reproduction.ResidualC_ParseLifecycle.test_controls_malformed_json_and_byte_limits_are_parse_failures`
  - `test_rp02_boundaries.DecodedStageBoundary.test_exactly_the_post_decode_count_limits_are_parsed`

### V1-N11 - deferred

- Vector: Same operation changed payload
- Spec expected: `ADM_OPERATION_CONFLICT`
- Not covered here: ADM_OPERATION_CONFLICT is an operation-replay result.
- Depends on: WP01 / WP03

### V1-N12 - partial

- Vector: Late/foreign-lineage response after restore
- Spec expected: `REC_OLD_LINEAGE`; held before parse; no resend/admission; distinct from pre-dispatch `REQ_BINDING`
- Covered by WP02 pure logic: Foreign-lineage response classified held/REC_OLD_LINEAGE before any byte is interpreted (parser proven not invoked); only the raw hash survives.
- Not covered here: Durable held row, no-resend and no-admission enforcement, restore handling.
- Depends on: WP01 / WP05
- Tests:
  - `test_envelope.LocalGateTest.test_old_lineage_is_held_before_parse`
  - `test_envelope.LocalGateTest.test_old_lineage_with_matching_content_is_still_held`
  - `test_classification.LateAndForeignResponseTest.test_foreign_lineage_response_is_never_parsed_matched_or_admitted`
  - `test_rp01_repairs.P2ReceivedRequestLifecycle.test_old_lineage_hold_is_held_before_parse_and_distinct_from_binding`

### V1-N13 - deferred

- Vector: Restore without current all-domain authority
- Spec expected: denied; no protected read
- Not covered here: Restore authority (DS-12 recovery).
- Depends on: WP05

### V1-N14 - deferred

- Vector: Proposal committed but review unauthorized
- Spec expected: `proposal_committed`, `review_available:false`; not denied
- Not covered here: proposal_committed with review_available:false is a service result.
- Depends on: WP01 / WP03

### V1-N15 - partial

- Vector: Diagnostics canary data
- Spec expected: no sensitive values; not authority
- Covered by WP02 pure logic: Canary values in model and context fields never appear in findings, outward forms or detail tokens. RP01: shared-validator problems map to permitted locations and finite reason tokens only.
- Not covered here: Diagnostic sink, logging and DIAG_ behavior.
- Depends on: WP01
- Tests:
  - `test_classification.NonDisclosureTest.test_envelope_failures_never_echo_model_or_context_values`
  - `test_classification.NonDisclosureTest.test_group_failure_outward_form_has_no_attribute_names_ids_or_quotes`
  - `test_classification.NonDisclosureTest.test_diagnostic_detail_tokens_are_finite_and_value_free`
  - `test_groups.NonDisclosureTest.test_outward_results_contain_no_payload_values_ids_or_names`
  - `test_rp01_repairs.P2DiagnosticSafety.test_arbitrary_paths_and_reasons_from_a_shared_port_are_never_forwarded`
  - `test_rp01_repairs.P2DiagnosticSafety.test_no_finding_path_or_detail_echoes_model_names_across_a_defect_sweep`
  - `test_rp01_repairs.P2DiagnosticSafety.test_malformed_port_return_values_are_contained`

### V1-N16 - deferred

- Vector: Same attempt/instrument/role bindings overlap in known time
- Spec expected: `GROUP_ACTUAL_USE_CONFLICT`; no partial records
- Not covered here: Known-interval overlap conflict needs typed time and active-binding state.
- Depends on: WP01 shared engine / WP03

### V1-N17 - deferred

- Vector: Attempt attribute/relation duplicates a binding
- Spec expected: `GROUP_DUPLICATE_ACTUAL_USE`; no duplicate fact
- Not covered here: Duplicate actual-use representation check needs catalog semantics for actual-use paths.
- Depends on: WP01 shared engine

### V1-N18 - deferred

- Vector: Overlap unknown boundary
- Spec expected: `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate; no invented non-overlap
- Not covered here: Overlap-unknown classification needs typed interval semantics.
- Depends on: WP01 shared engine

### V1-N19 - deferred

- Vector: Attempt revision changes, existing active binding remains
- Spec expected: conflict key persists by stable attempt ID; no reset
- Not covered here: Conflict-key persistence across attempt revisions needs stored active bindings.
- Depends on: WP03 / WP01

### V1-N20 - partial

- Vector: Same source/distinct group equal content; different sources identical text; repeated experiments
- Spec expected: distinct identities; candidate only; no merge/block
- Covered by WP02 pure logic: Within one response, equal content is advisory only and different counts are not duplicates; identity is never content-derived.
- Not covered here: Same-source/other-source/other-request comparisons need the authorized store.
- Depends on: WP01 / WP03
- Tests:
  - `test_groups.SiblingAndAggregateTest.test_equal_content_groups_are_advisory_only_n03b_n20`
  - `test_groups.SiblingAndAggregateTest.test_repeated_experiment_with_different_counts_is_not_a_duplicate`

### V1-N21 - deferred

- Vector: Cross-domain equal-content probe
- Spec expected: no comparison/count/ID disclosure
- Not covered here: The pure layer performs no cross-request or cross-domain comparison at all; the non-disclosure of cross-domain probes is a Store/service property.
- Depends on: WP01

### V1-N22 - executed_pure

- Vector: `field_evidence` uses `basis:"trusted_context"` with an invented/unauthorized `context_ref`
- Spec expected: `GROUP_TRUSTED_CONTEXT`; no fallback; identifier not echoed
- Covered by WP02 pure logic: Invented/unauthorized context_ref blocks the group with GROUP_TRUSTED_CONTEXT, no fallback, identifier not echoed. RP01: a present trusted reference is validated for every evidence basis; V1 reference surface is capture metadata only.
- Tests:
  - `test_groups.TrustedContextTest.test_n22_invented_context_ref_in_field_evidence`
  - `test_groups.TrustedContextTest.test_reference_time_naming_an_undisclosed_entry`
  - `test_groups.TrustedContextTest.test_context_ref_outside_the_permitted_surface`
  - `test_rp01_p1_reproduction.P102ExactProvenance.test_derived_basis_still_validates_a_present_trusted_context_reference`
  - `test_rp01_repairs.P102ProvenanceControls.test_trusted_reference_in_evidence_is_checked_for_every_basis`
  - `test_rp01_repairs.P2ContextShapeAndBinding.test_trusted_reference_surface_is_capture_metadata_only`

### V1-N23 - executed_pure

- Vector: `context_ref` resolves but supplied value differs from `context.trusted_context`
- Spec expected: `GROUP_TRUSTED_CONTEXT`; no coercion
- Covered by WP02 pure logic: Resolving ref with a different or differently-typed value blocks with GROUP_TRUSTED_CONTEXT; no coercion.
- Tests:
  - `test_groups.TrustedContextTest.test_n23_resolving_ref_with_different_value`
  - `test_groups.TrustedContextTest.test_value_type_must_match_exactly`

### V1-N23b - executed_pure

- Vector: `TimeExpr.reference_time` resolves to a disclosed ref but its value is mismatched
- Spec expected: `GROUP_TRUSTED_CONTEXT`; relative time unresolved; no processing-time or neighboring-value fallback
- Covered by WP02 pure logic: reference_time mismatch blocks the group; no processing-time or neighboring-value fallback exists; untrusted-clock contexts leave relative time unresolvable (DC-01/CK-2). RP01: unusable offsets (-00:00, out-of-range) cannot establish a trusted reference; I-09 omission variant.
- Tests:
  - `test_groups.TrustedContextTest.test_n23b_reference_time_value_mismatch_leaves_relative_time_unresolved`
  - `test_groups.TrustedContextTest.test_dc01_resolved_relative_time_without_reference_time_is_blocked`
  - `test_groups.TrustedContextTest.test_dc01_untrusted_clock_context_makes_a_relative_reference_unresolvable`
  - `test_groups.TrustedContextTest.test_no_processing_time_fallback_exists`
  - `test_rp01_repairs.P104AndI09ContextVariants.test_relative_time_stays_unresolved_when_no_reference_was_disclosed`
  - `test_rp01_p1_reproduction.P104TrustedClockValidity.test_unusable_or_unknown_offsets_cannot_establish_a_trusted_reference`
  - `test_rp01_repairs.P104AndI09ContextVariants.test_untrusted_variant_omits_both_fields_but_keeps_the_trusted_context_object`

### V1-N24 - partial

- Vector: Attempt has neither `attempt_realizes_plan` edge nor `unknowns` entry for `plan_ref`
- Spec expected: `GROUP_SEMANTIC`; missing mandatory reference without unknown reason
- Covered by WP02 pure logic: Edge-xor-unknown rule yields GROUP_SEMANTIC when both plan edge and plan_ref unknown are absent. RP03: identity, attribute completeness and relation status are independent; pending needs the catalog-declared endpoint declaration (RD-01).
- Not covered here: Which slots a type requires comes from the catalog (test-double slot rules used).
- Depends on: WP01 / WP04
- Tests:
  - `test_groups.UnknownSlotTest.test_n24_attempt_without_plan_edge_and_without_unknown`
  - `test_classification.Section42RowsTest.test_missing_mandatory_reference_without_unknown_reason_is_group_semantic`
  - `test_rp01_repairs.P103PendingAndMandatoryEdges.test_edge_or_unknown_slot_is_exactly_one`
  - `test_rp03_identity.IdentifiedParticipant.test_r2_the_exact_r03_source_unknown_material_stated`
  - `test_rp03_identity.IdentifiedParticipant.test_r3_unknown_attributes_inferred`
  - `test_rp03_identity.IdentifiedParticipant.test_r4_unknown_attributes_do_not_make_pending_legal`
  - `test_rp03_identity.DeclarationConditions.test_r6a_missing_declaration`

### V1-N25 - partial

- Vector: Binding has neither `binding_uses_configuration` edge nor `unknowns` entry for `configuration_ref`
- Spec expected: `GROUP_SEMANTIC`; no template/latest fallback
- Covered by WP02 pure logic: Same rule for configuration_ref; no template/latest fallback. RP01: mandatory binding_of_attempt / binding_uses_instrument edges cannot be replaced by an unknown.
- Not covered here: Catalog slot declarations (test double).
- Depends on: WP01 / WP04
- Tests:
  - `test_groups.UnknownSlotTest.test_n25_binding_without_configuration_edge_and_without_unknown`
  - `test_rp01_repairs.P103PendingAndMandatoryEdges.test_edge_only_slots_are_mandatory_in_the_cf01_group`
  - `test_rp01_repairs.P103PendingAndMandatoryEdges.test_edge_only_slot_cannot_be_replaced_by_an_unknown`
  - `test_rp03_identity.DeclarationConditions.test_pending_cannot_satisfy_a_mandatory_actual_use_slot`

### V1-N26 - executed_pure

- Vector: An `unknowns` entry carries an object ID, revision or free-text identity
- Spec expected: `GROUP_SEMANTIC`; unknown is not an endpoint
- Covered by WP02 pure logic: An unknowns entry carrying any identity-like field is GROUP_SEMANTIC; reason and field evidence are required.
- Tests:
  - `test_groups.UnknownSlotTest.test_n26_unknown_entry_carrying_an_identity_is_not_an_endpoint`
  - `test_groups.UnknownSlotTest.test_unknown_entry_requires_reason_slot_and_evidence`

### V1-N27 - partial

- Vector: Pre-dispatch request/instance/lineage mismatch vs post-restore response from old lineage
- Spec expected: `REQ_BINDING` vs `REC_OLD_LINEAGE`; different lifecycle points, no shared alias
- Covered by WP02 pure logic: REQ_BINDING and REC_OLD_LINEAGE are distinct codes, details and gate positions. RP01: three lifecycle points (pre-dispatch binding, parsed echo mismatch, old-lineage recovery) are distinct.
- Not covered here: The two real lifecycle points (pre-dispatch vs post-restore) are not exercised.
- Depends on: WP01 / WP05
- Tests:
  - `test_envelope.LocalGateTest.test_pre_dispatch_binding_failure_is_req_binding_and_distinct_from_old_lineage`
  - `test_envelope.LocalGateTest.test_gate_order_is_lineage_then_authority_then_binding`
  - `test_rp01_repairs.P2ReceivedRequestLifecycle.test_pre_dispatch_binding_failure_was_never_parsed`
  - `test_rp01_repairs.I04GateOrderAgreesWithTheDocumentedRanking.test_pre_parse_gate_order`

### V1-N28 - partial

- Vector: Calibration edge present but not an exact authorized pinned revision
- Spec expected: `GROUP_REF_UNAVAILABLE`; no template/latest fallback; no derived validity substitution
- Covered by WP02 pure logic: An exact pin not in the disclosed snapshot is GROUP_REF_UNAVAILABLE; never retargeted to latest or a template.
- Not covered here: Authorization of the exact pair and the calibration profile semantics.
- Depends on: WP01 / WP04
- Tests:
  - `test_groups.ReferenceTest.test_calibration_style_pin_must_be_an_exact_disclosed_pair`
  - `test_groups.ReferenceTest.test_pin_never_retargets_to_latest`
  - `test_rp01_repairs.P2ContextShapeAndBinding.test_source_text_digest_and_catalog_version_are_reverified`

### V1-N29 - executed_pure

- Vector: §5.6 `base` with descending, singleton, empty, duplicate, boolean or zero revision value (proposed DS-12-P02 amendment)
- Spec expected: `APPR_DIGEST_MISMATCH`; no repair, reduction or reordering
- Covered by WP02 pure logic: All seven listed non-canonical forms (descending, singleton, empty, duplicate, boolean, [true,3], zero) refused with APPR_DIGEST_MISMATCH and never repaired, reduced or reordered; reference digests differ from the derived binding.
- Not covered here: Refusal at the real approval and admission call sites (WP03); digest equality against the WP01 engine.
- Depends on: WP03 / WP01
- Tests:
  - `test_revision_set.V1N29NoncanonicalBaseTest.test_each_vector_listed_in_the_spec_is_refused`
  - `test_revision_set.V1N29NoncanonicalBaseTest.test_precise_reasons_for_each_spec_vector`
  - `test_revision_set.V1N29NoncanonicalBaseTest.test_silent_reduction_to_the_current_revision_is_not_accepted`
  - `test_spec_fixtures.P13DigestTest.test_n29_reference_digests_differ_from_the_derived_binding`
