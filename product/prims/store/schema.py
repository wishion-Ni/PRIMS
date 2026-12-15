"""Executable SQLite schema v1 for the I-1 kernel (DS-12 SC §§1–9, 11–13, 15).

Candidate interface ``wp01-i1/6`` adds the immutable ``request_outcome``
table (CR-L1-02) and the scoped rejection-invalidation trigger (CR-L1-04).
The frozen ``wp01-i1/5`` schema digest is historical; stores carrying that
digest are rejected by the existing fail-closed schema-identity check.

RP01 F-01 tightens ``request_outcome`` to the approved finite outcome/error
matrix, binds matched held outcomes through an explicit unique held identity,
and enforces same-commit terminal effects and no later contradictory proposal.

CR07: candidate interface ``wp01-i1/7`` additionally admits ``REQ_CONTEXT_STALE`` as a
matched ``held`` terminal code (DS-09 §7.2, DS-10 §4.2: a response whose source
or catalog went stale after dispatch is held and consumed). Stores carrying the
``wp01-i1/6`` digest are rejected by the same fail-closed check.

Single owner: WP01. Other packages request changes; they never write DDL.

Rules realized here (SC §1):

- STRICT tables; ``PRAGMA foreign_keys=ON`` is mandatory and never switched
  off; circular references use named ``DEFERRABLE INITIALLY DEFERRED`` FKs
  only (never ``defer_foreign_keys``).
- Domain consistency by composite keys (SC §4.3): every domain-scoped child
  references its parent with a composite FK that includes ``domain_id``;
  every row carrying an ``operation_pk`` references
  ``operation(operation_pk, domain_id)``.
- Every authoritative row carries ``created_seq`` that must equal the newest
  ``commit_log.seq`` (the commit-log row of its own transaction).
- Immutable rows abort on UPDATE/DELETE; lifecycle-mutable rows permit
  UPDATE only of named columns through transition triggers. R1 has no delete
  path for authoritative rows.
- Trigger failures raise fixed ``PRIMS:<RULE>`` messages that never contain
  row values.

DC-02 (request-bound pins) and DC-04 (issuer-bound operation scope) are
structural, see :data:`DC02_NOTES` / :data:`DC04_NOTES`.

Deliberately **not** in schema v1 (each needs an owner decision or belongs
to I-2 and will arrive by forward migration): ``exclusive_interval`` /
``interval_transition`` / ``record_time_index`` (IV-T requires an
unknown-end vs ongoing distinction that the SC §7 enumeration conflates —
WP03 change request), ``identity_resolution`` (kind/status vocabulary is not
defined), ``actor_alias`` (referenced, never defined), ``source_attachment``,
file/dataset/artifact/managed-byte/effect tables (WP04/WP05, I-2).
"""

from __future__ import annotations

from dataclasses import dataclass

import hashlib
import sqlite3
from functools import lru_cache

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Closed vocabularies (exact wire strings where a DS-09/10 value is stored)

KINDS = (
    # DS-02 core
    "assertion", "claim", "dataset", "selection", "note_derived", "generic",
    # DS-04 (+ place, PIN-03)
    "material", "specimen", "specimen_state", "plan", "attempt", "event", "observation", "batch",
    "configuration_use_binding", "place",
    # DS-05
    "instrument", "component", "structure_group", "installation_epoch", "configuration_template",
    "configuration_revision", "calibration", "adjustment", "verification", "incident", "instrument_state",
    # DS-07
    "analysis_attempt", "analysis_input_binding", "derived_value", "figure", "manuscript_work",
    "manuscript_version", "evidence_link", "evidence_package",
)

CAPABILITIES = ("capture", "read", "search", "propose", "review", "admit", "correct", "manage_files", "backup",
                "restore", "export", "ai_egress", "setup_repair")

WIRE_OPERATION_KINDS = ("capture", "admission")
SC_LOCAL_OPERATION_KINDS = ("capture_correction", "manual_create", "manual_revise", "review_edit", "review_reject",
                            "review_reopen", "review_defer", "review_approve", "intake", "checkpoint", "backup",
                            "restore_inspect", "recovery_candidate", "promote", "retire", "migrate", "rollback")
#: WP01 physical-only additions (never emitted in a DS-09/10 preimage).
WP01_LOCAL_OPERATION_KINDS = ("genesis", "catalog_load", "actor_create", "domain_create", "policy_revise",
                              "grant_issue", "grant_revoke", "incident_resolve", "alias_add", "identifier_claim_add",
                              "route_register", "held_dispose")
OPERATION_KINDS = WIRE_OPERATION_KINDS + SC_LOCAL_OPERATION_KINDS + WP01_LOCAL_OPERATION_KINDS

#: Commit kinds an ``active`` primary lineage accepts (everything ordinary).
ORDINARY_TXN_KINDS = tuple(k for k in OPERATION_KINDS if k not in (
    "genesis", "restore_inspect", "recovery_candidate", "promote", "retire", "migrate", "rollback"))
#: Kinds a ``quiescing`` lineage still accepts.
QUIESCING_TXN_KINDS = ("retire", "incident")
#: Kinds a restore/recovery copy accepts in ``staging``/``recovery_isolated``.
RECOVERY_TXN_KINDS = ("restore_inspect", "recovery_candidate", "promote", "migrate", "rollback")
#: Transactions that carry no operation (SC §8.3 T-REQ/T-DISPATCH/T-INGEST, §11 T-INCIDENT).
NON_OPERATION_TXN_KINDS = ("incident", "request", "dispatch", "ingest")
TXN_KINDS = OPERATION_KINDS + NON_OPERATION_TXN_KINDS

OPERATION_STATES = ("started", "effect_pending", "completed", "failed_no_effect", "unknown", "held")
DESIGNATION_STATES = ("staging", "ready", "active", "quiescing", "retired", "recovery_isolated", "blocked")
STORE_ROLES = ("primary", "restore_inspection", "recovery_candidate", "retired", "recovery_isolated")
ORIGIN_KINDS = ("genesis", "handoff", "disaster_replacement", "restore_inspection", "recovery_candidate",
                "promotion", "migration", "rollback")
CHANNELS = ("quick_note", "manual_entry", "import", "conversation_source")
SUBMISSION_MODES = ("interactive", "byte_import", "manual_structured")
CLOCK_STATUSES = ("device_clock", "user_stated", "unknown_offset", "suspect")
EVIDENCE_BASES = ("source_anchor", "trusted_context", "derived", "unknown")
CERTAINTIES = ("explicit_statement", "deterministic_normalization", "contextual_resolution",
               "inferred_interpretation", "generated_suggestion", "unknown", "conflict")
EPISTEMIC_STATUSES = ("reported", "measured", "derived", "estimated", "assumed", "inferred", "unknown")
EVIDENCE_STATUSES = ("stated", "inferred", "pending")
MATCH_CLASSES = ("identifier", "exact_alias", "scoped_context", "substring")
ATTEMPT_STATES = ("prepared", "dispatched", "response_received", "not_sent", "timeout", "unknown", "cancelled")
REQUEST_OUTCOMES = ("not_sent", "rejected", "held", "committed")
#: The finite RD-05 terminal error codes.  ``REC_OLD_LINEAGE`` and
#: ``REC_ATTEMPT_NOT_FOUND`` remain unbound held-response reasons only.
REQUEST_OUTCOME_CODES = (
    "REQ_CONTEXT_STALE", "REQ_BINDING", "REQ_SOURCE",
    "RESP_STRUCTURE", "RESP_SCHEMA", "RESP_SOURCE_INTEGRITY", "RESP_DOMAIN",
    "NO_REVIEWABLE_GROUP",
)
APPROVAL_STATUSES = ("active", "invalidated", "suspended", "consumed")
INCIDENT_KINDS = ("receipt_digest_mismatch", "receipt_links_mismatch", "missing_receipt",
                  "approval_binding_mismatch", "ack_mismatch", "base_noncanonical", "managed_bytes_missing",
                  "digest_mismatch", "pointer_mismatch", "lineage_conflict", "schema_mismatch")
RECEIPT_KINDS = ("capture", "admission", "manual", "local")


@dataclass(frozen=True)
class ReceiptProfile:
    """A receipt kind: its body ``schema`` name and, defined separately, its DS-10 §3.2 digest domain."""
    receipt_kind: str
    schema: str
    digest_domain: str
    wire: bool          # a DS-09/DS-10 wire receipt (exact body validated by the kernel) or physical-only


#: Receipt profiles (schema ``RECEIPT_KINDS``). The physical WP01 profiles keep their historical digest
#: domains; ``admission`` is the DS-10 §5.5 wire receipt (fixture digest ``sha256:85bcb69b…``).
RECEIPT_PROFILES = {
    "capture": ReceiptProfile("capture", "prims.store.capture_receipt/1", "prims.store.capture_receipt/1", False),
    "manual": ReceiptProfile("manual", "prims.store.manual_receipt/1", "prims.store.manual_receipt/1", False),
    "local": ReceiptProfile("local", "prims.store.local_receipt/1", "prims.store.local_receipt/1", False),
    "admission": ReceiptProfile("admission", "prims.admission.receipt/1", "prims.admission.receipt/1", True),
}

#: Issuers seeded at genesis (DC-04). ``cli`` is the only attested value
#: (DS-10 §5.5); other client surfaces are added by a reviewed migration.
SEEDED_ISSUERS = (("cli", "PRIMS developer command line and in-process facade callers"),)

DC02_NOTES = (
    "proposal(domain_id, request_id) -> proposal_request: one proposal per request, same domain",
    "proposal_group(proposal_id, domain_id, request_id) -> proposal: a group belongs to its proposal's request",
    "group_state(group_id, proposal_id, request_id) -> proposal_group; (proposal_id, proposal_revision) -> "
    "proposal_revision",
    "group_pin(request_id, object_id, object_revision) -> request_candidate: pins are exact candidate pairs",
    "group_pin(group_id, proposal_revision, request_id) -> group_state (deferred): the pin's request is the "
    "group's own request",
    "pins-first sealing: pins precede their group_state; group_state verifies base_canonical == derivation "
    "from its pins; later pin inserts abort",
    "request_candidate rows precede request_context; context verifies set equality with context.candidates",
    "approval_pin(group_id, proposal_revision, object_id, object_revision) -> group_pin; approval verifies "
    "full set equality (count) and seals; later approval_pin/approval_ack inserts abort",
)

DC04_NOTES = (
    "CHECK((operation_kind='capture') = (issuer IS NULL))",
    "operation.issuer -> operation_issuer(issuer): only registered issuers",
    "partial UNIQUE(store_instance_id, lineage_id, domain_id, actor_id, operation_kind, operation_id) "
    "WHERE operation_kind='capture'",
    "partial UNIQUE(store_instance_id, lineage_id, domain_id, issuer, actor_id, operation_kind, operation_id) "
    "WHERE operation_kind<>'capture' (issuer is NOT NULL there, so NULL-distinctness cannot bypass it)",
)


def _in(values) -> str:
    return "(" + ",".join("'" + v + "'" for v in values) + ")"


def _id(col: str, nullable: bool = False) -> str:
    """ASCII opaque-identifier shape (also makes json_quote == Python quoting)."""
    expr = (f"({col} GLOB '[a-z]*' AND {col} NOT GLOB '*[^A-Za-z0-9_]*' AND instr({col}, '_') > 1 "
            f"AND length({col}) <= 97)")
    return f"({col} IS NULL OR {expr})" if nullable else expr


def _opid(col: str) -> str:
    return (f"(length({col}) BETWEEN 1 AND 128 AND {col} GLOB '[A-Za-z0-9]*' "
            f"AND {col} NOT GLOB '*[^A-Za-z0-9_.:-]*')")


def _digest(col: str, nullable: bool = False) -> str:
    expr = f"({col} GLOB 'sha256:*' AND length({col}) = 71 AND substr({col}, 8) NOT GLOB '*[^0-9a-f]*')"
    return f"({col} IS NULL OR {expr})" if nullable else expr


def _text(col: str, max_len: int = 4000, nullable: bool = False, allow_empty: bool = False) -> str:
    lo = 0 if allow_empty else 1
    expr = f"(instr(CAST({col} AS BLOB), x'00') = 0 AND length({col}) BETWEEN {lo} AND {max_len})"
    return f"({col} IS NULL OR {expr})" if nullable else expr


def _utc(col: str, nullable: bool = False) -> str:
    expr = f"(length({col}) BETWEEN 20 AND 40 AND julianday({col}) IS NOT NULL)"
    return f"({col} IS NULL OR {expr})" if nullable else expr


def _json(col: str, typ: str | None = None, nullable: bool = False, max_bytes: int | None = None) -> str:
    parts = [f"json_valid({col})"]
    if typ:
        parts.append(f"json_type({col}) = '{typ}'")
    if max_bytes:
        parts.append(f"length(CAST({col} AS BLOB)) <= {max_bytes}")
    expr = "(" + " AND ".join(parts) + ")"
    return f"({col} IS NULL OR {expr})" if nullable else expr


SEQ = "INTEGER NOT NULL REFERENCES commit_log(seq)"

# ---------------------------------------------------------------------------
# Tables

TABLES: list[str] = [
    # --- store identity, lineage, writer designation (SC §3) -------------
    f"""CREATE TABLE commit_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT REFERENCES commit_seal(seq) DEFERRABLE INITIALLY DEFERRED,
  lineage_id TEXT NOT NULL REFERENCES lineage(lineage_id) DEFERRABLE INITIALLY DEFERRED,
  txn_kind TEXT NOT NULL CHECK (txn_kind IN {_in(TXN_KINDS)}),
  operation_pk TEXT REFERENCES operation(operation_pk) DEFERRABLE INITIALLY DEFERRED,
  actor_id TEXT REFERENCES actor(actor_id) DEFERRABLE INITIALLY DEFERRED,
  policy_revision INTEGER CHECK (policy_revision IS NULL OR policy_revision >= 1),
  committed_utc TEXT NOT NULL CHECK {_utc('committed_utc')},
  CHECK ((txn_kind IN {_in(NON_OPERATION_TXN_KINDS)}) = (operation_pk IS NULL))
) STRICT""",
    # A transaction's last statement seals its commit_log row; the deferred FK above makes an
    # unsealed transaction fail at COMMIT, and sealed seqs accept no further rows (REL-03).
    """CREATE TABLE commit_seal (
  seq INTEGER PRIMARY KEY REFERENCES commit_log(seq)
) STRICT""",
    f"""CREATE TABLE store_meta (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  store_id TEXT NOT NULL CHECK {_id('store_id')},
  store_instance_id TEXT NOT NULL CHECK {_id('store_instance_id')},
  store_role TEXT NOT NULL CHECK (store_role IN {_in(STORE_ROLES)}),
  current_lineage_id TEXT NOT NULL,
  schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
  canonical_profile TEXT NOT NULL CHECK (canonical_profile = 'prims.canonical/python-sorted-json/1'),
  digest_profile TEXT NOT NULL CHECK (digest_profile = 'prims.canonical/python-sorted-json/1'),
  dev_profile INTEGER NOT NULL CHECK (dev_profile IN (0, 1)),
  created_utc TEXT NOT NULL CHECK {_utc('created_utc')},
  created_seq {SEQ},
  FOREIGN KEY (current_lineage_id, store_instance_id, store_id)
    REFERENCES lineage(lineage_id, store_instance_id, store_id) DEFERRABLE INITIALLY DEFERRED
) STRICT""",
    f"""CREATE TABLE lineage (
  lineage_id TEXT PRIMARY KEY CHECK {_id('lineage_id')},
  store_id TEXT NOT NULL CHECK {_id('store_id')},
  store_instance_id TEXT NOT NULL UNIQUE CHECK {_id('store_instance_id')},
  writer_generation INTEGER NOT NULL CHECK (writer_generation >= 1),
  origin_kind TEXT NOT NULL CHECK (origin_kind IN {_in(ORIGIN_KINDS)}),
  origin_operation_pk TEXT NOT NULL REFERENCES operation(operation_pk) DEFERRABLE INITIALLY DEFERRED,
  parent_lineage_id TEXT REFERENCES lineage(lineage_id),
  parent_cutoff_seq INTEGER CHECK (parent_cutoff_seq IS NULL OR parent_cutoff_seq >= 1),
  parent_snapshot_digest TEXT CHECK {_digest('parent_snapshot_digest', nullable=True)},
  ancestry_unknown_reason TEXT CHECK {_text('ancestry_unknown_reason', nullable=True)},
  created_utc TEXT NOT NULL CHECK {_utc('created_utc')},
  created_seq {SEQ},
  UNIQUE (lineage_id, store_instance_id),
  UNIQUE (lineage_id, store_instance_id, store_id),
  CHECK ((origin_kind = 'genesis') = (parent_lineage_id IS NULL AND ancestry_unknown_reason IS NULL)),
  CHECK (origin_kind = 'genesis' OR ((parent_lineage_id IS NULL) <> (ancestry_unknown_reason IS NULL))),
  CHECK ((parent_lineage_id IS NULL) = (parent_cutoff_seq IS NULL))
) STRICT""",
    f"""CREATE TABLE writer_designation (
  lineage_id TEXT PRIMARY KEY REFERENCES lineage(lineage_id),
  designation_state TEXT NOT NULL CHECK (designation_state IN {_in(DESIGNATION_STATES)}),
  state_seq {SEQ},
  created_seq {SEQ}
) STRICT""",
    f"""CREATE TABLE lineage_retirement (
  lineage_id TEXT PRIMARY KEY REFERENCES lineage(lineage_id),
  cutoff_seq INTEGER NOT NULL CHECK (cutoff_seq >= 1),
  cutoff_snapshot_digest TEXT NOT NULL CHECK {_digest('cutoff_snapshot_digest')},
  retirement_operation_pk TEXT NOT NULL REFERENCES operation(operation_pk),
  successor_lineage_id TEXT CHECK {_id('successor_lineage_id', nullable=True)},
  verified_utc TEXT NOT NULL CHECK {_utc('verified_utc')},
  created_seq {SEQ}
) STRICT""",
    f"""CREATE TABLE schema_migration (
  to_version INTEGER PRIMARY KEY CHECK (to_version >= 1),
  from_version INTEGER CHECK (from_version IS NULL OR from_version >= 1),
  migration_digest TEXT NOT NULL CHECK {_digest('migration_digest')},
  app_build TEXT NOT NULL CHECK {_text('app_build', 200)},
  applied_seq {SEQ},
  outcome TEXT NOT NULL CHECK (outcome IN ('genesis', 'applied')),
  created_seq {SEQ},
  CHECK ((outcome = 'genesis') = (from_version IS NULL))
) STRICT""",
    # --- authority (SC §4) -----------------------------------------------
    f"""CREATE TABLE actor (
  actor_id TEXT PRIMARY KEY CHECK {_id('actor_id')},
  actor_kind TEXT NOT NULL CHECK (actor_kind IN ('person', 'software', 'external_unspecified')),
  display_label TEXT NOT NULL CHECK {_text('display_label', 200)},
  created_seq {SEQ}
) STRICT""",
    f"""CREATE TABLE domain (
  domain_id TEXT PRIMARY KEY CHECK {_id('domain_id')},
  label TEXT NOT NULL UNIQUE CHECK {_text('label', 200)},
  domain_ordinal INTEGER NOT NULL UNIQUE CHECK (domain_ordinal >= 1),
  domain_status TEXT NOT NULL CHECK (domain_status IN ('active', 'restricted', 'retired')),
  current_policy_revision INTEGER NOT NULL CHECK (current_policy_revision >= 1),
  status_seq {SEQ},
  created_seq {SEQ},
  FOREIGN KEY (domain_id, current_policy_revision)
    REFERENCES domain_policy(domain_id, policy_revision) DEFERRABLE INITIALLY DEFERRED
) STRICT""",
    f"""CREATE TABLE domain_policy (
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  policy_revision INTEGER NOT NULL CHECK (policy_revision >= 1),
  authority_source TEXT NOT NULL CHECK (authority_source IN ('owner_local', 'external_reference')),
  external_reference TEXT CHECK {_text('external_reference', 400, nullable=True)},
  offline_rule TEXT NOT NULL CHECK (offline_rule IN ('durable_local', 'bounded_offline', 'online_dependent')),
  valid_from_utc TEXT NOT NULL CHECK {_utc('valid_from_utc')},
  valid_to_utc TEXT CHECK {_utc('valid_to_utc', nullable=True)},
  created_seq {SEQ},
  PRIMARY KEY (domain_id, policy_revision),
  CHECK ((authority_source = 'external_reference') = (external_reference IS NOT NULL)),
  CHECK (valid_to_utc IS NULL OR julianday(valid_to_utc) > julianday(valid_from_utc))
) STRICT""",
    f"""CREATE TABLE route (
  route_id TEXT NOT NULL CHECK {_id('route_id')},
  route_revision INTEGER NOT NULL CHECK (route_revision >= 1),
  transport_kind TEXT NOT NULL CHECK (transport_kind IN ('https_adapter', 'manual_bridge', 'dev_fixture')),
  recipient TEXT CHECK {_text('recipient', 400, nullable=True)},
  purpose TEXT NOT NULL CHECK {_text('purpose', 400)},
  prompt_template_version TEXT NOT NULL CHECK {_text('prompt_template_version', 200)},
  disclosure_scope TEXT NOT NULL CHECK {_json('disclosure_scope', 'array')},
  entitlement_ref TEXT CHECK {_text('entitlement_ref', 400, nullable=True)},
  cost_approval_ref TEXT CHECK {_text('cost_approval_ref', 400, nullable=True)},
  disclosure_approval_ref TEXT CHECK {_text('disclosure_approval_ref', 400, nullable=True)},
  created_seq {SEQ},
  PRIMARY KEY (route_id, route_revision)
) STRICT""",
    f"""CREATE TABLE route_status (
  route_id TEXT NOT NULL,
  route_revision INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'suspended', 'retired')),
  approved_by TEXT REFERENCES actor(actor_id),
  status_seq {SEQ},
  created_seq {SEQ},
  PRIMARY KEY (route_id, route_revision),
  FOREIGN KEY (route_id, route_revision) REFERENCES route(route_id, route_revision),
  CHECK (status <> 'approved' OR approved_by IS NOT NULL)
) STRICT""",
    f"""CREATE TABLE grant_ (
  grant_id TEXT PRIMARY KEY CHECK {_id('grant_id')},
  domain_id TEXT NOT NULL,
  policy_revision INTEGER NOT NULL,
  grantee_actor_id TEXT NOT NULL REFERENCES actor(actor_id),
  capability TEXT NOT NULL CHECK (capability IN {_in(CAPABILITIES)}),
  route_id TEXT,
  route_revision INTEGER,
  grant_status TEXT NOT NULL CHECK (grant_status IN ('active', 'revoked', 'superseded')),
  valid_to_utc TEXT CHECK {_utc('valid_to_utc', nullable=True)},
  operation_pk TEXT NOT NULL,
  status_seq {SEQ},
  created_seq {SEQ},
  FOREIGN KEY (domain_id, policy_revision) REFERENCES domain_policy(domain_id, policy_revision),
  FOREIGN KEY (route_id, route_revision) REFERENCES route(route_id, route_revision),
  FOREIGN KEY (operation_pk) REFERENCES operation(operation_pk) DEFERRABLE INITIALLY DEFERRED,
  CHECK ((route_id IS NULL) = (route_revision IS NULL)),
  CHECK ((capability = 'ai_egress') = (route_id IS NOT NULL))
) STRICT""",
    # --- catalog (SC §5) -------------------------------------------------
    f"""CREATE TABLE type_def (
  type_key TEXT NOT NULL CHECK (type_key GLOB '[a-z]*' AND type_key NOT GLOB '*[^a-z0-9_]*' AND length(type_key) <= 64),
  type_version INTEGER NOT NULL CHECK (type_version >= 1),
  type_id TEXT CHECK {_text('type_id', 128, nullable=True)},
  kind TEXT NOT NULL CHECK (kind IN {_in(KINDS)}),
  field_schema TEXT NOT NULL CHECK {_json('field_schema', 'object')},
  relation_profile TEXT NOT NULL CHECK {_json('relation_profile', 'object')},
  created_seq {SEQ},
  PRIMARY KEY (type_key, type_version)
) STRICT""",
    f"""CREATE TABLE relation_type_def (
  rel_type TEXT NOT NULL CHECK (rel_type GLOB '[a-z]*' AND rel_type NOT GLOB '*[^a-z0-9_]*' AND length(rel_type) <= 64),
  rel_version INTEGER NOT NULL CHECK (rel_version >= 1),
  subject_types TEXT NOT NULL CHECK {_json('subject_types', 'array')},
  object_types TEXT NOT NULL CHECK {_json('object_types', 'array')},
  allowed_ref_modes TEXT NOT NULL CHECK {_json('allowed_ref_modes', 'array')},
  qualifier_schema TEXT NOT NULL CHECK {_json('qualifier_schema', 'object')},
  conflict_family TEXT CHECK (conflict_family IS NULL OR conflict_family IN
    ('actual_use', 'installation_position', 'specimen_state_aspect')),
  acyclic INTEGER NOT NULL CHECK (acyclic IN (0, 1)),
  created_seq {SEQ},
  PRIMARY KEY (rel_type, rel_version)
) STRICT""",
    f"""CREATE TABLE catalog_version (
  catalog_version TEXT PRIMARY KEY CHECK {_text('catalog_version', 97)},
  catalog_canonical TEXT NOT NULL CHECK {_json('catalog_canonical', 'object', max_bytes=1048576)},
  catalog_digest TEXT NOT NULL UNIQUE CHECK {_digest('catalog_digest')},
  status TEXT NOT NULL CHECK (status IN ('active', 'superseded')),
  operation_pk TEXT NOT NULL REFERENCES operation(operation_pk),
  status_seq {SEQ},
  created_seq {SEQ},
  CHECK (json_extract(catalog_canonical, '$.version') = catalog_version)
) STRICT""",
    f"""CREATE TABLE catalog_object_type (
  catalog_version TEXT NOT NULL REFERENCES catalog_version(catalog_version),
  type_key TEXT NOT NULL,
  type_version INTEGER NOT NULL,
  created_seq {SEQ},
  PRIMARY KEY (catalog_version, type_key),
  UNIQUE (catalog_version, type_key, type_version),
  FOREIGN KEY (type_key, type_version) REFERENCES type_def(type_key, type_version)
) STRICT""",
    f"""CREATE TABLE catalog_relation_type (
  catalog_version TEXT NOT NULL REFERENCES catalog_version(catalog_version),
  rel_type TEXT NOT NULL,
  rel_version INTEGER NOT NULL,
  created_seq {SEQ},
  PRIMARY KEY (catalog_version, rel_type),
  UNIQUE (catalog_version, rel_type, rel_version),
  FOREIGN KEY (rel_type, rel_version) REFERENCES relation_type_def(rel_type, rel_version)
) STRICT""",
    # --- operations and receipts (SC §8.1; DC-04) ------------------------
    f"""CREATE TABLE operation_issuer (
  issuer TEXT PRIMARY KEY CHECK (issuer GLOB '[a-z]*' AND issuer NOT GLOB '*[^a-z0-9_]*' AND length(issuer) <= 32),
  description TEXT NOT NULL CHECK {_text('description', 200)},
  created_seq {SEQ}
) STRICT""",
    f"""CREATE TABLE operation (
  operation_pk TEXT PRIMARY KEY CHECK {_id('operation_pk')},
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id) DEFERRABLE INITIALLY DEFERRED,
  issuer TEXT REFERENCES operation_issuer(issuer),
  actor_id TEXT NOT NULL REFERENCES actor(actor_id) DEFERRABLE INITIALLY DEFERRED,
  operation_kind TEXT NOT NULL CHECK (operation_kind IN {_in(OPERATION_KINDS)}),
  operation_id TEXT NOT NULL CHECK {_opid('operation_id')},
  payload_digest TEXT NOT NULL CHECK {_digest('payload_digest')},
  operation_state TEXT NOT NULL CHECK (operation_state IN {_in(OPERATION_STATES)}),
  state_seq {SEQ},
  created_seq {SEQ},
  UNIQUE (operation_pk, domain_id),
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id)
    DEFERRABLE INITIALLY DEFERRED,
  CHECK ((operation_kind = 'capture') = (issuer IS NULL))
) STRICT""",
    f"""CREATE TABLE receipt (
  receipt_id TEXT PRIMARY KEY CHECK {_id('receipt_id')},
  operation_pk TEXT NOT NULL UNIQUE REFERENCES operation(operation_pk),
  receipt_kind TEXT NOT NULL CHECK (receipt_kind IN {_in(RECEIPT_KINDS)}),
  receipt_schema TEXT NOT NULL CHECK {_text('receipt_schema', 64)},
  receipt_canonical TEXT NOT NULL CHECK {_json('receipt_canonical', 'object', max_bytes=1048576)},
  receipt_digest TEXT NOT NULL CHECK {_digest('receipt_digest')},
  commit_seq {SEQ},
  created_seq {SEQ},
  CHECK (commit_seq = created_seq)
) STRICT""",
    f"""CREATE TABLE operation_outcome (
  operation_pk TEXT PRIMARY KEY REFERENCES operation(operation_pk),
  outcome_code TEXT NOT NULL CHECK (outcome_code GLOB '[A-Z]*_*' AND outcome_code NOT GLOB '*[^A-Z0-9_]*'),
  detail_counts TEXT NOT NULL CHECK {_json('detail_counts', 'object', max_bytes=4096)},
  created_seq {SEQ}
) STRICT""",
    # --- source capture (SC §8.2; DC-01, UI-CAP-01) ----------------------
    f"""CREATE TABLE source_capture (
  source_id TEXT NOT NULL CHECK {_id('source_id')},
  revision INTEGER NOT NULL CHECK (revision >= 1),
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  channel TEXT NOT NULL CHECK (channel IN {_in(CHANNELS)}),
  submission_mode TEXT NOT NULL CHECK (submission_mode IN {_in(SUBMISSION_MODES)}),
  original_text TEXT NOT NULL CHECK (instr(CAST(original_text AS BLOB), x'00') = 0 AND length(original_text) <= 20000),
  text_sha256 TEXT NOT NULL CHECK {_digest('text_sha256')},
  language TEXT NOT NULL CHECK {_text('language', 64)},
  encoding TEXT NOT NULL CHECK (encoding = 'UTF-8'),
  normalization TEXT NOT NULL CHECK (normalization = 'none'),
  captured_at TEXT CHECK (captured_at IS NULL OR (length(captured_at) BETWEEN 20 AND 40 AND julianday(captured_at) IS NOT NULL)),
  captured_at_us INTEGER,
  captured_literal TEXT CHECK {_text('captured_literal', 200, nullable=True)},
  clock_status TEXT NOT NULL CHECK (clock_status IN {_in(CLOCK_STATUSES)}),
  recorded_utc TEXT NOT NULL CHECK {_utc('recorded_utc')},
  recorded_seq {SEQ},
  event_time_expr TEXT CHECK {_json('event_time_expr', 'object', nullable=True, max_bytes=65536)},
  declared_context TEXT CHECK {_json('declared_context', 'object', nullable=True, max_bytes=65536)},
  actor_id TEXT REFERENCES actor(actor_id),
  actor_unknown_reason TEXT CHECK {_text('actor_unknown_reason', nullable=True)},
  base_revision INTEGER,
  correction_reason TEXT CHECK {_text('correction_reason', nullable=True)},
  operation_pk TEXT NOT NULL,
  created_seq {SEQ},
  PRIMARY KEY (source_id, revision),
  UNIQUE (domain_id, source_id, revision),
  FOREIGN KEY (domain_id, source_id, base_revision) REFERENCES source_capture(domain_id, source_id, revision),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  CHECK ((revision = 1) = (base_revision IS NULL)),
  CHECK (base_revision IS NULL OR revision = base_revision + 1),
  CHECK ((revision = 1) = (correction_reason IS NULL)),
  CHECK ((actor_id IS NULL) <> (actor_unknown_reason IS NULL)),
  CHECK ((captured_at IS NULL) = (clock_status = 'unknown_offset')),
  CHECK ((captured_at IS NULL) = (captured_at_us IS NULL)),
  CHECK (clock_status <> 'unknown_offset' OR captured_literal IS NOT NULL),
  CHECK ((channel = 'import') = (submission_mode = 'byte_import')),
  CHECK ((channel = 'manual_entry') = (submission_mode = 'manual_structured')),
  CHECK (recorded_seq = created_seq)
) STRICT""",
    # --- records (SC §5) -------------------------------------------------
    f"""CREATE TABLE record (
  record_id TEXT PRIMARY KEY CHECK {_id('record_id')},
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  kind TEXT NOT NULL CHECK (kind IN {_in(KINDS)}),
  type_key TEXT NOT NULL,
  current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
  created_seq {SEQ},
  UNIQUE (domain_id, record_id),
  FOREIGN KEY (record_id, current_revision) REFERENCES record_revision(record_id, revision)
    DEFERRABLE INITIALLY DEFERRED
) STRICT""",
    f"""CREATE TABLE record_revision (
  record_id TEXT NOT NULL,
  revision INTEGER NOT NULL CHECK (revision >= 1),
  domain_id TEXT NOT NULL,
  revision_id TEXT NOT NULL UNIQUE CHECK {_id('revision_id')},
  type_key TEXT NOT NULL,
  type_version INTEGER NOT NULL,
  validated_catalog_version TEXT NOT NULL,
  label TEXT NOT NULL CHECK {_text('label')},
  attributes TEXT NOT NULL CHECK {_json('attributes', 'object', max_bytes=65536)},
  unknowns TEXT NOT NULL CHECK {_json('unknowns', 'array', max_bytes=65536)},
  revision_kind TEXT NOT NULL CHECK (revision_kind IN ('initial', 'correction', 'status_change')),
  record_status TEXT NOT NULL CHECK (record_status IN ('admitted', 'superseded', 'withdrawn')),
  base_revision INTEGER,
  reason TEXT CHECK {_text('reason', nullable=True)},
  actor_id TEXT REFERENCES actor(actor_id),
  actor_unknown_reason TEXT CHECK {_text('actor_unknown_reason', nullable=True)},
  origin TEXT NOT NULL CHECK (origin IN ('manual', 'admission', 'import', 'migration')),
  operation_pk TEXT NOT NULL,
  recorded_utc TEXT NOT NULL CHECK {_utc('recorded_utc')},
  created_seq {SEQ},
  PRIMARY KEY (record_id, revision),
  UNIQUE (domain_id, record_id, revision),
  FOREIGN KEY (domain_id, record_id) REFERENCES record(domain_id, record_id),
  FOREIGN KEY (validated_catalog_version, type_key, type_version)
    REFERENCES catalog_object_type(catalog_version, type_key, type_version),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  CHECK ((revision = 1) = (base_revision IS NULL)),
  CHECK (base_revision IS NULL OR revision = base_revision + 1),
  CHECK ((revision_kind = 'initial') = (revision = 1)),
  CHECK (revision_kind = 'initial' OR reason IS NOT NULL),
  CHECK ((actor_id IS NULL) <> (actor_unknown_reason IS NULL))
) STRICT""",
    f"""CREATE TABLE record_alias (
  alias_id TEXT PRIMARY KEY CHECK {_id('alias_id')},
  domain_id TEXT NOT NULL,
  record_id TEXT NOT NULL,
  alias_text TEXT NOT NULL CHECK {_text('alias_text', 400)},
  alias_norm TEXT NOT NULL CHECK {_text('alias_norm', 1600)},
  alias_status TEXT NOT NULL CHECK (alias_status IN ('active', 'retired')),
  operation_pk TEXT NOT NULL,
  status_seq {SEQ},
  created_seq {SEQ},
  FOREIGN KEY (domain_id, record_id) REFERENCES record(domain_id, record_id),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id)
) STRICT""",
    f"""CREATE TABLE identifier_claim (
  claim_id TEXT PRIMARY KEY CHECK {_id('claim_id')},
  domain_id TEXT NOT NULL,
  record_id TEXT NOT NULL,
  scheme TEXT NOT NULL CHECK {_text('scheme', 64)},
  issuer_namespace TEXT NOT NULL CHECK {_text('issuer_namespace', 200, allow_empty=True)},
  scope TEXT NOT NULL CHECK {_text('scope', 200, allow_empty=True)},
  original_value TEXT NOT NULL CHECK {_text('original_value', 400)},
  normalized_value TEXT NOT NULL CHECK {_text('normalized_value', 400)},
  verification_status TEXT NOT NULL CHECK (verification_status IN ('unverified', 'verified', 'rejected')),
  claim_status TEXT NOT NULL CHECK (claim_status IN ('active', 'superseded')),
  evidence_id TEXT REFERENCES field_evidence(evidence_id),
  operation_pk TEXT NOT NULL,
  status_seq {SEQ},
  created_seq {SEQ},
  FOREIGN KEY (domain_id, record_id) REFERENCES record(domain_id, record_id),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id)
) STRICT""",
    # --- relations (SC §6.1) ---------------------------------------------
    f"""CREATE TABLE relation (
  relation_id TEXT PRIMARY KEY CHECK {_id('relation_id')},
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  rel_type TEXT NOT NULL,
  current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
  created_seq {SEQ},
  UNIQUE (domain_id, relation_id),
  FOREIGN KEY (relation_id, current_revision) REFERENCES relation_revision(relation_id, revision)
    DEFERRABLE INITIALLY DEFERRED
) STRICT""",
    f"""CREATE TABLE relation_revision (
  relation_id TEXT NOT NULL,
  revision INTEGER NOT NULL CHECK (revision >= 1),
  domain_id TEXT NOT NULL,
  rel_type TEXT NOT NULL,
  rel_version INTEGER NOT NULL,
  validated_catalog_version TEXT NOT NULL,
  subject_record_id TEXT NOT NULL,
  subject_mode TEXT NOT NULL CHECK (subject_mode IN ('pinned', 'logical')),
  subject_revision INTEGER,
  object_record_id TEXT NOT NULL,
  object_mode TEXT NOT NULL CHECK (object_mode IN ('pinned', 'logical')),
  object_revision INTEGER,
  qualifiers TEXT NOT NULL CHECK {_json('qualifiers', 'object', max_bytes=65536)},
  evidence_status TEXT NOT NULL CHECK (evidence_status IN {_in(EVIDENCE_STATUSES)}),
  intent TEXT CHECK (intent IS NULL OR intent IN ('actual', 'planned')),
  relation_status TEXT NOT NULL CHECK (relation_status IN ('admitted', 'superseded', 'withdrawn')),
  base_revision INTEGER,
  reason TEXT CHECK {_text('reason', nullable=True)},
  origin TEXT NOT NULL CHECK (origin IN ('manual', 'admission', 'import', 'migration')),
  operation_pk TEXT NOT NULL,
  recorded_utc TEXT NOT NULL CHECK {_utc('recorded_utc')},
  created_seq {SEQ},
  PRIMARY KEY (relation_id, revision),
  UNIQUE (domain_id, relation_id, revision),
  FOREIGN KEY (domain_id, relation_id) REFERENCES relation(domain_id, relation_id),
  FOREIGN KEY (domain_id, subject_record_id) REFERENCES record(domain_id, record_id),
  FOREIGN KEY (domain_id, object_record_id) REFERENCES record(domain_id, record_id),
  FOREIGN KEY (domain_id, subject_record_id, subject_revision) REFERENCES record_revision(domain_id, record_id, revision),
  FOREIGN KEY (domain_id, object_record_id, object_revision) REFERENCES record_revision(domain_id, record_id, revision),
  FOREIGN KEY (validated_catalog_version, rel_type, rel_version)
    REFERENCES catalog_relation_type(catalog_version, rel_type, rel_version),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  CHECK ((subject_mode = 'pinned') = (subject_revision IS NOT NULL)),
  CHECK ((object_mode = 'pinned') = (object_revision IS NOT NULL)),
  CHECK ((revision = 1) = (base_revision IS NULL)),
  CHECK (base_revision IS NULL OR revision = base_revision + 1),
  CHECK (revision = 1 OR reason IS NOT NULL)
) STRICT""",
    # --- evidence, anchors, actor slots (SC §6.2, §6.3) -------------------
    f"""CREATE TABLE field_evidence (
  evidence_id TEXT PRIMARY KEY CHECK {_id('evidence_id')},
  domain_id TEXT NOT NULL,
  target_kind TEXT NOT NULL CHECK (target_kind IN ('record', 'relation')),
  record_id TEXT,
  record_revision INTEGER,
  relation_id TEXT,
  relation_revision INTEGER,
  path TEXT NOT NULL CHECK (length(path) <= 200 AND (path = '$assertion' OR path GLOB 'attributes.?*'
    OR path GLOB 'qualifiers.?*' OR path GLOB 'unknowns.?*') AND instr(CAST(path AS BLOB), x'00') = 0),
  evidence_origin TEXT NOT NULL CHECK (evidence_origin IN ('proposal', 'manual_entry')),
  source_id TEXT NOT NULL,
  source_revision INTEGER NOT NULL,
  basis TEXT CHECK (basis IS NULL OR basis IN {_in(EVIDENCE_BASES)}),
  anchor_start INTEGER,
  anchor_end INTEGER,
  anchor_quote TEXT CHECK {_text('anchor_quote', 20000, nullable=True)},
  anchor_digest TEXT CHECK {_digest('anchor_digest', nullable=True)},
  context_ref TEXT CHECK {_text('context_ref', 200, nullable=True)},
  context_value TEXT CHECK {_json('context_value', nullable=True, max_bytes=16384)},
  derivation TEXT CHECK {_text('derivation', nullable=True)},
  reason TEXT CHECK {_text('reason', nullable=True)},
  certainty TEXT NOT NULL CHECK (certainty IN {_in(CERTAINTIES)}),
  epistemic_status TEXT NOT NULL CHECK (epistemic_status IN {_in(EPISTEMIC_STATUSES)}),
  operation_pk TEXT NOT NULL,
  created_seq {SEQ},
  FOREIGN KEY (domain_id, record_id, record_revision) REFERENCES record_revision(domain_id, record_id, revision),
  FOREIGN KEY (domain_id, relation_id, relation_revision)
    REFERENCES relation_revision(domain_id, relation_id, revision),
  FOREIGN KEY (domain_id, source_id, source_revision) REFERENCES source_capture(domain_id, source_id, revision),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  CHECK ((target_kind = 'record') = (record_id IS NOT NULL AND record_revision IS NOT NULL
                                     AND relation_id IS NULL AND relation_revision IS NULL)),
  CHECK ((target_kind = 'relation') = (relation_id IS NOT NULL AND relation_revision IS NOT NULL
                                       AND record_id IS NULL AND record_revision IS NULL)),
  CHECK ((anchor_start IS NULL) = (anchor_end IS NULL) AND (anchor_start IS NULL) = (anchor_quote IS NULL)
         AND (anchor_start IS NULL) = (anchor_digest IS NULL)),
  CHECK (anchor_start IS NULL OR (anchor_start >= 0 AND anchor_end > anchor_start
                                  AND length(anchor_quote) = anchor_end - anchor_start)),
  CHECK (basis IS NOT 'source_anchor' OR anchor_start IS NOT NULL),
  CHECK (basis IS NOT 'trusted_context' OR context_ref IS NOT NULL),
  CHECK (basis IS NOT 'derived' OR derivation IS NOT NULL),
  CHECK (basis IS NOT 'unknown' OR reason IS NOT NULL),
  CHECK ((context_ref IS NULL) = (context_value IS NULL)),
  CHECK (evidence_origin <> 'proposal' OR basis IS NOT NULL),
  CHECK (evidence_origin <> 'manual_entry' OR (basis IS NULL AND anchor_start IS NULL AND context_ref IS NULL)),
  CHECK (certainty <> 'inferred_interpretation' OR derivation IS NOT NULL)
) STRICT""",
    f"""CREATE TABLE operation_anchor (
  anchor_row_id TEXT PRIMARY KEY CHECK {_id('anchor_row_id')},
  domain_id TEXT NOT NULL,
  target_kind TEXT NOT NULL CHECK (target_kind IN ('record', 'relation')),
  record_id TEXT,
  record_revision INTEGER,
  relation_id TEXT,
  relation_revision INTEGER,
  source_id TEXT NOT NULL,
  source_revision INTEGER NOT NULL,
  anchor_start INTEGER NOT NULL CHECK (anchor_start >= 0),
  anchor_end INTEGER NOT NULL,
  anchor_quote TEXT NOT NULL CHECK {_text('anchor_quote', 20000)},
  anchor_digest TEXT NOT NULL CHECK {_digest('anchor_digest')},
  operation_pk TEXT NOT NULL,
  created_seq {SEQ},
  FOREIGN KEY (domain_id, record_id, record_revision) REFERENCES record_revision(domain_id, record_id, revision),
  FOREIGN KEY (domain_id, relation_id, relation_revision)
    REFERENCES relation_revision(domain_id, relation_id, revision),
  FOREIGN KEY (domain_id, source_id, source_revision) REFERENCES source_capture(domain_id, source_id, revision),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  CHECK ((target_kind = 'record') = (record_id IS NOT NULL AND record_revision IS NOT NULL
                                     AND relation_id IS NULL AND relation_revision IS NULL)),
  CHECK ((target_kind = 'relation') = (relation_id IS NOT NULL AND relation_revision IS NOT NULL
                                       AND record_id IS NULL AND record_revision IS NULL)),
  CHECK (anchor_end > anchor_start AND length(anchor_quote) = anchor_end - anchor_start)
) STRICT""",
    f"""CREATE TABLE actor_slot (
  record_id TEXT NOT NULL,
  record_revision INTEGER NOT NULL,
  path TEXT NOT NULL CHECK (path GLOB 'attributes.?*' AND length(path) <= 200
    AND instr(CAST(path AS BLOB), x'00') = 0),
  domain_id TEXT NOT NULL,
  actor_id TEXT REFERENCES actor(actor_id),
  unknown_reason TEXT CHECK {_text('unknown_reason', nullable=True)},
  evidence_id TEXT REFERENCES field_evidence(evidence_id),
  operation_pk TEXT NOT NULL,
  created_seq {SEQ},
  PRIMARY KEY (record_id, record_revision, path),
  FOREIGN KEY (domain_id, record_id, record_revision) REFERENCES record_revision(domain_id, record_id, revision),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  CHECK ((actor_id IS NULL) <> (unknown_reason IS NULL))
) STRICT""",
    # --- AI request path (SC §8.3; procedures are WP02) -------------------
    f"""CREATE TABLE proposal_request (
  request_id TEXT PRIMARY KEY CHECK {_id('request_id')},
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  source_id TEXT NOT NULL,
  source_revision INTEGER NOT NULL,
  route_id TEXT NOT NULL,
  route_revision INTEGER NOT NULL,
  catalog_version TEXT NOT NULL REFERENCES catalog_version(catalog_version),
  requested_by TEXT NOT NULL REFERENCES actor(actor_id),
  text_sha256 TEXT NOT NULL CHECK {_digest('text_sha256')},
  catalog_digest TEXT NOT NULL CHECK {_digest('catalog_digest')},
  context_digest TEXT NOT NULL CHECK {_digest('context_digest')},
  authority_binding_digest TEXT NOT NULL CHECK {_digest('authority_binding_digest')},
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  recipient TEXT CHECK {_text('recipient', 400, nullable=True)},
  policy_revision TEXT NOT NULL CHECK {_text('policy_revision', 200)},
  prompt_template_version TEXT NOT NULL CHECK {_text('prompt_template_version', 200)},
  disclosure_scope TEXT NOT NULL CHECK {_json('disclosure_scope', 'array')},
  created_seq {SEQ},
  UNIQUE (domain_id, request_id),
  FOREIGN KEY (domain_id, source_id, source_revision) REFERENCES source_capture(domain_id, source_id, revision),
  FOREIGN KEY (route_id, route_revision) REFERENCES route(route_id, route_revision),
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id)
) STRICT""",
    f"""CREATE TABLE request_candidate (
  request_id TEXT NOT NULL,
  object_id TEXT NOT NULL,
  object_revision INTEGER NOT NULL,
  domain_id TEXT NOT NULL,
  match_class TEXT NOT NULL CHECK (match_class IN {_in(MATCH_CLASSES)}),
  created_seq {SEQ},
  PRIMARY KEY (request_id, object_id, object_revision),
  FOREIGN KEY (domain_id, request_id) REFERENCES proposal_request(domain_id, request_id),
  FOREIGN KEY (domain_id, object_id, object_revision) REFERENCES record_revision(domain_id, record_id, revision)
) STRICT""",
    f"""CREATE TABLE request_context (
  request_id TEXT PRIMARY KEY REFERENCES proposal_request(request_id),
  context_canonical TEXT NOT NULL CHECK {_json('context_canonical', 'object', max_bytes=1048576)},
  context_digest TEXT NOT NULL CHECK {_digest('context_digest')},
  created_seq {SEQ}
) STRICT""",
    f"""CREATE TABLE request_attempt (
  attempt_id TEXT PRIMARY KEY CHECK {_id('attempt_id')},
  request_id TEXT NOT NULL UNIQUE REFERENCES proposal_request(request_id),
  attempt_state TEXT NOT NULL CHECK (attempt_state IN {_in(ATTEMPT_STATES)}),
  deadline_utc TEXT CHECK {_utc('deadline_utc', nullable=True)},
  dispatch_authority_digest TEXT CHECK {_digest('dispatch_authority_digest', nullable=True)},
  raw_sha256 TEXT CHECK {_digest('raw_sha256', nullable=True)},
  raw_bytes BLOB CHECK (raw_bytes IS NULL OR length(raw_bytes) <= 1048576),
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  state_seq {SEQ},
  created_seq {SEQ},
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id),
  CHECK ((raw_bytes IS NULL) = (raw_sha256 IS NULL))
) STRICT""",
    f"""CREATE TABLE request_outcome (
  request_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN {_in(REQUEST_OUTCOMES)}),
  error_code TEXT CHECK (error_code IS NULL OR error_code IN {_in(REQUEST_OUTCOME_CODES)}),
  held_id TEXT REFERENCES held_response(held_id),
  created_seq {SEQ},
  PRIMARY KEY (request_id, attempt_id),
  UNIQUE (held_id),
  FOREIGN KEY (domain_id, request_id) REFERENCES proposal_request(domain_id, request_id),
  FOREIGN KEY (attempt_id) REFERENCES request_attempt(attempt_id),
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id),
  CHECK (
    (outcome = 'not_sent' AND error_code IS NOT NULL
     AND error_code IN {_in(("REQ_CONTEXT_STALE", "REQ_BINDING", "REQ_SOURCE"))}
     AND held_id IS NULL)
    OR (outcome = 'rejected' AND error_code IS NOT NULL AND error_code IN
        {_in(("RESP_STRUCTURE", "RESP_SCHEMA", "RESP_SOURCE_INTEGRITY", "RESP_DOMAIN"))}
        AND held_id IS NULL)
    OR (outcome = 'held' AND error_code IS NOT NULL
        AND error_code IN {_in(("REQ_CONTEXT_STALE", "REQ_BINDING", "REQ_SOURCE", "NO_REVIEWABLE_GROUP"))}
        AND held_id IS NOT NULL)
    OR (outcome = 'committed' AND error_code IS NULL AND held_id IS NULL)
  )
) STRICT""",
    f"""CREATE TABLE held_response (
  held_id TEXT PRIMARY KEY CHECK {_id('held_id')},
  claimed_request_id TEXT,
  reason_code TEXT NOT NULL CHECK (reason_code GLOB '[A-Z]*_*' AND reason_code NOT GLOB '*[^A-Z0-9_]*'),
  requested_instance TEXT,
  current_instance TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL CHECK {_digest('raw_sha256')},
  raw_bytes BLOB NOT NULL CHECK (length(raw_bytes) <= 1048576),
  created_seq {SEQ}
) STRICT""",
    # --- proposal, group, approval, admission (SC §9; DC-02) --------------
    f"""CREATE TABLE proposal (
  proposal_id TEXT PRIMARY KEY CHECK {_id('proposal_id')},
  domain_id TEXT NOT NULL,
  request_id TEXT NOT NULL UNIQUE,
  current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
  created_seq {SEQ},
  UNIQUE (domain_id, proposal_id),
  UNIQUE (proposal_id, domain_id, request_id),
  FOREIGN KEY (domain_id, request_id) REFERENCES proposal_request(domain_id, request_id),
  FOREIGN KEY (proposal_id, current_revision) REFERENCES proposal_revision(proposal_id, revision)
    DEFERRABLE INITIALLY DEFERRED
) STRICT""",
    f"""CREATE TABLE proposal_revision (
  proposal_id TEXT NOT NULL REFERENCES proposal(proposal_id),
  revision INTEGER NOT NULL CHECK (revision >= 1),
  payload_canonical TEXT NOT NULL CHECK {_json('payload_canonical', 'object', max_bytes=65536)},
  payload_digest TEXT NOT NULL CHECK {_digest('payload_digest')},
  origin TEXT NOT NULL CHECK (origin IN ('model_response', 'review_edit')),
  actor_id TEXT REFERENCES actor(actor_id),
  base_revision INTEGER,
  operation_pk TEXT REFERENCES operation(operation_pk),
  created_seq {SEQ},
  PRIMARY KEY (proposal_id, revision),
  CHECK ((revision = 1) = (base_revision IS NULL)),
  CHECK (base_revision IS NULL OR revision = base_revision + 1),
  CHECK ((revision = 1) = (origin = 'model_response')),
  CHECK ((origin = 'review_edit') = (actor_id IS NOT NULL AND operation_pk IS NOT NULL))
) STRICT""",
    f"""CREATE TABLE proposal_group (
  group_id TEXT PRIMARY KEY CHECK {_id('group_id')},
  domain_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  request_id TEXT NOT NULL,
  group_key TEXT NOT NULL CHECK (group_key GLOB '[a-z]*' AND group_key NOT GLOB '*[^a-z0-9_]*' AND length(group_key) <= 64),
  created_seq {SEQ},
  UNIQUE (domain_id, group_id),
  UNIQUE (proposal_id, group_key),
  UNIQUE (group_id, proposal_id, request_id),
  FOREIGN KEY (proposal_id, domain_id, request_id) REFERENCES proposal(proposal_id, domain_id, request_id)
) STRICT""",
    f"""CREATE TABLE group_state (
  group_id TEXT NOT NULL,
  proposal_revision INTEGER NOT NULL,
  proposal_id TEXT NOT NULL,
  request_id TEXT NOT NULL,
  group_digest TEXT NOT NULL CHECK {_digest('group_digest')},
  base_canonical TEXT NOT NULL CHECK {_json('base_canonical', 'object', max_bytes=65536)},
  validation_status TEXT NOT NULL CHECK (validation_status IN ('valid', 'blocked')),
  codes TEXT NOT NULL CHECK {_json('codes', 'array', max_bytes=65536)},
  created_seq {SEQ},
  PRIMARY KEY (group_id, proposal_revision),
  UNIQUE (group_id, proposal_revision, request_id),
  FOREIGN KEY (group_id, proposal_id, request_id) REFERENCES proposal_group(group_id, proposal_id, request_id),
  FOREIGN KEY (proposal_id, proposal_revision) REFERENCES proposal_revision(proposal_id, revision)
) STRICT""",
    f"""CREATE TABLE group_pin (
  group_id TEXT NOT NULL,
  proposal_revision INTEGER NOT NULL,
  object_id TEXT NOT NULL,
  object_revision INTEGER NOT NULL,
  request_id TEXT NOT NULL,
  created_seq {SEQ},
  PRIMARY KEY (group_id, proposal_revision, object_id, object_revision),
  FOREIGN KEY (group_id, proposal_revision, request_id) REFERENCES group_state(group_id, proposal_revision, request_id)
    DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY (request_id, object_id, object_revision) REFERENCES request_candidate(request_id, object_id, object_revision)
) STRICT""",
    f"""CREATE TABLE review_generation (
  group_id TEXT NOT NULL REFERENCES proposal_group(group_id),
  generation INTEGER NOT NULL CHECK (generation >= 1),
  cause TEXT NOT NULL CHECK (cause IN ('initial', 'reopen')),
  operation_pk TEXT REFERENCES operation(operation_pk),
  created_seq {SEQ},
  PRIMARY KEY (group_id, generation),
  CHECK ((generation = 1) = (cause = 'initial')),
  CHECK ((cause = 'reopen') = (operation_pk IS NOT NULL))
) STRICT""",
    f"""CREATE TABLE group_decision (
  decision_id TEXT PRIMARY KEY CHECK {_id('decision_id')},
  group_id TEXT NOT NULL,
  generation INTEGER NOT NULL,
  decision TEXT NOT NULL CHECK (decision IN ('rejected', 'deferred')),
  reason TEXT NOT NULL CHECK {_text('reason')},
  actor_id TEXT NOT NULL REFERENCES actor(actor_id),
  operation_pk TEXT NOT NULL REFERENCES operation(operation_pk),
  created_seq {SEQ},
  FOREIGN KEY (group_id, generation) REFERENCES review_generation(group_id, generation)
) STRICT""",
    f"""CREATE TABLE approval (
  approval_id TEXT PRIMARY KEY CHECK {_id('approval_id')},
  domain_id TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  proposal_revision INTEGER NOT NULL,
  review_generation INTEGER NOT NULL,
  group_id TEXT NOT NULL,
  group_key TEXT NOT NULL,
  request_id TEXT NOT NULL,
  group_digest TEXT NOT NULL CHECK {_digest('group_digest')},
  context_digest TEXT NOT NULL CHECK {_digest('context_digest')},
  authority_binding_digest TEXT NOT NULL CHECK {_digest('authority_binding_digest')},
  source_id TEXT NOT NULL,
  source_revision INTEGER NOT NULL,
  text_sha256 TEXT NOT NULL CHECK {_digest('text_sha256')},
  catalog_version TEXT NOT NULL REFERENCES catalog_version(catalog_version),
  catalog_digest TEXT NOT NULL CHECK {_digest('catalog_digest')},
  base_canonical TEXT NOT NULL CHECK {_json('base_canonical', 'object', max_bytes=65536)},
  approved_by TEXT NOT NULL REFERENCES actor(actor_id),
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  digest_profile TEXT NOT NULL CHECK (digest_profile = 'prims.canonical/python-sorted-json/1'),
  approval_digest TEXT NOT NULL CHECK {_digest('approval_digest')},
  ack_set_digest TEXT NOT NULL CHECK {_digest('ack_set_digest')},
  approved_utc TEXT NOT NULL CHECK {_utc('approved_utc')},
  approval_status TEXT NOT NULL CHECK (approval_status IN {_in(APPROVAL_STATUSES)}),
  consumed_by_operation_pk TEXT REFERENCES operation(operation_pk),
  operation_pk TEXT NOT NULL REFERENCES operation(operation_pk),
  status_seq {SEQ},
  created_seq {SEQ},
  UNIQUE (domain_id, approval_id),
  UNIQUE (approval_id, group_id, proposal_revision),
  UNIQUE (approval_id, consumed_by_operation_pk),
  FOREIGN KEY (domain_id, group_id) REFERENCES proposal_group(domain_id, group_id),
  FOREIGN KEY (group_id, review_generation) REFERENCES review_generation(group_id, generation),
  FOREIGN KEY (group_id, proposal_revision, request_id) REFERENCES group_state(group_id, proposal_revision, request_id),
  FOREIGN KEY (proposal_id, domain_id, request_id) REFERENCES proposal(proposal_id, domain_id, request_id),
  FOREIGN KEY (domain_id, source_id, source_revision) REFERENCES source_capture(domain_id, source_id, revision),
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id),
  CHECK ((approval_status = 'consumed') = (consumed_by_operation_pk IS NOT NULL))
) STRICT""",
    f"""CREATE TABLE approval_pin (
  approval_id TEXT NOT NULL,
  object_id TEXT NOT NULL,
  object_revision INTEGER NOT NULL,
  domain_id TEXT NOT NULL,
  group_id TEXT NOT NULL,
  proposal_revision INTEGER NOT NULL,
  created_seq {SEQ},
  PRIMARY KEY (approval_id, object_id, object_revision),
  FOREIGN KEY (approval_id, group_id, proposal_revision) REFERENCES approval(approval_id, group_id, proposal_revision)
    DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY (domain_id, approval_id) REFERENCES approval(domain_id, approval_id) DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY (group_id, proposal_revision, object_id, object_revision)
    REFERENCES group_pin(group_id, proposal_revision, object_id, object_revision)
) STRICT""",
    f"""CREATE TABLE approval_ack (
  approval_id TEXT NOT NULL,
  code TEXT NOT NULL CHECK (code GLOB 'GROUP_*' AND code NOT GLOB '*[^A-Z0-9_]*'),
  path TEXT NOT NULL CHECK {_text('path', 200, allow_empty=True)},
  domain_id TEXT NOT NULL,
  note TEXT NOT NULL CHECK {_text('note')},
  created_seq {SEQ},
  PRIMARY KEY (approval_id, code, path),
  FOREIGN KEY (domain_id, approval_id) REFERENCES approval(domain_id, approval_id) DEFERRABLE INITIALLY DEFERRED
) STRICT""",
    f"""CREATE TABLE group_admission (
  group_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL,
  approval_id TEXT NOT NULL UNIQUE,
  operation_pk TEXT NOT NULL UNIQUE,
  proposal_revision INTEGER NOT NULL,
  review_generation INTEGER NOT NULL,
  approved_by TEXT NOT NULL REFERENCES actor(actor_id),
  commit_seq {SEQ},
  created_seq {SEQ},
  FOREIGN KEY (domain_id, group_id) REFERENCES proposal_group(domain_id, group_id),
  FOREIGN KEY (domain_id, approval_id) REFERENCES approval(domain_id, approval_id),
  FOREIGN KEY (operation_pk, domain_id) REFERENCES operation(operation_pk, domain_id),
  FOREIGN KEY (approval_id, operation_pk) REFERENCES approval(approval_id, consumed_by_operation_pk)
    DEFERRABLE INITIALLY DEFERRED,
  CHECK (commit_seq = created_seq)
) STRICT""",
    # --- integrity and projection (SC §11, §12) ---------------------------
    f"""CREATE TABLE integrity_incident (
  incident_id TEXT PRIMARY KEY CHECK {_id('incident_id')},
  incident_kind TEXT NOT NULL CHECK (incident_kind IN {_in(INCIDENT_KINDS)}),
  domain_id TEXT REFERENCES domain(domain_id),
  scope_ref TEXT CHECK {_text('scope_ref', 200, nullable=True)},
  detected_seq {SEQ},
  incident_status TEXT NOT NULL CHECK (incident_status IN ('open', 'held', 'resolved')),
  resolution_ref TEXT CHECK {_text('resolution_ref', 200, nullable=True)},
  status_seq {SEQ},
  created_seq {SEQ},
  CHECK ((incident_status = 'resolved') = (resolution_ref IS NOT NULL))
) STRICT""",
    f"""CREATE TABLE projection_marker (
  marker_seq INTEGER PRIMARY KEY AUTOINCREMENT,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  target_kind TEXT NOT NULL CHECK (target_kind IN ('source', 'record')),
  target_id TEXT NOT NULL,
  target_revision INTEGER NOT NULL CHECK (target_revision >= 1),
  created_seq {SEQ}
) STRICT""",
    """CREATE TABLE projection_state (
  domain_id TEXT PRIMARY KEY REFERENCES domain(domain_id),
  projected_through INTEGER NOT NULL CHECK (projected_through >= 0),
  updated_utc TEXT NOT NULL
) STRICT""",
]

INDEXES: list[str] = [
    "CREATE UNIQUE INDEX grant_one_active ON grant_(domain_id, grantee_actor_id, capability, ifnull(route_id, '')) "
    "WHERE grant_status = 'active'",
    "CREATE INDEX grant_lookup ON grant_(grantee_actor_id, domain_id, capability, grant_status)",
    "CREATE UNIQUE INDEX operation_capture_scope ON operation(store_instance_id, lineage_id, domain_id, actor_id, "
    "operation_kind, operation_id) WHERE operation_kind = 'capture'",
    "CREATE UNIQUE INDEX operation_issuer_scope ON operation(store_instance_id, lineage_id, domain_id, issuer, "
    "actor_id, operation_kind, operation_id) WHERE operation_kind <> 'capture'",
    "CREATE INDEX operation_open ON operation(operation_state) WHERE operation_state IN ('started', 'effect_pending')",
    "CREATE INDEX source_capture_order ON source_capture(domain_id, recorded_seq)",
    "CREATE INDEX source_capture_clock ON source_capture(domain_id, captured_at_us) WHERE clock_status = 'device_clock'",
    "CREATE INDEX record_type ON record(domain_id, type_key, record_id)",
    "CREATE INDEX record_revision_op ON record_revision(operation_pk)",
    "CREATE INDEX record_alias_exact ON record_alias(domain_id, alias_text, record_id) WHERE alias_status = 'active'",
    "CREATE INDEX record_alias_norm ON record_alias(domain_id, alias_norm, record_id) WHERE alias_status = 'active'",
    "CREATE INDEX identifier_claim_value ON identifier_claim(domain_id, scheme, normalized_value, record_id) "
    "WHERE claim_status = 'active'",
    "CREATE UNIQUE INDEX identifier_claim_verified ON identifier_claim(scheme, issuer_namespace, scope, "
    "normalized_value) WHERE verification_status = 'verified' AND claim_status = 'active'",
    "CREATE INDEX relation_subject ON relation_revision(domain_id, subject_record_id)",
    "CREATE INDEX relation_object ON relation_revision(domain_id, object_record_id)",
    "CREATE UNIQUE INDEX field_evidence_record_path ON field_evidence(record_id, record_revision, path) "
    "WHERE target_kind = 'record'",
    "CREATE UNIQUE INDEX field_evidence_relation_path ON field_evidence(relation_id, relation_revision, path) "
    "WHERE target_kind = 'relation'",
    "CREATE INDEX field_evidence_source ON field_evidence(domain_id, source_id, source_revision)",
    "CREATE INDEX operation_anchor_source ON operation_anchor(domain_id, source_id, source_revision)",
    "CREATE UNIQUE INDEX operation_anchor_target ON operation_anchor(ifnull(record_id, relation_id), "
    "ifnull(record_revision, relation_revision), target_kind)",
    "CREATE INDEX held_response_claimed_request ON held_response(claimed_request_id)",
    "CREATE INDEX held_response_created_seq ON held_response(created_seq)",
    "CREATE UNIQUE INDEX approval_one_active ON approval(group_id) WHERE approval_status = 'active'",
    "CREATE UNIQUE INDEX group_decision_rejected ON group_decision(group_id, generation) WHERE decision = 'rejected'",
    "CREATE INDEX integrity_incident_open ON integrity_incident(domain_id, incident_status) "
    "WHERE incident_status <> 'resolved'",
    "CREATE INDEX projection_marker_domain ON projection_marker(domain_id, marker_seq)",
    # Scale (M-01): per-record reads, exact-label candidates and per-target projection must not scan.
    # Equality candidate indexes end in record_id: a page is read in id order with LIMIT n+1 (RP01 F-01).
    "CREATE INDEX record_alias_record ON record_alias(record_id, alias_status)",
    "CREATE INDEX identifier_claim_record ON identifier_claim(record_id, claim_status)",
    "CREATE INDEX record_revision_label ON record_revision(domain_id, label, record_id)",
    "CREATE INDEX projection_marker_target ON projection_marker(domain_id, target_kind, target_id, marker_seq)",
    # The commit seal keeps a deferred FK outstanding during every operation, so inserting an
    # operation row makes SQLite search the children of each deferred FK that references it.
    "CREATE INDEX commit_log_operation ON commit_log(operation_pk)",
    "CREATE INDEX grant_operation ON grant_(operation_pk)",
]

# ---------------------------------------------------------------------------
# Mutability classes

#: Lifecycle-mutable tables -> columns that may change (each also has a
#: dedicated transition trigger below). Every other column is immutable.
LIFECYCLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "store_meta": ("store_role", "store_instance_id", "current_lineage_id", "schema_version"),
    "writer_designation": ("designation_state", "state_seq"),
    "lineage_retirement": ("successor_lineage_id",),
    "domain": ("domain_status", "current_policy_revision", "status_seq"),
    "grant_": ("grant_status", "status_seq"),
    "route_status": ("status", "approved_by", "status_seq"),
    "catalog_version": ("status", "status_seq"),
    "record": ("current_revision",),
    "relation": ("current_revision",),
    "proposal": ("current_revision",),
    "record_alias": ("alias_status", "status_seq"),
    "identifier_claim": ("verification_status", "claim_status", "status_seq"),
    "operation": ("operation_state", "state_seq"),
    "request_attempt": ("attempt_state", "dispatch_authority_digest", "raw_sha256", "raw_bytes", "state_seq"),
    "approval": ("approval_status", "consumed_by_operation_pk", "status_seq"),
    "integrity_incident": ("incident_status", "resolution_ref", "status_seq"),
}
#: Derived tables: rebuildable, freely updatable by the projection worker.
DERIVED_TABLES = ("projection_state",)

#: Columns that must equal the newest commit_log seq when they change.
SEQ_COLUMNS = {"status_seq", "state_seq"}


def _table_names() -> list[str]:
    names = []
    for ddl in TABLES:
        names.append(ddl.split("(", 1)[0].split()[2])
    return names


TABLE_NAMES = tuple(_table_names())


def _abort(rule: str) -> str:
    return f"SELECT RAISE(ABORT, 'PRIMS:{rule}')"


#: The newest commit row of the store (the current transaction's row while one is open).
_CUR_SEQ = "(SELECT max(seq) FROM commit_log)"
_CUR_KIND = f"(SELECT txn_kind FROM commit_log WHERE seq = {_CUR_SEQ})"
#: True while the newest commit row is not sealed: a transaction that wrote its commit row is open.
_CUR_OPEN = f"NOT EXISTS (SELECT 1 FROM commit_seal WHERE seq = {_CUR_SEQ})"
#: Transaction kinds that may change store metadata (retirement, migration and the recovery paths).
STORE_META_TXN_KINDS = ("retire",) + RECOVERY_TXN_KINDS
#: Transaction kinds that may register an operation issuer (DC-04): genesis or a reviewed migration.
ISSUER_TXN_KINDS = ("genesis", "migrate")


# ---------------------------------------------------------------------------
# Hand-written rule triggers

RULE_TRIGGERS: list[str] = [
    # ---- commit log: writer admission at the row level (SC §3.1, T-02) ----
    f"""CREATE TRIGGER commit_log_genesis BEFORE INSERT ON commit_log
WHEN NOT EXISTS (SELECT 1 FROM store_meta)
BEGIN
  {_abort('GENESIS_ONLY')} WHERE NEW.txn_kind <> 'genesis' OR EXISTS (SELECT 1 FROM commit_log);
END""",
    f"""CREATE TRIGGER commit_log_writer BEFORE INSERT ON commit_log
WHEN EXISTS (SELECT 1 FROM store_meta)
BEGIN
  {_abort('COMMIT_PREVIOUS_UNSEALED')} WHERE NOT EXISTS (SELECT 1 FROM commit_seal
    WHERE seq = (SELECT max(seq) FROM commit_log));
  {_abort('OPERATION_TXN_KIND')} WHERE NEW.operation_pk IS NOT NULL AND EXISTS (SELECT 1 FROM operation
    WHERE operation_pk = NEW.operation_pk AND operation_kind IS NOT NEW.txn_kind);
  {_abort('COMMIT_LINEAGE')} WHERE NEW.lineage_id IS NOT (SELECT current_lineage_id FROM store_meta);
  {_abort('COMMIT_DESIGNATION')} WHERE NOT (
    ((SELECT designation_state FROM writer_designation WHERE lineage_id = NEW.lineage_id) = 'active'
      AND (SELECT store_role FROM store_meta) = 'primary'
      AND NEW.txn_kind IN {_in(ORDINARY_TXN_KINDS + NON_OPERATION_TXN_KINDS + ('retire',))})
    OR ((SELECT designation_state FROM writer_designation WHERE lineage_id = NEW.lineage_id) = 'quiescing'
      AND NEW.txn_kind IN {_in(QUIESCING_TXN_KINDS)})
    OR ((SELECT designation_state FROM writer_designation WHERE lineage_id = NEW.lineage_id)
      IN ('staging', 'recovery_isolated') AND NEW.txn_kind IN {_in(RECOVERY_TXN_KINDS)}));
END""",
    # ---- store_meta: identity immutable; LN-T structural (SC §3) ----------
    # RP01 F-04: any lifecycle change also needs an open (unsealed) transaction of a lifecycle kind; a
    # retirement needs its recorded lineage_retirement row, a schema advance its applied migration row.
    f"""CREATE TRIGGER store_meta_update BEFORE UPDATE ON store_meta
BEGIN
  {_abort('STORE_META_SCHEMA')} WHERE NEW.schema_version < OLD.schema_version;
  {_abort('STORE_META_REIDENTIFY_KIND')} WHERE (NEW.store_instance_id IS NOT OLD.store_instance_id
    OR NEW.current_lineage_id IS NOT OLD.current_lineage_id)
    AND (SELECT txn_kind FROM commit_log WHERE seq = (SELECT max(seq) FROM commit_log)) NOT IN {_in(RECOVERY_TXN_KINDS)};
  {_abort('STORE_META_LINEAGE_IN_PLACE')} WHERE NEW.current_lineage_id IS NOT OLD.current_lineage_id
    AND NEW.store_instance_id IS OLD.store_instance_id;
  {_abort('STORE_META_INSTANCE_REUSE')} WHERE NEW.store_instance_id IS NOT OLD.store_instance_id
    AND (NEW.current_lineage_id IS OLD.current_lineage_id
         OR EXISTS (SELECT 1 FROM lineage WHERE store_instance_id = NEW.store_instance_id
                    AND lineage_id <> NEW.current_lineage_id));
  {_abort('STORE_META_LINEAGE_NOT_NEW')} WHERE NEW.current_lineage_id IS NOT OLD.current_lineage_id
    AND (SELECT created_seq FROM lineage WHERE lineage_id = NEW.current_lineage_id) IS NOT
        (SELECT max(seq) FROM commit_log);
  {_abort('STORE_META_TERMINAL_ROLE')} WHERE NEW.store_instance_id IS OLD.store_instance_id
    AND NEW.store_role IS NOT OLD.store_role
    AND NOT (OLD.store_role IN ('primary', 'recovery_candidate') AND NEW.store_role IN ('retired', 'recovery_isolated'));
  {_abort('STORE_META_TXN')} WHERE (NEW.store_role IS NOT OLD.store_role OR NEW.schema_version IS NOT OLD.schema_version
    OR NEW.store_instance_id IS NOT OLD.store_instance_id OR NEW.current_lineage_id IS NOT OLD.current_lineage_id)
    AND (NOT ({_CUR_OPEN}) OR ifnull({_CUR_KIND}, '') NOT IN {_in(STORE_META_TXN_KINDS)});
  {_abort('STORE_META_RETIREMENT_UNRECORDED')} WHERE NEW.store_role = 'retired' AND OLD.store_role IS NOT 'retired'
    AND (OLD.store_role = 'primary' AND {_CUR_KIND} IS NOT 'retire'
         OR NOT EXISTS (SELECT 1 FROM lineage_retirement WHERE lineage_id = OLD.current_lineage_id
                        AND created_seq = {_CUR_SEQ}));
  {_abort('STORE_META_SCHEMA_UNRECORDED')} WHERE NEW.schema_version IS NOT OLD.schema_version
    AND ({_CUR_KIND} IS NOT 'migrate' OR NOT EXISTS (SELECT 1 FROM schema_migration WHERE to_version = NEW.schema_version
         AND from_version = OLD.schema_version AND outcome = 'applied' AND applied_seq = {_CUR_SEQ}));
END""",
    f"""CREATE TRIGGER store_meta_single BEFORE INSERT ON store_meta
BEGIN
  {_abort('STORE_META_SINGLE')} WHERE EXISTS (SELECT 1 FROM store_meta);
END""",
    # ---- lineage --------------------------------------------------------
    f"""CREATE TRIGGER lineage_insert BEFORE INSERT ON lineage
BEGIN
  {_abort('LINEAGE_STORE')} WHERE EXISTS (SELECT 1 FROM store_meta) AND NEW.store_id IS NOT (SELECT store_id FROM store_meta);
  {_abort('LINEAGE_GENESIS_UNIQUE')} WHERE NEW.origin_kind = 'genesis' AND EXISTS (SELECT 1 FROM lineage);
END""",
    # ---- writer designation (SC §3; WD-1; G-06) ---------------------------
    f"""CREATE TRIGGER writer_designation_insert BEFORE INSERT ON writer_designation
BEGIN
  {_abort('DESIGNATION_INITIAL')} WHERE NEW.designation_state IS NOT (
    SELECT CASE origin_kind WHEN 'recovery_candidate' THEN 'staging' WHEN 'restore_inspection' THEN 'recovery_isolated'
                ELSE 'active' END FROM lineage WHERE lineage_id = NEW.lineage_id);
  {_abort('SEQ_CURRENT')} WHERE NEW.state_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER writer_designation_transition BEFORE UPDATE OF designation_state ON writer_designation
WHEN NEW.designation_state IS NOT OLD.designation_state
BEGIN
  {_abort('DESIGNATION_TERMINAL')} WHERE OLD.designation_state IN ('retired', 'recovery_isolated');
  {_abort('DESIGNATION_TRANSITION')} WHERE NOT (
       (OLD.designation_state = 'staging' AND NEW.designation_state = 'ready')
    OR (OLD.designation_state = 'ready' AND NEW.designation_state = 'active')
    OR (OLD.designation_state = 'active' AND NEW.designation_state = 'quiescing')
    OR (OLD.designation_state = 'quiescing' AND NEW.designation_state = 'retired')
    OR (OLD.designation_state IN ('staging', 'ready', 'active', 'quiescing')
        AND NEW.designation_state IN ('recovery_isolated', 'blocked'))
    OR (OLD.designation_state = 'blocked' AND NEW.designation_state = 'ready'));
  {_abort('DESIGNATION_RETIREMENT_ROW')} WHERE NEW.designation_state = 'retired'
    AND NOT EXISTS (SELECT 1 FROM lineage_retirement WHERE lineage_id = NEW.lineage_id);
  {_abort('DESIGNATION_TXN')} WHERE NOT ({_CUR_OPEN}) OR NOT (
       (NEW.designation_state IN ('quiescing', 'retired') AND {_CUR_KIND} IS 'retire')
    OR (NEW.designation_state NOT IN ('quiescing', 'retired') AND ifnull({_CUR_KIND}, '') IN {_in(RECOVERY_TXN_KINDS)}));
END""",
    # RP01 F-04: a retirement is recorded by its own 'retire' operation for the current lineage, at an
    # earlier cutoff; the successor is bound later (after the successor's verified activation), once.
    f"""CREATE TRIGGER lineage_retirement_insert BEFORE INSERT ON lineage_retirement
BEGIN
  {_abort('RETIREMENT_TXN')} WHERE ifnull((SELECT txn_kind FROM commit_log WHERE seq = NEW.created_seq), '') IS NOT 'retire'
    OR NEW.retirement_operation_pk IS NOT (SELECT operation_pk FROM commit_log WHERE seq = NEW.created_seq);
  {_abort('RETIREMENT_LINEAGE')} WHERE NEW.lineage_id IS NOT (SELECT current_lineage_id FROM store_meta);
  {_abort('RETIREMENT_CUTOFF')} WHERE NEW.cutoff_seq >= NEW.created_seq;
  {_abort('RETIREMENT_SUCCESSOR_LATER')} WHERE NEW.successor_lineage_id IS NOT NULL;
END""",
    f"""CREATE TRIGGER lineage_retirement_update BEFORE UPDATE ON lineage_retirement
BEGIN
  {_abort('RETIREMENT_SUCCESSOR_ONCE')} WHERE OLD.successor_lineage_id IS NOT NULL
    OR NEW.successor_lineage_id IS NULL;
  {_abort('RETIREMENT_SUCCESSOR_SELF')} WHERE NEW.successor_lineage_id IS OLD.lineage_id;
  {_abort('RETIREMENT_SUCCESSOR_TXN')} WHERE NOT ({_CUR_OPEN}) OR ifnull({_CUR_KIND}, '') NOT IN {_in(STORE_META_TXN_KINDS)}
    OR OLD.created_seq = {_CUR_SEQ};
END""",
    # RP01 F-04 (DC-04): issuers are registered only by genesis or a reviewed migration transaction.
    f"""CREATE TRIGGER operation_issuer_insert BEFORE INSERT ON operation_issuer
BEGIN
  {_abort('ISSUER_REGISTRATION')} WHERE ifnull((SELECT txn_kind FROM commit_log WHERE seq = NEW.created_seq), '')
    NOT IN {_in(ISSUER_TXN_KINDS)};
  {_abort('ISSUER_MIGRATION_EVIDENCE')} WHERE (SELECT txn_kind FROM commit_log WHERE seq = NEW.created_seq) = 'migrate'
    AND NOT EXISTS (SELECT 1 FROM schema_migration WHERE applied_seq = NEW.created_seq AND outcome = 'applied'
                    AND to_version = (SELECT schema_version FROM store_meta));
END""",
    # ---- authority (SC §4) ------------------------------------------------
    f"""CREATE TRIGGER domain_insert BEFORE INSERT ON domain
BEGIN
  {_abort('DOMAIN_INITIAL')} WHERE NEW.current_policy_revision <> 1 OR NEW.domain_status <> 'active';
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER domain_update BEFORE UPDATE ON domain
BEGIN
  {_abort('DOMAIN_POLICY_POINTER')} WHERE NEW.current_policy_revision IS NOT OLD.current_policy_revision
    AND (NEW.current_policy_revision <= OLD.current_policy_revision
         OR NEW.current_policy_revision IS NOT (SELECT max(policy_revision) FROM domain_policy
                                                WHERE domain_id = NEW.domain_id));
  {_abort('DOMAIN_STATUS')} WHERE NEW.domain_status IS NOT OLD.domain_status AND OLD.domain_status = 'retired';
END""",
    f"""CREATE TRIGGER domain_policy_insert BEFORE INSERT ON domain_policy
BEGIN
  {_abort('POLICY_REVISION_SEQUENCE')} WHERE NEW.policy_revision IS NOT
    (SELECT ifnull(max(policy_revision), 0) + 1 FROM domain_policy WHERE domain_id = NEW.domain_id);
END""",
    """CREATE TRIGGER domain_policy_advance AFTER INSERT ON domain_policy
WHEN NEW.policy_revision > 1
BEGIN
  UPDATE domain SET current_policy_revision = NEW.policy_revision, status_seq = NEW.created_seq
   WHERE domain_id = NEW.domain_id;
END""",
    f"""CREATE TRIGGER grant_insert BEFORE INSERT ON grant_
BEGIN
  {_abort('GRANT_INITIAL')} WHERE NEW.grant_status <> 'active';
  {_abort('GRANT_POLICY_CURRENT')} WHERE NEW.policy_revision IS NOT
    (SELECT current_policy_revision FROM domain WHERE domain_id = NEW.domain_id);
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER grant_update BEFORE UPDATE OF grant_status ON grant_
WHEN NEW.grant_status IS NOT OLD.grant_status
BEGIN
  {_abort('GRANT_TERMINAL')} WHERE OLD.grant_status <> 'active';
END""",
    f"""CREATE TRIGGER route_insert BEFORE INSERT ON route
BEGIN
  {_abort('ROUTE_DEV_FIXTURE')} WHERE NEW.transport_kind = 'dev_fixture'
    AND (SELECT dev_profile FROM store_meta) IS NOT 1;
  {_abort('ROUTE_REVISION_SEQUENCE')} WHERE NEW.route_revision IS NOT
    (SELECT ifnull(max(route_revision), 0) + 1 FROM route WHERE route_id = NEW.route_id);
END""",
    f"""CREATE TRIGGER route_status_transition BEFORE UPDATE OF status ON route_status
WHEN NEW.status IS NOT OLD.status
BEGIN
  {_abort('ROUTE_STATUS')} WHERE NOT (
       (OLD.status = 'proposed' AND NEW.status IN ('approved', 'retired'))
    OR (OLD.status = 'approved' AND NEW.status IN ('suspended', 'retired'))
    OR (OLD.status = 'suspended' AND NEW.status IN ('approved', 'retired')));
END""",
    # ---- catalog membership is created with its catalog (SC §5) ----------
    f"""CREATE TRIGGER catalog_object_type_insert BEFORE INSERT ON catalog_object_type
BEGIN
  {_abort('CATALOG_SEALED')} WHERE (SELECT created_seq FROM catalog_version WHERE catalog_version = NEW.catalog_version)
    IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER catalog_relation_type_insert BEFORE INSERT ON catalog_relation_type
BEGIN
  {_abort('CATALOG_SEALED')} WHERE (SELECT created_seq FROM catalog_version WHERE catalog_version = NEW.catalog_version)
    IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER catalog_version_status BEFORE UPDATE OF status ON catalog_version
WHEN NEW.status IS NOT OLD.status
BEGIN
  {_abort('CATALOG_STATUS')} WHERE OLD.status <> 'active';
END""",
    # ---- operations and receipts (SC §8.1) --------------------------------
    f"""CREATE TRIGGER operation_insert BEFORE INSERT ON operation
BEGIN
  {_abort('OPERATION_INITIAL')} WHERE NEW.operation_state <> 'started';
  {_abort('OPERATION_TXN_KIND')} WHERE NEW.operation_kind IS NOT
    (SELECT txn_kind FROM commit_log WHERE seq = NEW.created_seq);
  {_abort('OPERATION_LINEAGE')} WHERE EXISTS (SELECT 1 FROM store_meta) AND (
    NEW.store_instance_id IS NOT (SELECT store_instance_id FROM store_meta)
    OR NEW.lineage_id IS NOT (SELECT current_lineage_id FROM store_meta));
  {_abort('SEQ_CURRENT')} WHERE NEW.state_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER operation_transition BEFORE UPDATE OF operation_state ON operation
WHEN NEW.operation_state IS NOT OLD.operation_state
BEGIN
  {_abort('OPERATION_TERMINAL')} WHERE OLD.operation_state IN ('completed', 'failed_no_effect');
  {_abort('OPERATION_TRANSITION')} WHERE NOT (
       (OLD.operation_state = 'started' AND NEW.operation_state IN
          ('effect_pending', 'completed', 'failed_no_effect', 'unknown', 'held'))
    OR (OLD.operation_state = 'effect_pending' AND NEW.operation_state IN
          ('completed', 'failed_no_effect', 'unknown', 'held'))
    OR (OLD.operation_state IN ('unknown', 'held') AND NEW.operation_state IN ('completed', 'failed_no_effect')));
  {_abort('OPERATION_COMPLETED_WITHOUT_RECEIPT')} WHERE NEW.operation_state = 'completed'
    AND NOT EXISTS (SELECT 1 FROM receipt WHERE operation_pk = NEW.operation_pk);
  {_abort('OPERATION_OUTCOME_REQUIRED')} WHERE NEW.operation_state IN ('failed_no_effect', 'unknown', 'held')
    AND NOT EXISTS (SELECT 1 FROM operation_outcome WHERE operation_pk = NEW.operation_pk);
END""",
    f"""CREATE TRIGGER receipt_insert BEFORE INSERT ON receipt
BEGIN
  {_abort('RECEIPT_OPERATION_STATE')} WHERE (SELECT operation_state FROM operation WHERE operation_pk = NEW.operation_pk)
    NOT IN ('started', 'effect_pending');
END""",
    """CREATE TRIGGER receipt_completes_operation AFTER INSERT ON receipt
BEGIN
  UPDATE operation SET operation_state = 'completed', state_seq = NEW.created_seq
   WHERE operation_pk = NEW.operation_pk;
END""",
    f"""CREATE TRIGGER operation_outcome_insert BEFORE INSERT ON operation_outcome
BEGIN
  {_abort('OUTCOME_OPERATION_STATE')} WHERE (SELECT operation_state FROM operation WHERE operation_pk = NEW.operation_pk)
    NOT IN ('started', 'effect_pending');
END""",
    # ---- source capture (SC §8.2; CK-1) ------------------------------------
    f"""CREATE TRIGGER source_capture_insert BEFORE INSERT ON source_capture
BEGIN
  {_abort('SOURCE_BASE_NOT_LATEST')} WHERE NEW.base_revision IS NOT NULL AND NEW.base_revision IS NOT
    (SELECT max(revision) FROM source_capture WHERE source_id = NEW.source_id);
  {_abort('SOURCE_ID_REUSE')} WHERE NEW.revision = 1 AND EXISTS (SELECT 1 FROM source_capture WHERE source_id = NEW.source_id);
  {_abort('SOURCE_CLOCK_REGRESSION')} WHERE NEW.revision = 1 AND NEW.clock_status = 'device_clock' AND EXISTS (
    SELECT 1 FROM source_capture WHERE domain_id = NEW.domain_id AND clock_status = 'device_clock'
      AND captured_at_us > NEW.captured_at_us);
  {_abort('SOURCE_MANUAL_CHANNEL')} WHERE (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk)
    IN ('manual_create', 'manual_revise') AND NEW.channel <> 'manual_entry';
  {_abort('SOURCE_OPERATION_KIND')} WHERE (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk)
    NOT IN ('capture', 'capture_correction', 'manual_create', 'manual_revise');
  {_abort('SOURCE_CORRECTION_KIND')} WHERE (NEW.revision > 1) <>
    ((SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk) = 'capture_correction');
END""",
    # ---- records and pointers (SC §5.2; PT-T) ------------------------------
    f"""CREATE TRIGGER record_insert BEFORE INSERT ON record
BEGIN
  {_abort('RECORD_INITIAL_POINTER')} WHERE NEW.current_revision <> 1;
END""",
    f"""CREATE TRIGGER record_pointer BEFORE UPDATE OF current_revision ON record
WHEN NEW.current_revision IS NOT OLD.current_revision
BEGIN
  {_abort('POINTER_NOT_SUCCESSOR')} WHERE NEW.current_revision <> OLD.current_revision + 1
    OR NEW.current_revision IS NOT (SELECT max(revision) FROM record_revision WHERE record_id = NEW.record_id);
END""",
    f"""CREATE TRIGGER record_revision_insert BEFORE INSERT ON record_revision
BEGIN
  {_abort('REVISION_BASE_STALE')} WHERE NEW.revision > 1 AND NEW.base_revision IS NOT
    (SELECT current_revision FROM record WHERE record_id = NEW.record_id);
  {_abort('REVISION_INITIAL_EXISTS')} WHERE NEW.revision = 1 AND EXISTS
    (SELECT 1 FROM record_revision WHERE record_id = NEW.record_id);
  {_abort('REVISION_TYPE_KEY')} WHERE NEW.type_key IS NOT (SELECT type_key FROM record WHERE record_id = NEW.record_id);
  {_abort('REVISION_KIND')} WHERE (SELECT kind FROM type_def WHERE type_key = NEW.type_key
    AND type_version = NEW.type_version) IS NOT (SELECT kind FROM record WHERE record_id = NEW.record_id);
  {_abort('REVISION_OPERATION_KIND')} WHERE (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk)
    NOT IN ('manual_create', 'manual_revise', 'admission', 'migrate');
END""",
    """CREATE TRIGGER record_revision_advance AFTER INSERT ON record_revision
WHEN NEW.revision > 1
BEGIN
  UPDATE record SET current_revision = NEW.revision WHERE record_id = NEW.record_id;
END""",
    f"""CREATE TRIGGER relation_insert BEFORE INSERT ON relation
BEGIN
  {_abort('RELATION_INITIAL_POINTER')} WHERE NEW.current_revision <> 1;
END""",
    f"""CREATE TRIGGER relation_pointer BEFORE UPDATE OF current_revision ON relation
WHEN NEW.current_revision IS NOT OLD.current_revision
BEGIN
  {_abort('POINTER_NOT_SUCCESSOR')} WHERE NEW.current_revision <> OLD.current_revision + 1
    OR NEW.current_revision IS NOT (SELECT max(revision) FROM relation_revision WHERE relation_id = NEW.relation_id);
END""",
    f"""CREATE TRIGGER relation_revision_insert BEFORE INSERT ON relation_revision
BEGIN
  {_abort('REVISION_BASE_STALE')} WHERE NEW.revision > 1 AND NEW.base_revision IS NOT
    (SELECT current_revision FROM relation WHERE relation_id = NEW.relation_id);
  {_abort('REVISION_INITIAL_EXISTS')} WHERE NEW.revision = 1 AND EXISTS
    (SELECT 1 FROM relation_revision WHERE relation_id = NEW.relation_id);
  {_abort('RELATION_TYPE')} WHERE NEW.rel_type IS NOT (SELECT rel_type FROM relation WHERE relation_id = NEW.relation_id);
  {_abort('RELATION_SUBJECT_TYPE')} WHERE NOT EXISTS (
    SELECT 1 FROM json_each((SELECT subject_types FROM relation_type_def
                             WHERE rel_type = NEW.rel_type AND rel_version = NEW.rel_version))
    WHERE value = (SELECT type_key FROM record WHERE record_id = NEW.subject_record_id));
  {_abort('RELATION_OBJECT_TYPE')} WHERE NOT EXISTS (
    SELECT 1 FROM json_each((SELECT object_types FROM relation_type_def
                             WHERE rel_type = NEW.rel_type AND rel_version = NEW.rel_version))
    WHERE value = (SELECT type_key FROM record WHERE record_id = NEW.object_record_id));
  {_abort('RELATION_REF_MODE')} WHERE NOT EXISTS (
    SELECT 1 FROM json_each((SELECT allowed_ref_modes FROM relation_type_def
                             WHERE rel_type = NEW.rel_type AND rel_version = NEW.rel_version))
    WHERE value = NEW.subject_mode) OR NOT EXISTS (
    SELECT 1 FROM json_each((SELECT allowed_ref_modes FROM relation_type_def
                             WHERE rel_type = NEW.rel_type AND rel_version = NEW.rel_version))
    WHERE value = NEW.object_mode);
  {_abort('REVISION_OPERATION_KIND')} WHERE (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk)
    NOT IN ('manual_create', 'manual_revise', 'admission', 'migrate');
END""",
    """CREATE TRIGGER relation_revision_advance AFTER INSERT ON relation_revision
WHEN NEW.revision > 1
BEGIN
  UPDATE relation SET current_revision = NEW.revision WHERE relation_id = NEW.relation_id;
END""",
    # ---- evidence targets, anchors and actor slots (EV-T) ------------------
    f"""CREATE TRIGGER field_evidence_insert BEFORE INSERT ON field_evidence
BEGIN
  {_abort('EVIDENCE_TARGET_OPERATION')} WHERE NEW.operation_pk IS NOT (
    CASE NEW.target_kind
      WHEN 'record' THEN (SELECT operation_pk FROM record_revision WHERE record_id = NEW.record_id
                          AND revision = NEW.record_revision)
      ELSE (SELECT operation_pk FROM relation_revision WHERE relation_id = NEW.relation_id
            AND revision = NEW.relation_revision) END);
  {_abort('EVIDENCE_ANCHOR_TEXT')} WHERE NEW.anchor_start IS NOT NULL AND (
    NEW.anchor_end > (SELECT length(original_text) FROM source_capture WHERE source_id = NEW.source_id
                      AND revision = NEW.source_revision)
    OR substr((SELECT original_text FROM source_capture WHERE source_id = NEW.source_id
               AND revision = NEW.source_revision), NEW.anchor_start + 1, NEW.anchor_end - NEW.anchor_start)
       IS NOT NEW.anchor_quote);
  {_abort('EVIDENCE_MANUAL_SOURCE')} WHERE NEW.evidence_origin = 'manual_entry' AND
    (SELECT channel FROM source_capture WHERE source_id = NEW.source_id AND revision = NEW.source_revision)
    IS NOT 'manual_entry';
END""",
    f"""CREATE TRIGGER operation_anchor_insert BEFORE INSERT ON operation_anchor
BEGIN
  {_abort('EVIDENCE_TARGET_OPERATION')} WHERE NEW.operation_pk IS NOT (
    CASE NEW.target_kind
      WHEN 'record' THEN (SELECT operation_pk FROM record_revision WHERE record_id = NEW.record_id
                          AND revision = NEW.record_revision)
      ELSE (SELECT operation_pk FROM relation_revision WHERE relation_id = NEW.relation_id
            AND revision = NEW.relation_revision) END);
  {_abort('EVIDENCE_ANCHOR_TEXT')} WHERE
    NEW.anchor_end > (SELECT length(original_text) FROM source_capture WHERE source_id = NEW.source_id
                      AND revision = NEW.source_revision)
    OR substr((SELECT original_text FROM source_capture WHERE source_id = NEW.source_id
               AND revision = NEW.source_revision), NEW.anchor_start + 1, NEW.anchor_end - NEW.anchor_start)
       IS NOT NEW.anchor_quote;
END""",
    f"""CREATE TRIGGER actor_slot_insert BEFORE INSERT ON actor_slot
BEGIN
  {_abort('EVIDENCE_TARGET_OPERATION')} WHERE NEW.operation_pk IS NOT (SELECT operation_pk FROM record_revision
    WHERE record_id = NEW.record_id AND revision = NEW.record_revision);
  {_abort('ACTOR_SLOT_IN_ATTRIBUTES')} WHERE json_type((SELECT attributes FROM record_revision
    WHERE record_id = NEW.record_id AND revision = NEW.record_revision),
    '$.' || json_quote(substr(NEW.path, 12))) IS NOT NULL;
  {_abort('ACTOR_SLOT_EVIDENCE')} WHERE NEW.evidence_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM field_evidence WHERE evidence_id = NEW.evidence_id AND target_kind = 'record'
      AND record_id = NEW.record_id AND record_revision = NEW.record_revision AND path = NEW.path);
END""",
    f"""CREATE TRIGGER identifier_claim_insert BEFORE INSERT ON identifier_claim
BEGIN
  {_abort('CLAIM_INITIAL')} WHERE NEW.claim_status <> 'active' OR NEW.verification_status = 'verified';
  {_abort('CLAIM_EVIDENCE')} WHERE NEW.evidence_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM field_evidence WHERE evidence_id = NEW.evidence_id AND target_kind = 'record'
      AND domain_id = NEW.domain_id AND record_id = NEW.record_id);
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER identifier_claim_transition BEFORE UPDATE ON identifier_claim
BEGIN
  {_abort('CLAIM_TERMINAL')} WHERE OLD.claim_status = 'superseded' AND NEW.claim_status IS NOT OLD.claim_status;
END""",
    f"""CREATE TRIGGER record_alias_insert BEFORE INSERT ON record_alias
BEGIN
  {_abort('ALIAS_INITIAL')} WHERE NEW.alias_status <> 'active';
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER record_alias_transition BEFORE UPDATE OF alias_status ON record_alias
WHEN NEW.alias_status IS NOT OLD.alias_status
BEGIN
  {_abort('ALIAS_TERMINAL')} WHERE OLD.alias_status = 'retired';
END""",
    # ---- AI request path (SC §8.3) ------------------------------------------
    f"""CREATE TRIGGER proposal_request_insert BEFORE INSERT ON proposal_request
BEGIN
  {_abort('REQUEST_LINEAGE')} WHERE NEW.store_instance_id IS NOT (SELECT store_instance_id FROM store_meta)
    OR NEW.lineage_id IS NOT (SELECT current_lineage_id FROM store_meta);
  {_abort('REQUEST_TEXT_DIGEST')} WHERE NEW.text_sha256 IS NOT (SELECT text_sha256 FROM source_capture
    WHERE source_id = NEW.source_id AND revision = NEW.source_revision);
  {_abort('REQUEST_CATALOG_DIGEST')} WHERE NEW.catalog_digest IS NOT (SELECT catalog_digest FROM catalog_version
    WHERE catalog_version = NEW.catalog_version);
  {_abort('REQUEST_DISCLOSURE_SCOPE')} WHERE json(NEW.disclosure_scope) IS NOT (SELECT json(disclosure_scope)
    FROM route WHERE route_id = NEW.route_id AND route_revision = NEW.route_revision);
END""",
    f"""CREATE TRIGGER request_candidate_insert BEFORE INSERT ON request_candidate
BEGIN
  {_abort('REQUEST_CANDIDATES_SEALED')} WHERE EXISTS (SELECT 1 FROM request_context WHERE request_id = NEW.request_id);
END""",
    f"""CREATE TRIGGER request_context_insert BEFORE INSERT ON request_context
BEGIN
  {_abort('REQUEST_CONTEXT_DIGEST')} WHERE NEW.context_digest IS NOT (SELECT context_digest FROM proposal_request
    WHERE request_id = NEW.request_id);
  {_abort('REQUEST_CONTEXT_CANDIDATES')} WHERE
    ifnull(json_array_length(NEW.context_canonical, '$.candidates'), -1) IS NOT
      (SELECT count(*) FROM request_candidate WHERE request_id = NEW.request_id)
    OR json_array_length(NEW.context_canonical, '$.candidates') IS NOT (SELECT count(*) FROM (
      SELECT DISTINCT json_extract(value, '$.object_id'), json_extract(value, '$.revision')
        FROM json_each(NEW.context_canonical, '$.candidates')))
    OR EXISTS (SELECT 1 FROM json_each(NEW.context_canonical, '$.candidates') j
      WHERE json_type(j.value, '$.revision') IS NOT 'integer' OR NOT EXISTS (
        SELECT 1 FROM request_candidate c WHERE c.request_id = NEW.request_id
          AND c.object_id = json_extract(j.value, '$.object_id')
          AND c.object_revision = json_extract(j.value, '$.revision')));
  {_abort('REQUEST_CONTEXT_IDENTITY')} WHERE
    json_extract(NEW.context_canonical, '$.request_id') IS NOT NEW.request_id
    OR json_extract(NEW.context_canonical, '$.domain_id') IS NOT
       (SELECT domain_id FROM proposal_request WHERE request_id = NEW.request_id)
    OR json_extract(NEW.context_canonical, '$.catalog_version') IS NOT
       (SELECT catalog_version FROM proposal_request WHERE request_id = NEW.request_id)
    OR json_extract(NEW.context_canonical, '$.source.source_id') IS NOT
       (SELECT source_id FROM proposal_request WHERE request_id = NEW.request_id)
    OR json_extract(NEW.context_canonical, '$.source.revision') IS NOT
       (SELECT source_revision FROM proposal_request WHERE request_id = NEW.request_id);
END""",
    f"""CREATE TRIGGER request_attempt_insert BEFORE INSERT ON request_attempt
BEGIN
  {_abort('ATTEMPT_INITIAL')} WHERE NEW.attempt_state <> 'prepared'
    OR NEW.dispatch_authority_digest IS NOT NULL OR NEW.raw_sha256 IS NOT NULL;
  {_abort('ATTEMPT_CONTEXT_REQUIRED')} WHERE NOT EXISTS (SELECT 1 FROM request_context WHERE request_id = NEW.request_id);
  {_abort('ATTEMPT_LINEAGE')} WHERE NEW.store_instance_id IS NOT (SELECT store_instance_id FROM proposal_request
    WHERE request_id = NEW.request_id) OR NEW.lineage_id IS NOT (SELECT lineage_id FROM proposal_request
    WHERE request_id = NEW.request_id);
  {_abort('SEQ_CURRENT')} WHERE NEW.state_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER request_attempt_transition BEFORE UPDATE ON request_attempt
BEGIN
  {_abort('ATTEMPT_TRANSITION')} WHERE NEW.attempt_state IS NOT OLD.attempt_state AND NOT (
       (OLD.attempt_state = 'prepared' AND NEW.attempt_state IN ('dispatched', 'not_sent', 'cancelled'))
    OR (OLD.attempt_state = 'dispatched' AND NEW.attempt_state IN ('response_received', 'timeout', 'unknown')));
  {_abort('ATTEMPT_DISPATCH_DIGEST')} WHERE NEW.dispatch_authority_digest IS NOT OLD.dispatch_authority_digest
    AND NOT (OLD.dispatch_authority_digest IS NULL AND NEW.attempt_state = 'dispatched');
  {_abort('ATTEMPT_RAW_ONCE')} WHERE (NEW.raw_sha256 IS NOT OLD.raw_sha256 OR NEW.raw_bytes IS NOT OLD.raw_bytes)
    AND NOT (OLD.raw_sha256 IS NULL AND NEW.attempt_state = 'response_received');
  {_abort('ATTEMPT_DISPATCHED_DIGEST')} WHERE NEW.attempt_state = 'dispatched' AND NEW.dispatch_authority_digest IS NULL;
  {_abort('ATTEMPT_STATE_SEQ')} WHERE NEW.state_seq IS NOT (SELECT max(seq) FROM commit_log);
  {_abort('ATTEMPT_STATE_SEQ')} WHERE NEW.state_seq IS NOT OLD.state_seq
    AND NEW.attempt_state IS OLD.attempt_state;
END""",
    f"""CREATE TRIGGER request_outcome_insert BEFORE INSERT ON request_outcome
BEGIN
  {_abort('OUTCOME_REQUEST_BINDING')} WHERE NOT EXISTS (
    SELECT 1 FROM request_attempt a JOIN proposal_request r ON r.request_id = a.request_id
    WHERE a.attempt_id = NEW.attempt_id AND a.request_id = NEW.request_id
      AND r.domain_id = NEW.domain_id
      AND a.store_instance_id = NEW.store_instance_id AND a.lineage_id = NEW.lineage_id);
  {_abort('OUTCOME_PROVENANCE')} WHERE
    (SELECT actor_id FROM commit_log WHERE seq = NEW.created_seq) IS NULL
    OR (SELECT lineage_id FROM commit_log WHERE seq = NEW.created_seq) IS NOT NEW.lineage_id;
  {_abort('OUTCOME_TRANSACTION_KIND')} WHERE
    (SELECT txn_kind FROM commit_log WHERE seq = NEW.created_seq) IS NOT
      CASE NEW.outcome WHEN 'not_sent' THEN 'dispatch' ELSE 'ingest' END;
  {_abort('OUTCOME_STATE')} WHERE CASE WHEN NEW.outcome = 'not_sent' THEN
      (SELECT attempt_state FROM request_attempt WHERE attempt_id = NEW.attempt_id) IS NOT 'not_sent'
      OR (SELECT raw_sha256 FROM request_attempt WHERE attempt_id = NEW.attempt_id) IS NOT NULL
    ELSE
      (SELECT attempt_state FROM request_attempt WHERE attempt_id = NEW.attempt_id) IS NOT 'response_received'
      OR (SELECT raw_sha256 FROM request_attempt WHERE attempt_id = NEW.attempt_id) IS NULL
    END;
  {_abort('OUTCOME_TRANSITION')} WHERE CASE WHEN NEW.outcome = 'not_sent' THEN
      (SELECT state_seq FROM request_attempt WHERE attempt_id = NEW.attempt_id) IS NOT NEW.created_seq
    ELSE
      (SELECT state_seq FROM request_attempt WHERE attempt_id = NEW.attempt_id) IS NULL
      OR (SELECT state_seq FROM request_attempt WHERE attempt_id = NEW.attempt_id) >= NEW.created_seq
    END;
  {_abort('OUTCOME_DUPLICATE')} WHERE EXISTS (SELECT 1 FROM request_outcome
    WHERE request_id = NEW.request_id AND attempt_id = NEW.attempt_id);
  {_abort('OUTCOME_HELD_DUPLICATE')} WHERE NEW.held_id IS NOT NULL AND EXISTS
    (SELECT 1 FROM request_outcome WHERE held_id = NEW.held_id);
  {_abort('OUTCOME_NOT_SENT_EFFECTS')} WHERE NEW.outcome = 'not_sent' AND (
    EXISTS (SELECT 1 FROM proposal WHERE request_id = NEW.request_id)
    OR (SELECT count(*) FROM held_response WHERE created_seq = NEW.created_seq) <> 0);
  {_abort('OUTCOME_REJECTED_EFFECTS')} WHERE NEW.outcome = 'rejected' AND (
    EXISTS (SELECT 1 FROM proposal WHERE request_id = NEW.request_id)
    OR (SELECT count(*) FROM held_response WHERE created_seq = NEW.created_seq) <> 0);
  {_abort('OUTCOME_HELD_LINK')} WHERE NEW.outcome = 'held' AND (
    EXISTS (SELECT 1 FROM proposal WHERE request_id = NEW.request_id)
    OR NOT EXISTS (SELECT 1 FROM held_response h WHERE h.held_id = NEW.held_id
         AND h.created_seq = NEW.created_seq
         AND h.current_instance = NEW.store_instance_id
         AND h.raw_sha256 = (SELECT raw_sha256 FROM request_attempt WHERE attempt_id = NEW.attempt_id)
         AND h.raw_bytes = (SELECT raw_bytes FROM request_attempt WHERE attempt_id = NEW.attempt_id)
         AND h.reason_code = NEW.error_code)
    OR (SELECT count(*) FROM held_response WHERE created_seq = NEW.created_seq) IS NOT 1);
  {_abort('OUTCOME_COMMITTED_PROPOSAL')} WHERE NEW.outcome = 'committed' AND (
    (SELECT count(*) FROM held_response WHERE created_seq = NEW.created_seq) <> 0
    OR NOT EXISTS (SELECT 1 FROM proposal p JOIN proposal_revision r
         ON r.proposal_id = p.proposal_id AND r.revision = 1
         WHERE p.request_id = NEW.request_id
           AND p.created_seq = NEW.created_seq
           AND r.created_seq = NEW.created_seq));
END""",
    # ---- proposal, groups, pins (DC-02) --------------------------------------
    f"""CREATE TRIGGER proposal_insert BEFORE INSERT ON proposal
BEGIN
  {_abort('PROPOSAL_INITIAL_POINTER')} WHERE NEW.current_revision <> 1;
  {_abort('PROPOSAL_TERMINAL_OUTCOME')} WHERE EXISTS
    (SELECT 1 FROM request_outcome WHERE request_id = NEW.request_id);
END""",
    f"""CREATE TRIGGER proposal_pointer BEFORE UPDATE OF current_revision ON proposal
WHEN NEW.current_revision IS NOT OLD.current_revision
BEGIN
  {_abort('POINTER_NOT_SUCCESSOR')} WHERE NEW.current_revision <> OLD.current_revision + 1
    OR NEW.current_revision IS NOT (SELECT max(revision) FROM proposal_revision WHERE proposal_id = NEW.proposal_id);
END""",
    f"""CREATE TRIGGER proposal_revision_insert BEFORE INSERT ON proposal_revision
BEGIN
  {_abort('REVISION_BASE_STALE')} WHERE NEW.revision > 1 AND NEW.base_revision IS NOT
    (SELECT current_revision FROM proposal WHERE proposal_id = NEW.proposal_id);
  {_abort('REVISION_INITIAL_EXISTS')} WHERE NEW.revision = 1 AND EXISTS
    (SELECT 1 FROM proposal_revision WHERE proposal_id = NEW.proposal_id);
  {_abort('REVISION_OPERATION')} WHERE NEW.origin = 'review_edit' AND (
    (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT 'review_edit'
    OR (SELECT domain_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT
       (SELECT domain_id FROM proposal WHERE proposal_id = NEW.proposal_id)
    OR (SELECT actor_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT NEW.actor_id);
  {_abort('REVISION_ACTIVE_APPROVAL')} WHERE NEW.revision > 1 AND EXISTS (SELECT 1 FROM approval
    WHERE proposal_id = NEW.proposal_id AND approval_status = 'active');
END""",
    """CREATE TRIGGER proposal_revision_advance AFTER INSERT ON proposal_revision
WHEN NEW.revision > 1
BEGIN
  UPDATE proposal SET current_revision = NEW.revision WHERE proposal_id = NEW.proposal_id;
END""",
    f"""CREATE TRIGGER group_pin_insert BEFORE INSERT ON group_pin
BEGIN
  {_abort('GROUP_PINS_SEALED')} WHERE EXISTS (SELECT 1 FROM group_state WHERE group_id = NEW.group_id
    AND proposal_revision = NEW.proposal_revision);
  {_abort('GROUP_PIN_REQUEST')} WHERE NEW.request_id IS NOT (SELECT request_id FROM proposal_group
    WHERE group_id = NEW.group_id);
END""",
    f"""CREATE TRIGGER group_state_insert BEFORE INSERT ON group_state
BEGIN
  {_abort('GROUP_BASE_NONCANONICAL')} WHERE NEW.base_canonical IS NOT ifnull((
    SELECT '{{' || group_concat(json_quote(object_id) || ':' || val, ',' ORDER BY object_id) || '}}' FROM (
      SELECT object_id,
             CASE WHEN count(*) = 1 THEN CAST(min(object_revision) AS TEXT)
                  ELSE '[' || group_concat(object_revision, ',' ORDER BY object_revision) || ']' END AS val
        FROM group_pin WHERE group_id = NEW.group_id AND proposal_revision = NEW.proposal_revision
       GROUP BY object_id)), '{{}}');
  {_abort('GROUP_VALIDATION_CODES')} WHERE (NEW.validation_status = 'blocked') IS NOT EXISTS (
    SELECT 1 FROM json_each(NEW.codes) WHERE json_extract(value, '$.class') = 'block');
  {_abort('GROUP_CODES_SHAPE')} WHERE EXISTS (SELECT 1 FROM json_each(NEW.codes) WHERE
    json_type(value) IS NOT 'object' OR json_extract(value, '$.class') NOT IN ('block', 'review', 'info')
    OR json_type(value, '$.code') IS NOT 'text' OR json_type(value, '$.path') IS NOT 'text');
END""",
    f"""CREATE TRIGGER review_generation_insert BEFORE INSERT ON review_generation
BEGIN
  {_abort('GENERATION_SEQUENCE')} WHERE NEW.generation IS NOT
    (SELECT ifnull(max(generation), 0) + 1 FROM review_generation WHERE group_id = NEW.group_id);
  {_abort('GENERATION_OPERATION')} WHERE NEW.cause = 'reopen' AND (
    (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT 'review_reopen'
    OR (SELECT domain_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT
       (SELECT domain_id FROM proposal_group WHERE group_id = NEW.group_id));
  {_abort('GENERATION_REOPEN')} WHERE NEW.generation > 1 AND (
    NOT EXISTS (SELECT 1 FROM group_decision WHERE group_id = NEW.group_id
                AND generation = NEW.generation - 1 AND decision = 'rejected')
    OR EXISTS (SELECT 1 FROM group_admission WHERE group_id = NEW.group_id));
END""",
    f"""CREATE TRIGGER group_decision_insert BEFORE INSERT ON group_decision
BEGIN
  {_abort('DECISION_GENERATION')} WHERE NEW.generation IS NOT
    (SELECT max(generation) FROM review_generation WHERE group_id = NEW.group_id);
  {_abort('DECISION_ADMITTED')} WHERE EXISTS (SELECT 1 FROM group_admission WHERE group_id = NEW.group_id);
  {_abort('DECISION_OPERATION')} WHERE
    (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT
      CASE NEW.decision WHEN 'rejected' THEN 'review_reject' ELSE 'review_defer' END
    OR (SELECT domain_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT
       (SELECT domain_id FROM proposal_group WHERE group_id = NEW.group_id)
    OR (SELECT actor_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT NEW.actor_id;
END""",
    """CREATE TRIGGER group_decision_reject_approvals AFTER INSERT ON group_decision
WHEN NEW.decision = 'rejected'
BEGIN
  UPDATE approval SET approval_status = 'invalidated', status_seq = NEW.created_seq
   WHERE group_id = NEW.group_id AND approval_status = 'active';
END""",
    # ---- approval: pins-first and acks-first sealing (DC-02, SC §9.1) ---------
    f"""CREATE TRIGGER approval_pin_insert BEFORE INSERT ON approval_pin
BEGIN
  {_abort('APPROVAL_PINS_SEALED')} WHERE EXISTS (SELECT 1 FROM approval WHERE approval_id = NEW.approval_id);
END""",
    f"""CREATE TRIGGER approval_ack_insert BEFORE INSERT ON approval_ack
BEGIN
  {_abort('APPROVAL_ACKS_SEALED')} WHERE EXISTS (SELECT 1 FROM approval WHERE approval_id = NEW.approval_id);
END""",
    f"""CREATE TRIGGER approval_insert BEFORE INSERT ON approval
BEGIN
  {_abort('APPROVAL_INITIAL')} WHERE NEW.approval_status <> 'active' OR NEW.consumed_by_operation_pk IS NOT NULL;
  {_abort('APPROVAL_OPERATION')} WHERE
    (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT 'review_approve'
    OR (SELECT domain_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT NEW.domain_id
    OR (SELECT actor_id FROM operation WHERE operation_pk = NEW.operation_pk) IS NOT NEW.approved_by;
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
  {_abort('APPROVAL_LINEAGE')} WHERE NEW.store_instance_id IS NOT (SELECT store_instance_id FROM store_meta)
    OR NEW.lineage_id IS NOT (SELECT current_lineage_id FROM store_meta);
  {_abort('APPROVAL_GROUP_BINDING')} WHERE
    NEW.group_key IS NOT (SELECT group_key FROM proposal_group WHERE group_id = NEW.group_id)
    OR NEW.proposal_id IS NOT (SELECT proposal_id FROM proposal_group WHERE group_id = NEW.group_id)
    OR NEW.proposal_revision IS NOT (SELECT current_revision FROM proposal WHERE proposal_id = NEW.proposal_id)
    OR NEW.group_digest IS NOT (SELECT group_digest FROM group_state WHERE group_id = NEW.group_id
                                AND proposal_revision = NEW.proposal_revision)
    OR NEW.base_canonical IS NOT (SELECT base_canonical FROM group_state WHERE group_id = NEW.group_id
                                  AND proposal_revision = NEW.proposal_revision);
  {_abort('APPROVAL_REQUEST_BINDING')} WHERE
    NEW.context_digest IS NOT (SELECT context_digest FROM proposal_request WHERE request_id = NEW.request_id)
    OR NEW.authority_binding_digest IS NOT (SELECT authority_binding_digest FROM proposal_request
                                            WHERE request_id = NEW.request_id)
    OR NEW.source_id IS NOT (SELECT source_id FROM proposal_request WHERE request_id = NEW.request_id)
    OR NEW.source_revision IS NOT (SELECT source_revision FROM proposal_request WHERE request_id = NEW.request_id)
    OR NEW.text_sha256 IS NOT (SELECT text_sha256 FROM proposal_request WHERE request_id = NEW.request_id)
    OR NEW.catalog_version IS NOT (SELECT catalog_version FROM proposal_request WHERE request_id = NEW.request_id)
    OR NEW.catalog_digest IS NOT (SELECT catalog_digest FROM proposal_request WHERE request_id = NEW.request_id);
  {_abort('APPROVAL_GROUP_STATE')} WHERE
    (SELECT validation_status FROM group_state WHERE group_id = NEW.group_id
       AND proposal_revision = NEW.proposal_revision) IS NOT 'valid'
    OR NEW.review_generation IS NOT (SELECT max(generation) FROM review_generation WHERE group_id = NEW.group_id)
    OR EXISTS (SELECT 1 FROM group_decision WHERE group_id = NEW.group_id AND generation = NEW.review_generation
               AND decision = 'rejected')
    OR EXISTS (SELECT 1 FROM group_admission WHERE group_id = NEW.group_id);
  {_abort('APPROVAL_PIN_SET')} WHERE
    (SELECT count(*) FROM approval_pin WHERE approval_id = NEW.approval_id) IS NOT
    (SELECT count(*) FROM group_pin WHERE group_id = NEW.group_id AND proposal_revision = NEW.proposal_revision)
    OR EXISTS (SELECT 1 FROM approval_pin WHERE approval_id = NEW.approval_id
               AND (group_id IS NOT NEW.group_id OR proposal_revision IS NOT NEW.proposal_revision
                    OR domain_id IS NOT NEW.domain_id));
  {_abort('APPROVAL_ACK_SET')} WHERE
    (SELECT count(*) FROM approval_ack WHERE approval_id = NEW.approval_id) IS NOT
    (SELECT count(*) FROM json_each((SELECT codes FROM group_state WHERE group_id = NEW.group_id
                                     AND proposal_revision = NEW.proposal_revision))
      WHERE json_extract(value, '$.class') = 'review')
    OR EXISTS (SELECT 1 FROM approval_ack a WHERE a.approval_id = NEW.approval_id AND (a.domain_id IS NOT NEW.domain_id
      OR NOT EXISTS (SELECT 1 FROM json_each((SELECT codes FROM group_state WHERE group_id = NEW.group_id
                                               AND proposal_revision = NEW.proposal_revision)) j
                     WHERE json_extract(j.value, '$.class') = 'review'
                       AND json_extract(j.value, '$.code') = a.code AND json_extract(j.value, '$.path') = a.path)));
END""",
    f"""CREATE TRIGGER approval_transition BEFORE UPDATE ON approval
BEGIN
  {_abort('APPROVAL_TRANSITION')} WHERE NEW.approval_status IS NOT OLD.approval_status
    AND NOT (OLD.approval_status = 'active' AND NEW.approval_status IN ('invalidated', 'suspended', 'consumed'));
  {_abort('APPROVAL_CONSUMED_BY')} WHERE NEW.consumed_by_operation_pk IS NOT OLD.consumed_by_operation_pk
    AND NOT (OLD.consumed_by_operation_pk IS NULL AND NEW.approval_status = 'consumed'
             AND EXISTS (SELECT 1 FROM group_admission WHERE approval_id = NEW.approval_id
                         AND operation_pk = NEW.consumed_by_operation_pk));
END""",
    f"""CREATE TRIGGER group_admission_insert BEFORE INSERT ON group_admission
BEGIN
  {_abort('ADMISSION_APPROVAL')} WHERE NOT EXISTS (SELECT 1 FROM approval WHERE approval_id = NEW.approval_id
    AND group_id = NEW.group_id AND approval_status = 'active' AND proposal_revision = NEW.proposal_revision
    AND review_generation = NEW.review_generation AND approved_by = NEW.approved_by);
  {_abort('ADMISSION_OPERATION_KIND')} WHERE (SELECT operation_kind FROM operation WHERE operation_pk = NEW.operation_pk)
    IS NOT 'admission';
  {_abort('ADMISSION_NOT_CURRENT')} WHERE NEW.proposal_revision IS NOT (SELECT p.current_revision FROM proposal p
      JOIN proposal_group g ON g.proposal_id = p.proposal_id WHERE g.group_id = NEW.group_id)
    OR NEW.review_generation IS NOT (SELECT max(generation) FROM review_generation WHERE group_id = NEW.group_id)
    OR EXISTS (SELECT 1 FROM group_decision WHERE group_id = NEW.group_id AND generation = NEW.review_generation
               AND decision = 'rejected');
END""",
    # ---- incidents -------------------------------------------------------------
    f"""CREATE TRIGGER integrity_incident_insert BEFORE INSERT ON integrity_incident
BEGIN
  {_abort('INCIDENT_INITIAL')} WHERE NEW.incident_status = 'resolved';
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq OR NEW.detected_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER integrity_incident_transition BEFORE UPDATE ON integrity_incident
BEGIN
  {_abort('INCIDENT_TERMINAL')} WHERE OLD.incident_status = 'resolved';
END""",
    f"""CREATE TRIGGER route_status_insert BEFORE INSERT ON route_status
BEGIN
  {_abort('ROUTE_STATUS_INITIAL')} WHERE NEW.status <> 'proposed';
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER catalog_version_insert BEFORE INSERT ON catalog_version
BEGIN
  {_abort('CATALOG_INITIAL')} WHERE NEW.status <> 'active';
  {_abort('SEQ_CURRENT')} WHERE NEW.status_seq IS NOT NEW.created_seq;
END""",
    f"""CREATE TRIGGER store_meta_insert BEFORE INSERT ON store_meta
BEGIN
  {_abort('STORE_META_ROLE_INITIAL')} WHERE NEW.store_role <> 'primary';
END""",
]


def _generated_triggers(conn: sqlite3.Connection) -> list[str]:
    """created_seq currency, immutability and lifecycle column allowlists."""
    out = []
    effect_tables: list[str] = []
    for table in TABLE_NAMES:
        cols = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
        if "created_seq" in cols:
            out.append(
                f"CREATE TRIGGER {table}_created_seq BEFORE INSERT ON {table}\nBEGIN\n"
                f"  {_abort('CREATED_SEQ_NOT_CURRENT')} WHERE NEW.created_seq IS NOT (SELECT max(seq) FROM commit_log);\n"
                f"  {_abort('COMMIT_SEALED')} WHERE EXISTS (SELECT 1 FROM commit_seal WHERE seq = NEW.created_seq);\n"
                "END")
        if "created_seq" in cols and "operation_pk" in cols:
            out.append(
                f"CREATE TRIGGER {table}_operation_current BEFORE INSERT ON {table}\n"
                "WHEN NEW.operation_pk IS NOT NULL\nBEGIN\n"
                f"  {_abort('OPERATION_NOT_CURRENT')} WHERE NEW.operation_pk IS NOT "
                "(SELECT operation_pk FROM commit_log WHERE seq = NEW.created_seq);\n"
                f"  {_abort('OPERATION_SETTLED')} WHERE (SELECT operation_state FROM operation "
                "WHERE operation_pk = NEW.operation_pk) NOT IN ('started', 'effect_pending');\nEND")
            if table not in ("operation", "receipt", "operation_outcome"):
                effect_tables.append(table)
        if table in DERIVED_TABLES:
            continue
        out.append(f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}\nBEGIN\n"
                   f"  {_abort('NO_DELETE')};\nEND")
        mutable = LIFECYCLE_COLUMNS.get(table)
        if mutable is None:
            out.append(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE ON {table}\nBEGIN\n"
                       f"  {_abort('IMMUTABLE')};\nEND")
            continue
        frozen = [c for c in cols if c not in mutable]
        cond = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in frozen)
        out.append(f"CREATE TRIGGER {table}_frozen_columns BEFORE UPDATE ON {table}\nWHEN {cond}\nBEGIN\n"
                   f"  {_abort('IMMUTABLE_COLUMN')};\nEND")
        for seq_col in sorted(SEQ_COLUMNS & set(mutable)):
            # Any change of a lifecycle column (or of the seq itself) must stamp the current commit seq.
            changed = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in mutable)
            out.append(
                f"CREATE TRIGGER {table}_{seq_col}_current BEFORE UPDATE ON {table}\n"
                f"WHEN {changed}\nBEGIN\n"
                f"  {_abort('SEQ_CURRENT')} WHERE NEW.{seq_col} IS NOT (SELECT max(seq) FROM commit_log);\n"
                f"  {_abort('COMMIT_SEALED')} WHERE EXISTS (SELECT 1 FROM commit_seal WHERE seq = NEW.{seq_col});\nEND")
    # An operation that failed without effect has no effect rows (REL-08, SC §8.1).
    effects = " OR ".join(f"EXISTS (SELECT 1 FROM {t} WHERE operation_pk = NEW.operation_pk)" for t in effect_tables)
    out.append("CREATE TRIGGER operation_no_effect BEFORE UPDATE OF operation_state ON operation\n"
               "WHEN NEW.operation_state = 'failed_no_effect'\nBEGIN\n"
               f"  {_abort('OPERATION_EFFECTS_EXIST')} WHERE {effects};\nEND")
    # The seal is the transaction's last row: current commit only, and its operation is no longer 'started'
    # (completed with receipt, failed/unknown/held with outcome, or an explicit effect_pending intent) (REL-03).
    # RP02 R02-07: at the seal, the lifecycle rows of the transaction agree with each other. A retirement
    # row, the retired designation (same seq) and the retired role exist together or not at all; the role
    # and the current lineage's designation never disagree; a migration commit carries its applied
    # migration row for the store's schema version.
    cur_designation = ("(SELECT designation_state FROM writer_designation WHERE lineage_id = "
                       "(SELECT current_lineage_id FROM store_meta))")
    out.append("CREATE TRIGGER commit_seal_insert BEFORE INSERT ON commit_seal\nBEGIN\n"
               f"  {_abort('COMMIT_SEAL_CURRENT')} WHERE NEW.seq IS NOT (SELECT max(seq) FROM commit_log);\n"
               f"  {_abort('COMMIT_OPERATION_OPEN')} WHERE (SELECT o.operation_state FROM commit_log c JOIN operation o "
               "ON o.operation_pk = c.operation_pk WHERE c.seq = NEW.seq) = 'started';\n"
               f"  {_abort('RETIREMENT_INCOMPLETE')} WHERE EXISTS (SELECT 1 FROM lineage_retirement r JOIN "
               "writer_designation w USING (lineage_id) WHERE r.created_seq = NEW.seq AND NOT (w.designation_state = "
               "'retired' AND w.state_seq = NEW.seq AND r.lineage_id = (SELECT current_lineage_id FROM store_meta) "
               "AND (SELECT store_role FROM store_meta) = 'retired'))\n"
               "    OR EXISTS (SELECT 1 FROM writer_designation w WHERE w.designation_state = 'retired' AND "
               "w.state_seq = NEW.seq AND NOT EXISTS (SELECT 1 FROM lineage_retirement r WHERE r.lineage_id = "
               "w.lineage_id AND r.created_seq = NEW.seq));\n"
               f"  {_abort('LIFECYCLE_ROLE')} WHERE ((SELECT store_role FROM store_meta) = 'retired') IS NOT "
               f"({cur_designation} = 'retired');\n"
               f"  {_abort('MIGRATION_UNRECORDED')} WHERE (SELECT txn_kind FROM commit_log WHERE seq = NEW.seq) = "
               "'migrate' AND NOT EXISTS (SELECT 1 FROM schema_migration WHERE applied_seq = NEW.seq AND outcome = "
               "'applied' AND to_version = (SELECT schema_version FROM store_meta));\n"
               f"  {_abort('COMMIT_COMMITTED_OUTCOME_MISSING')} WHERE (SELECT txn_kind FROM commit_log "
               "WHERE seq = NEW.seq) = 'ingest' AND EXISTS (SELECT 1 FROM proposal p WHERE p.created_seq = NEW.seq "
               "AND NOT EXISTS (SELECT 1 FROM request_outcome o WHERE o.request_id = p.request_id "
               "AND o.outcome = 'committed' AND o.created_seq = NEW.seq));\n"
               f"  {_abort('COMMIT_NOT_SENT_OUTCOME_MISSING')} WHERE EXISTS (SELECT 1 FROM request_attempt a "
               "WHERE a.attempt_state = 'not_sent' AND a.state_seq = NEW.seq AND NOT EXISTS "
               "(SELECT 1 FROM request_outcome o WHERE o.attempt_id = a.attempt_id "
               "AND o.request_id = a.request_id AND o.outcome = 'not_sent' AND o.created_seq = NEW.seq));\nEND")
    return out


def fts_table_name(domain_ordinal: int) -> str:
    if isinstance(domain_ordinal, bool) or not isinstance(domain_ordinal, int) or domain_ordinal < 1:
        raise ValueError("invalid domain ordinal")
    return f"fts_d{domain_ordinal}"


def fts_table_ddl(domain_ordinal: int) -> str:
    """Per-domain FTS5 trigram table (SC §12, D-05). Derived asynchronous."""
    return (f"CREATE VIRTUAL TABLE {fts_table_name(domain_ordinal)} USING fts5("
            "body, target_kind UNINDEXED, target_id UNINDEXED, target_revision UNINDEXED, field UNINDEXED, "
            "tokenize = 'trigram')")


@lru_cache(maxsize=1)
def schema_statements() -> tuple[str, ...]:
    """The exact ordered DDL of schema v1 (tables, indexes, triggers)."""
    probe = sqlite3.connect(":memory:")
    try:
        for ddl in TABLES:
            probe.execute(ddl)
        generated = _generated_triggers(probe)
    finally:
        probe.close()
    return tuple(TABLES) + tuple(INDEXES) + tuple(RULE_TRIGGERS) + tuple(generated)


def schema_sql() -> str:
    return ";\n".join(schema_statements()) + ";\n"


def schema_digest() -> str:
    return "sha256:" + hashlib.sha256(("prims.store.schema/1\n" + schema_sql()).encode("utf-8")).hexdigest()


def apply_schema(conn: sqlite3.Connection) -> None:
    """Create schema v1 inside the caller's open transaction."""
    for statement in schema_statements():
        conn.execute(statement)
