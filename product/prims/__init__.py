"""PRIMS product package (R1 synthetic implementation, WP01 Foundation).

Status: I-1 implementation candidate under claim R1-I01-A01. Not accepted, not
frozen, not released. Synthetic data only.

Package layout and ownership (development/R1_IMPLEMENTATION_PACKAGES.md §2):
- ``prims.core``     canonical JSON, digests, identifiers, errors, limits,
                     text/anchor rules, typed scientific values (WP01).
- ``prims.store``    executable SQLite schema, genesis/open/lock, writer
                     admission, authority, operations/receipts (WP01).
- ``prims.service``  ``facade``, ``capture``, ``records``, ``candidates`` and
                     ``query`` are WP01; other modules belong to other packages.
                     ``prims.service`` and ``prims.catalog`` are implicit
                     namespace packages because their ``__init__`` paths are not
                     assigned to any package.
- ``prims.catalog.engine`` shared catalog engine (WP01); definitions are WP04.
- ``prims.cli``      developer CLI over the facade (WP01).

The product never imports the frozen exploration tree ``experiments/ds12``.
"""

__all__ = ["__version__", "SCHEMA_VERSION", "CANONICAL_PROFILE"]

__version__ = "0.1.0.dev0+r1-i01-a01"

#: Physical store schema version implemented by this build (I-1 kernel).
SCHEMA_VERSION = 1

#: DS-10 §3.1 canonical profile, exactly.
CANONICAL_PROFILE = "prims.canonical/python-sorted-json/1"
