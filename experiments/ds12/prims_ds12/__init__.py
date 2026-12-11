"""DS-12-A01 bounded synthetic exploration prototype.

Standard-library Python + bundled SQLite + native filesystem vertical slice.
Exploration only: not production code, not an accepted R1 interface, no actual
AI/provider transport. See ../README.md.
"""

PROTOTYPE_ID = "DS-12-A01"
SCHEMA_VERSION = 2  # 2: proposal_request.requested_by
CATALOG_VERSION = "ds12-catalog/1"
PROPOSAL_SCHEMA = "prims.ds12.proposal/1"
