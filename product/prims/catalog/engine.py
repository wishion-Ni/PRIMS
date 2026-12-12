"""Catalog engine: validate, install and resolve versioned type catalogs (SC §5; DS-10 §2.2).

A catalog is a canonical object ``{"version", "object_types", "relation_types"}``.
Its digest is ``digest("prims.catalog/1", catalog)``. Installation is one
``catalog_load`` operation that writes immutable type definitions, the
catalog version and its membership rows in the same transaction (the schema
seals membership afterwards).

Interim decisions (reported for owner review, never silently widened):

- DS-10 kinds outside the SC kind enumeration map through
  :data:`KIND_ALIASES` (``measurement_event`` and ``configuration_change`` →
  ``event``); any other unknown kind is rejected.
- An object type redefined under the same ``(type_key, type_version)`` with
  different content is ``CAT_DEFINITION_CONFLICT``; relation types carry no
  wire version, so an unchanged definition reuses its stored version and a
  changed one gets the next version.
- Relation subject/object constraints are stored as type keys; reference
  modes default to ``logical`` and ``pinned`` (``temp`` exists only inside a
  proposal).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Mapping

from prims.core import canonical, values
from prims.core.errors import PrimsError
from prims.core.ids import is_catalog_version, is_key
from prims.store import schema

KIND_ALIASES = {"measurement_event": "event", "configuration_change": "event"}
DEFAULT_REF_MODES = ("logical", "pinned")
CATALOG_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=12, max_object_keys=1024, max_list_items=1024,
                                  max_string=4000)
QUALIFIER_EVIDENCE_STATUS = "evidence_status"


@dataclass(frozen=True)
class ObjectType:
    key: str
    wire_kind: str
    kind: str
    type_version: int
    attributes: Mapping[str, Any]


@dataclass(frozen=True)
class RelationType:
    key: str
    subject: tuple
    object: tuple
    qualifiers: Mapping[str, Any]


@dataclass(frozen=True)
class Catalog:
    version: str
    digest: str
    object_types: Mapping[str, ObjectType]
    relation_types: Mapping[str, RelationType]
    canonical_value: Mapping[str, Any]

    def object_type(self, key: Any) -> ObjectType:
        if not isinstance(key, str) or key not in self.object_types:
            raise PrimsError("CAT_NOT_MEMBER", "type is not a member of the catalog", field="type")
        return self.object_types[key]

    def relation_type(self, key: Any) -> RelationType:
        if not isinstance(key, str) or key not in self.relation_types:
            raise PrimsError("CAT_NOT_MEMBER", "relation type is not a member of the catalog", field="rel_type")
        return self.relation_types[key]


def _fail(path: str, message: str) -> PrimsError:
    return PrimsError("CAT_INVALID", message, path=path)


def parse_catalog(value: Any) -> Catalog:
    """Validate a catalog object (already strictly parsed). Never repairs."""
    if not isinstance(value, dict) or set(value) != {"version", "object_types", "relation_types"}:
        raise _fail("$", "catalog must have exactly version, object_types, relation_types")
    try:
        canonical.canonical_bytes(value, CATALOG_LIMITS)
    except PrimsError:
        raise _fail("$", "catalog is not canonical-serializable within bounds") from None
    if not is_catalog_version(value["version"]):
        raise _fail("version", "invalid catalog version")
    objs, rels = value["object_types"], value["relation_types"]
    if not isinstance(objs, dict) or not objs or not isinstance(rels, dict):
        raise _fail("object_types", "object_types must be a non-empty object")
    object_types = {}
    for key, spec in objs.items():
        path = f"object_types.{key}"
        if not is_key(key):
            raise _fail(path, "invalid type key")
        if not isinstance(spec, dict) or set(spec) != {"kind", "type_version", "attributes"}:
            raise _fail(path, "type needs exactly kind, type_version, attributes")
        wire_kind = spec["kind"]
        kind = KIND_ALIASES.get(wire_kind, wire_kind)
        if kind not in schema.KINDS:
            raise _fail(path + ".kind", "unsupported kind")
        tv = spec["type_version"]
        if isinstance(tv, bool) or not isinstance(tv, int) or tv < 1:
            raise _fail(path + ".type_version", "type_version must be an integer >= 1")
        attrs = spec["attributes"]
        if not isinstance(attrs, dict):
            raise _fail(path + ".attributes", "attributes must be an object")
        for name, aspec in attrs.items():
            if not is_key(name):
                raise _fail(f"{path}.attributes.{name}", "invalid attribute name")
            try:
                k = values.attribute_kind(aspec)
            except PrimsError:
                raise _fail(f"{path}.attributes.{name}", "unsupported attribute kind") from None
            if k == "enum":
                items = aspec["enum"]
                # Shape first: set() of non-key items would raise an untyped TypeError (CAN-05).
                if not isinstance(items, list) or not items or not all(is_key(i) for i in items) \
                        or len(set(items)) != len(items):
                    raise _fail(f"{path}.attributes.{name}", "enum must list distinct keys")
        object_types[key] = ObjectType(key, wire_kind, kind, tv, attrs)
    relation_types = {}
    for key, spec in rels.items():
        path = f"relation_types.{key}"
        if not is_key(key):
            raise _fail(path, "invalid relation type key")
        if not isinstance(spec, dict) or set(spec) != {"subject", "object", "qualifiers"}:
            raise _fail(path, "relation type needs exactly subject, object, qualifiers")
        for end in ("subject", "object"):
            items = spec[end]
            if not isinstance(items, list) or not items or not all(is_key(i) for i in items) \
                    or len(set(items)) != len(items):
                raise _fail(f"{path}.{end}", "must list distinct type keys")
            for item in items:
                if item not in object_types:
                    raise _fail(f"{path}.{end}", "references a type outside the catalog")
        quals = spec["qualifiers"]
        if not isinstance(quals, dict):
            raise _fail(path + ".qualifiers", "qualifiers must be an object")
        for qname, qvals in quals.items():
            if not is_key(qname) or not isinstance(qvals, list) or not qvals or not all(is_key(v) for v in qvals) \
                    or len(set(qvals)) != len(qvals):
                raise _fail(f"{path}.qualifiers.{qname}", "qualifier must list distinct keys")
        if QUALIFIER_EVIDENCE_STATUS in quals and not set(quals[QUALIFIER_EVIDENCE_STATUS]) <= values.EVIDENCE_STATUSES:
            raise _fail(f"{path}.qualifiers.evidence_status", "unknown evidence status")
        relation_types[key] = RelationType(key, tuple(spec["subject"]), tuple(spec["object"]), quals)
    return Catalog(value["version"], canonical.digest("prims.catalog/1", value), object_types, relation_types, value)


def install(ctx, catalog: Catalog) -> dict:
    """Write a parsed catalog inside a ``catalog_load`` operation transaction."""
    x = ctx.x
    existing = x("SELECT catalog_digest FROM catalog_version WHERE catalog_version = ?", catalog.version).fetchone()
    if existing is not None:
        raise PrimsError("CAT_DEFINITION_CONFLICT", "the catalog version is already installed", field="version")
    for t in catalog.object_types.values():
        schema_text = canonical.canonical_text(dict(t.attributes))
        row = x("SELECT kind, field_schema FROM type_def WHERE type_key = ? AND type_version = ?", t.key,
                t.type_version).fetchone()
        if row is None:
            x("INSERT INTO type_def VALUES (?,?,NULL,?,?,'{}',?)", t.key, t.type_version, t.kind, schema_text, ctx.seq)
        elif row != (t.kind, schema_text):
            raise PrimsError("CAT_DEFINITION_CONFLICT", "a type version is already defined differently", field="type")
    rel_versions = {}
    for r in catalog.relation_types.values():
        definition = (canonical.canonical_text(list(r.subject)), canonical.canonical_text(list(r.object)),
                      canonical.canonical_text(list(DEFAULT_REF_MODES)), canonical.canonical_text(dict(r.qualifiers)))
        found = None
        for version, *stored in x("SELECT rel_version, subject_types, object_types, allowed_ref_modes, qualifier_schema "
                                  "FROM relation_type_def WHERE rel_type = ? ORDER BY rel_version", r.key):
            if tuple(stored) == definition:
                found = version
        if found is None:
            found = (x("SELECT ifnull(max(rel_version), 0) FROM relation_type_def WHERE rel_type = ?",
                       r.key).fetchone()[0]) + 1
            x("INSERT INTO relation_type_def VALUES (?,?,?,?,?,?,NULL,0,?)", r.key, found, *definition, ctx.seq)
        rel_versions[r.key] = found
    x("INSERT INTO catalog_version VALUES (?,?,?,'active',?,?,?)", catalog.version,
      canonical.canonical_text(dict(catalog.canonical_value)), catalog.digest, ctx.operation_pk, ctx.seq, ctx.seq)
    for t in sorted(catalog.object_types.values(), key=lambda t: t.key):
        x("INSERT INTO catalog_object_type VALUES (?,?,?,?)", catalog.version, t.key, t.type_version, ctx.seq)
    for key in sorted(rel_versions):
        x("INSERT INTO catalog_relation_type VALUES (?,?,?,?)", catalog.version, key, rel_versions[key], ctx.seq)
    return {"catalog_version": catalog.version, "catalog_digest": catalog.digest,
            "object_types": len(catalog.object_types), "relation_types": len(catalog.relation_types)}


def load(conn: sqlite3.Connection, version: Any) -> Catalog:
    """Load an installed catalog and verify its digest against its canonical bytes."""
    if not is_catalog_version(version):
        raise PrimsError("CAT_NOT_MEMBER", "unknown catalog version", field="catalog_version")
    row = conn.execute("SELECT catalog_canonical, catalog_digest FROM catalog_version WHERE catalog_version = ?",
                       (version,)).fetchone()
    if row is None:
        raise PrimsError("CAT_NOT_MEMBER", "unknown catalog version", field="catalog_version")
    value = canonical.loads_canonical(row[0].encode("utf-8"), CATALOG_LIMITS)
    catalog = parse_catalog(value)
    if catalog.digest != row[1]:
        raise PrimsError("CAT_DIGEST_MISMATCH", "stored catalog bytes do not match their digest")
    return catalog


def active_versions(conn: sqlite3.Connection) -> list[str]:
    return [v for (v,) in conn.execute("SELECT catalog_version FROM catalog_version WHERE status = 'active' "
                                       "ORDER BY created_seq")]


def validate_attributes(object_type: ObjectType, attributes: Any, path: str = "attributes") -> dict:
    """Validate typed attributes for ``object_type`` (absent attributes stay absent; Unknown is explicit)."""
    if not isinstance(attributes, dict):
        raise PrimsError("MAN_INVALID", "attributes must be an object", path=path)
    out = {}
    for name, value in attributes.items():
        if name not in object_type.attributes:
            raise PrimsError("CAT_NOT_MEMBER", "attribute is not defined for this type", path=f"{path}.{name}")
        out[name] = values.validate_attribute(object_type.attributes[name], value, f"{path}.{name}")
    return out
