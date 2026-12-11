"""Physical schema and synthetic type catalog for the exploration store.

Exploration schema only: typed common columns plus catalog-validated attributes,
one generic qualified relation table. Not a frozen R1 physical schema.
"""

from __future__ import annotations

from . import CATALOG_VERSION

# Versioned declarative catalog: allowed object types, attribute names/kinds and
# relation types with endpoint types. Proposals may use only these.
CATALOG = {
    "version": CATALOG_VERSION,
    "object_types": {
        "specimen": {"attributes": {"material": "text", "note": "text"}},
        "instrument": {"attributes": {"model": "text", "note": "text"}},
        "measurement_event": {
            "attributes": {
                "occurred_literal": "text",
                "attempt_count": "integer",
                "observation": "text",
                "status": "text",
            }
        },
        "configuration_change": {
            "attributes": {"occurred_literal": "text", "component": "text", "note": "text"}
        },
    },
    "relation_types": {
        "measured_specimen": {"subject": ["measurement_event"], "object": ["specimen"]},
        "used_instrument": {
            "subject": ["measurement_event", "configuration_change"],
            "object": ["instrument"],
        },
    },
}

DDL = r"""
CREATE TABLE store_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;

CREATE TABLE commit_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  lineage_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  ref TEXT NOT NULL,
  recorded_utc TEXT NOT NULL
) STRICT;

CREATE TABLE domain (
  domain_id TEXT PRIMARY KEY,
  label TEXT NOT NULL UNIQUE,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq)
) STRICT;

CREATE TABLE grant_ (
  grant_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  actor TEXT NOT NULL,
  operations TEXT NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1)),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq)
) STRICT;

CREATE TABLE source_capture (
  source_id TEXT NOT NULL,
  revision INTEGER NOT NULL CHECK (revision >= 1),
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  actor TEXT NOT NULL,
  channel TEXT NOT NULL,
  text TEXT NOT NULL,
  text_sha256 TEXT NOT NULL,
  captured_literal TEXT,
  captured_offset TEXT NOT NULL,
  captured_utc TEXT,
  recorded_utc TEXT NOT NULL,
  correction_of_revision INTEGER,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (source_id, revision)
) STRICT;

CREATE TABLE object (
  object_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  type TEXT NOT NULL,
  label TEXT NOT NULL,
  current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
  catalog_version TEXT NOT NULL,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq)
) STRICT;

CREATE TABLE object_revision (
  object_id TEXT NOT NULL REFERENCES object(object_id),
  revision INTEGER NOT NULL,
  label TEXT NOT NULL,
  attributes TEXT NOT NULL,
  source_id TEXT,
  source_revision INTEGER,
  origin TEXT NOT NULL,
  operation_id TEXT,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (object_id, revision),
  FOREIGN KEY (source_id, source_revision) REFERENCES source_capture(source_id, revision)
) STRICT;

CREATE TABLE alias (
  object_id TEXT NOT NULL REFERENCES object(object_id),
  alias TEXT NOT NULL,
  PRIMARY KEY (object_id, alias)
) STRICT;

CREATE INDEX object_domain_type ON object(domain_id, type);

CREATE TABLE relation (
  relation_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  rel_type TEXT NOT NULL,
  subject_id TEXT NOT NULL REFERENCES object(object_id),
  object_id TEXT NOT NULL REFERENCES object(object_id),
  object_revision INTEGER NOT NULL,
  source_id TEXT NOT NULL,
  source_revision INTEGER NOT NULL,
  anchor TEXT NOT NULL,
  operation_id TEXT NOT NULL,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  FOREIGN KEY (source_id, source_revision) REFERENCES source_capture(source_id, revision)
) STRICT;

CREATE TABLE proposal_request (
  request_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  source_id TEXT NOT NULL,
  source_revision INTEGER NOT NULL,
  catalog_version TEXT NOT NULL,
  candidates TEXT NOT NULL,
  candidates_digest TEXT NOT NULL,
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  transport TEXT NOT NULL,
  requested_by TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','responded','suspended')),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  FOREIGN KEY (source_id, source_revision) REFERENCES source_capture(source_id, revision)
) STRICT;

CREATE TABLE held_response (
  held_id TEXT PRIMARY KEY,
  claimed_request_id TEXT,
  reason TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  raw_bytes INTEGER NOT NULL,
  recorded_utc TEXT NOT NULL,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq)
) STRICT;

CREATE TABLE proposal (
  proposal_id TEXT NOT NULL,
  revision INTEGER NOT NULL CHECK (revision >= 1),
  request_id TEXT NOT NULL REFERENCES proposal_request(request_id),
  payload TEXT NOT NULL,
  payload_digest TEXT NOT NULL,
  origin TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('ready','superseded')),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (proposal_id, revision)
) STRICT;

CREATE TABLE approval (
  approval_id TEXT PRIMARY KEY,
  proposal_id TEXT NOT NULL,
  proposal_revision INTEGER NOT NULL,
  group_key TEXT NOT NULL,
  group_digest TEXT NOT NULL,
  actor TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('active','suspended')),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  FOREIGN KEY (proposal_id, proposal_revision) REFERENCES proposal(proposal_id, revision)
) STRICT;

CREATE TABLE group_disposition (
  proposal_id TEXT NOT NULL,
  group_key TEXT NOT NULL,
  disposition TEXT NOT NULL CHECK (disposition IN ('admitted','rejected','deferred')),
  operation_id TEXT,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (proposal_id, group_key)
) STRICT;

CREATE TABLE admission_receipt (
  issuer TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  operation_id TEXT NOT NULL,
  payload_digest TEXT NOT NULL,
  receipt TEXT NOT NULL,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (issuer, domain_id, operation_id)
) STRICT;

CREATE TABLE storage_root (
  root_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  bound_path TEXT NOT NULL,
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq)
) STRICT;

CREATE TABLE native_ref (
  ref_id TEXT PRIMARY KEY,
  domain_id TEXT NOT NULL REFERENCES domain(domain_id),
  root_id TEXT NOT NULL REFERENCES storage_root(root_id),
  rel_path TEXT NOT NULL,
  original_name TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  observed_utc TEXT NOT NULL,
  object_id TEXT REFERENCES object(object_id),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq)
) STRICT;
"""
