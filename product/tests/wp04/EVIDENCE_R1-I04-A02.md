
# R1-I04-A02 early scientific catalog evidence

**Candidate for independent early-definition review.** The implementation parent is
`9430790fd8232ded9b7a2646d14ba6e99d6b9c51`. Claim authority is recorded at
`4e6a4998f2d7078cb64075bab1a1d54526c6f046`. The draft is
`wp04-science-1`, format `prims.wp04.logical-definitions/1`; all 29 owned object
and 26 writable relation definitions in this draft are version 1. There are 26
source-backed relation views and three shared usage profiles. Fixture format is
`prims.wp04.science-fixtures/1`.

## Coverage and accepted sources

| Source | Definition coverage | Fixture coverage |
|---|---|---|
| DS-04 §§2–6, SC §§5–7, 10.1 | Optional material referent, specimen, specimen state, event and participation, plan, experiment attempt, observation, consumable batch, actual-use binding and physical place. Includes derivation, state and place relations, plan and actual batch use, observation and exact actual-use pins. | Cut and rinse a coupon, keep a failed trial and a completed repeat, retain the plan and observations, report an unresolved target and lot, record batch use, place and custody. |
| DS-05 §§2–6, SC §§5–7, 10.1 | Instrument, component, structure group, installation epoch, template, configuration state, calibration, adjustment, configuration verification, optional incident and instrument state. Installations and configuration/calibration/verification relationships use their source records. | Optical-path host, replacement and reinstallation, intended vs reported settings, C2 and C3 states, same-state correction, calibration as-found/as-left, scoped verification, unknown validity and incident onset. |
| DS-07 §§2–6, DS-02 data §§1, 3, 5 and assertion §§1–5, DS-03 file identity §§1, 4, SC §10 | Analysis attempt and input binding, derived value, figure and panels, manuscript work and version, scoped evidence link and package. Uses shared dataset, selection, artifact revision, source excerpt and claim contracts. | Frozen dataset members and selection, alternative analyses with exact inputs, a derived quantity and representation, manuscript versions and distinct assessments, and a package with a stated unavailable dependency. |

Sources were read at the implementation parent, using the acceptance supplement
to resolve historical candidate labels. The DS-04/05/07 texts match the accepted
logical design at `9538dd03c712c257542000ca0a70e083682a7138`. WP04's package
and SC (DS-12 physical store contract) match the accepted engineering plan at
`402cc5b933bae3e9b18356e88a51f3c4ee0f94e8`. DS-10 §14 and the engineering
acceptance apply PIN-01 §5.6 from `9779309cb0d7e08079db1dfdb7dee1fd1a92721e`.
The full R1-I04 context build was checked against 21 checkout fingerprints and
21 committed source identities. The scoped readiness check returned no
prerequisite holds. The shared claim and Owner dispatch authorize this draft.

The synthetic example has 52 record revisions, 49 relation assertions, 15
shared reference stubs and nine source entries. All file-dependent examples
use abstract references. The shared stubs describe inputs to this example
and are excluded from the 29 owned types. A native locator can remain
unresolved in a frozen membership while a later dataset version pins the
artifact. Exact recorded existence and present byte availability are
independent.

## Requested WP01 interface decisions

The draft describes logical definitions and uses DS-10 typed values and the
shared references. It is a WP04 input to I-1. Compared read-only against
Foundation candidate `5024bd095dee5ab5c48d01d6b7eb3b4bfe5a0a57`,
its parser accepts a catalog envelope of `version`, `object_types` and
`relation_types`, with scalar attribute kinds and enumerated qualifiers.
The following mapping decisions are requested before installation.

| Interface request | Logical draft to preserve |
|---|---|
| Specify catalog composition and immutable membership for I-1. | The simplest projection carries `kind`, `type_version` and supported field definitions into the object entries, and endpoint and qualifier constraints into relation entries. Confirm how the installed catalog expresses requiredness, conditional fields, nested objects/lists, versioned value profiles, typed qualifiers, allowed endpoint pairs, cardinality, acyclicity, and conflict metadata. Confirm draft keys with no accepted wire spelling, including `consumable_batch` mapped to kind `batch`. Preserve the narrow DS-10 fixture catalog and its immutable versions when wider definitions share keys. WP01 controls the installed catalog version and computes the accepted `prims.catalog/1` digest under the DS-10 §3.1 profile. |
| Confirm the typed slots and relationship lowering. | `fields` is the logical input surface. `links` names relation-backed fields; `relation_views` read their source records/relations. Lower ActorRefs into `actor_slot` and identifiers into shared `identifier_claim` rows per PIN-02. Clarify the reference table and qualifier representation for shared/non-record references (actors in participation, regions, exact source excerpts, artifact revisions, reader index and authorization). Keep typed slots when they cannot be represented by the current relation FK. Confirm projection for nested exact references, time provenance, pending role bindings, and `unknowns.<slot>` with field evidence. Map `located_at` only to physical `place`; custody is one evidenced state plus its pinned subject and ActorRef under PIN-03. |
| Confirm actual-use admission and record versioning. | Preserve four DS-10 binding relations, including optional calibration pins. PIN-04 uses `binding_uses_instrument` with the actual instrument and role, and optical path as a structure group owned by its host. Keep the conflict key on stable attempt/instrument IDs and role, half-open intervals, explicit unknown/ongoing distinctions, transition evidence identity, and separate calibration validity. Confirm support for exact point/segment scope outside the V1 interval profile. Clarify representation of an authored plan revision and how the shared link/qualifier mapping preserves both past pins and actual successor changes. |
| Specify use of shared science/external references. | Supply exact dataset/member/selection, native artifact and claim reference targets, logical versus historical reference resolution, native manuscript version sources, and package inclusion/digest obligations. The draft pins those contracts, including explicit unresolved or unavailable cases. Confirm lowering for evidence kind/panel qualifiers, package manifests and reader index through the applicable WP01/WP05 interfaces. |

PIN-01 remains a shared engine responsibility. The pure tests inspect original
DS-10 §2.8 and §5.6 vectors in place. They observe cf01's bound evidence and
lack of a shared-transition anchor or calibration edge, and the exact
revision pairs in the V1-P13 proposal and approval. Digest reproduction,
V1-N29 rejection, group authorization and CAS behavior are shared-engine checks.

## Case traceability

`test_` prefixes are omitted below. A pure check demonstrates a field,
constraint or fixture invariant. Service effects listed in the last column
are follow-on obligations.

| Cases | Pure checks in `test_science_definitions.py` | Follow-on evidence |
|---|---|---|
| D4-P01, P08, P09; D4-N03, N06, N21 | `required_optional_and_unknown_fields`, `specimen_state_repeat_and_pending_roles`, `actor_and_identifier_slots`, `authoritative_ds10_vectors_remain_distinct_from_fixture` | Admission and scoped dedup, per-field grounding and non-disclosure. |
| D4-P02–P05, P12; D4-N01, N04, N09, N10 | `specimen_state_repeat_and_pending_roles`, `fixture_revision_lineage` | Validate event lineage and pending contribution mapping during admission; preserve history after corrections. |
| D4-P06 | `specimen_state_repeat_and_pending_roles`, `fixture_revision_lineage` | Impact review names the affected observations. |
| D4-P07; D4-N02 | `specimen_state_repeat_and_pending_roles`, `fixture_records_and_relations_match_draft` | Actual-use queries and evidence of execution. |
| D4-P10, P11; D4-N05, N08, N11, N12 | Where relevant, declared lifecycle, occurrence, quantity and provenance fields. D4-N08 stock arithmetic is RV-07. | Consumption/query retention; equivalent manual and assisted admission; attribution versus invented times/completion; rights-before-discovery. |
| D4-N07 | `quantity_literal_zero_and_missing_unit` | Unit vocabulary, quantity comparability and raw-source retention if structured admission fails. |
| D4-P13, P14, P18, P19; D4-N13, N18, N19 | `binding_bounds_and_missing_evidence`, `fixture_revision_lineage`, `authoritative_ds10_vectors_remain_distinct_from_fixture`. Checks inspect shared anchor identity, codes, stable keys and old/new calibration pins. | SC §7 and IV-T classification, overlap/conflict rechecks, required acknowledgment and database enforcement. |
| D4-P15–P17; D4-N14–N17 | `unknown_binding_requires_either_pin_or_grounded_unknown`, `optical_path_and_configuration_history`, `exact_pins_and_logical_navigation`, `fixture_revision_lineage` | Shared catalog and admission enforcement, including repeated representation and history constraints. |
| D4-P20; D4-N20 | `installation_adjustment_and_calibration` | Evaluate calibration applicability and preserve actual-use history in the service. |
| D5-P01; D5-N01, N08 | `actor_and_identifier_slots`, `required_optional_and_unknown_fields` | Enforce verified identifier scope, current access and evidence. |
| D5-P02–P05, P07, P08, P12; D5-N05–N07 | `installation_adjustment_and_calibration`, `optical_path_and_configuration_history`, `fixture_revision_lineage` | Installation conflict admission, scoped impact candidates, service revision enforcement. |
| D5-P06, P13, P15–P18; D5-N02, N03, N09, N13, N15–N18 | `unknown_binding_requires_either_pin_or_grounded_unknown`, `optical_path_and_configuration_history`, `exact_pins_and_logical_navigation`, `binding_bounds_and_missing_evidence` | Admission, derived inverse queries and calibration context resolution. |
| D5-P09, P14; D5-N04 | `installation_adjustment_and_calibration` shows unknown validity bounds and a reported binding spanning the old bound. | Time/range/condition-based applicability checks and scoped review candidates. |
| D5-P10, P11; D5-N10, N11, N12 | D5-N12 setting and quantity fields keep scoped types and value provenance. Monitoring remains outside R1. | Manual admission, domain authorization and disclosure, sensor/sample-plane comparability and provenance checks. |
| D5-N14; D7-P13; D7-N13 | `analysis_figure_manuscript_and_evidence` | Shared admission rejects substitute binding types. |
| D7-P01–P04, P14; D7-N01, N02, N06 | `analysis_figure_manuscript_and_evidence`, `incomplete_quantitative_and_publication_chains`, `fixture_revision_lineage`, `dataset_member_resolution_is_not_retroactive` | Storage preserves alternatives and immutable historical sources; verify provenance through the service. |
| D7-P05, P08, P10, P11; D7-N07 | D7-P11 uses the shared claim profile. Native feedback, retraction and correction impact operations are deferred. | Scoped dependent review, attributed feedback and retraction records, separate claim revision/scope and affected historical output. |
| D7-P06, P07; D7-N04, N09, N11, N14 | `incomplete_quantitative_and_publication_chains` checks limitations and the package declaration. | I-2/WP05 export, recipient-readable extraction, only authorized members and safe non-disclosure; DS-11 independently verifies backup/recovery. |
| D7-P09, P12; D7-N03, N05, N08, N10 | `analysis_figure_manuscript_and_evidence`, `incomplete_quantitative_and_publication_chains`; separate roles, individual scopes and raster limitation. | Assessment and publication remain independent through admission and query; citation workflow belongs to DS-08. |
| D7-N12 | Website/publication action is RV-11. | Separate authority and implementation if dispatched. |

## Checks performed

- **PASS** `python -B -m unittest discover -s product/tests/wp04`, 18 tests
  using managed CPython 3.12.
- **PASS** `python -B -m unittest discover -s tests`, 55 governance tests.
- **PASS** `python -B scripts/context.py validate`, 30 requirements, 12
  decisions and 19 task records checked.
- **PASS** `python -B scripts/context.py check R1-I04` and
  `python -B scripts/context.py build R1-I04` for the scoped locator.
- **NOT_RUN** installed catalog/DDL and admission, authorization and
  disclosure enforcement, canonical digest and PIN-01 rejection tests,
  full interval enforcement, service query, I-2 native file effects,
  byte export, backup/recovery, installed Windows and full WP04/release
  verification. The candidate is entirely synthetic and requires no runtime
  store, dependency installation or provider.

## Changed paths

- `product/prims/catalog/definitions/science-v1.json`
- `product/fixtures/science/optical-coupon-v1.json`
- `product/tests/wp04/test_science_definitions.py`
- `product/tests/wp04/EVIDENCE_R1-I04-A02.md`
