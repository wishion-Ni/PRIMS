"""WP01 manual records (PT-T, EV-T), catalog engine, query/projection/search, candidates,
facade stubs and the developer CLI -- service-level tests on synthetic DEV stores.

Contract sources (asserted, not merely the current implementation):

- DS-12 §5 (catalog, membership, records, immutable revisions, pointer rules), §6.2/§6.3
  (manual field evidence, actor slots, identifier claims), §12 (per-domain FTS projection,
  bounded search, candidate order/coverage), §18 PT-T and EV-T;
- DS-10 §2.2 (catalog profile and digest), §2.3/§2.3.1 (typed values, Unknown, Unknowns,
  FieldEvidence), §3.3 (limits: candidate page default 20 / maximum 50);
- DS-09 I-S05 (manual structured entry uses the same domain validation), §9 (stream page 50/200);
- the facade (``prims.service.facade``) and CLI (``prims.cli.main``) documented contracts.

Synthetic data only. Every store, request file and journal lives in a case directory under
the external lab root (``PRIMS_LAB_ROOT``); nothing is written into the repository.
"""

from __future__ import annotations

import copy
import inspect
import json
import sqlite3
import unittest
from contextlib import ExitStack
from pathlib import Path

from prims.catalog import engine as catalog_engine
from prims.core import canonical
from prims.core.errors import NotImplementedYet, PrimsError
from prims.service import capture as capture_service
from prims.service import facade as facade_module
from prims.service.facade import PrimsFacade
from prims.service.records import alias_key
from tests.support.storekit import session
from tests.support import PRODUCT_ROOT, lab_root, load_fixture, manifest, owner_of
from tests.support.storekit import synthetic_store

DS10_VERSION = "prims.catalog/1"
RICH_VERSION = "prims.catalog/wp01-rich-1"
DENY = "AUTH_NOT_FOUND_OR_DENIED"
MISSING_RECORD = "rec_" + "0" * 32

#: A synthetic catalog that declares every WP01 attribute kind (DS-10 §2.3.1).
RICH_CATALOG = {
    "version": RICH_VERSION,
    "object_types": {
        "lab_run": {
            "kind": "attempt",
            "type_version": 1,
            "attributes": {
                "note": "text",
                "attempt_count": "integer",
                "occurred": "time",
                "thickness": "quantity",
                "phase": {"enum": ["alpha", "beta"]},
                "operator": "actor",
            },
        },
        "film_sample": {
            "kind": "specimen",
            "type_version": 1,
            "attributes": {"material": "text", "note": "text"},
        },
    },
    "relation_types": {
        "run_of_sample": {
            "subject": ["lab_run"],
            "object": ["film_sample"],
            "qualifiers": {"role": ["specimen"], "evidence_status": ["stated", "inferred", "pending"]},
        },
    },
}

QTY = {"definition": {"id": "prims.qty.thickness", "version": 1}, "value": "120.0", "unit": "nm",
       "original_literal": "120.0 nm", "uncertainty": {"kind": "reported", "value": "5", "literal": "± 5 nm"},
       "reported_precision": "0.1 nm", "status": "known"}
TIME_INTERVAL = {"kind": "interval", "status": "reported",
                 "start": {"kind": "instant", "value": "2026-01-05T11:00", "timezone": "+08:00",
                           "precision": "minute", "literal": "11:00"},
                 "end": {"unknown": True, "reason": "end time not recorded"}}
TIME_RELATIVE = {"kind": "relative", "literal": "昨天", "timezone": "unknown", "status": "reported"}


def typed_attributes(actor_id: str) -> dict:
    return {"note": "第二次信号异常，可能是表面污染。", "attempt_count": 3, "occurred": copy.deepcopy(TIME_INTERVAL),
            "thickness": copy.deepcopy(QTY), "phase": "beta", "operator": {"actor_id": actor_id}}


def install_rich(kit, op_id: str = "catalog-rich") -> dict:
    return kit.facade.install_catalog({"operation_id": op_id, "actor": kit.actor, "domain_id": kit.domain,
                                       "catalog": copy.deepcopy(RICH_CATALOG)})


def manifest_catalog_digest() -> str:
    return next(d["expected"] for d in manifest()["ds10_digests"] if d["id"] == "catalog")


COUNTED = ("record", "record_revision", "source_capture", "field_evidence", "actor_slot", "record_alias",
           "identifier_claim", "operation", "receipt", "projection_marker", "catalog_version", "type_def",
           "catalog_object_type", "catalog_relation_type", "relation_type_def", "commit_log")


class StoreCase(unittest.TestCase):
    """One fresh DEV store per test (DS-10 catalog and the rich catalog installed)."""

    label = "rec"
    rich = True

    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.kit = stack.enter_context(synthetic_store(self.label, catalog=True))
        if self.rich:
            install_rich(self.kit)

    # -- helpers ---------------------------------------------------------------
    @property
    def f(self) -> PrimsFacade:
        return self.kit.facade

    @property
    def conn(self) -> sqlite3.Connection:
        return session(self.kit.facade.store).conn

    def seq(self) -> int:
        return self.conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]

    def counts(self) -> dict:
        return {t: self.conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in COUNTED}

    def refused(self, code, fn, *args, **kwargs) -> PrimsError:
        """``fn`` raises ``code`` (or one of a set) and writes nothing."""
        before = self.counts()
        with self.assertRaises(PrimsError) as cm:
            fn(*args, **kwargs)
        codes = {code} if isinstance(code, str) else set(code)
        self.assertIn(cm.exception.code, codes, cm.exception.as_dict())
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.counts(), before)
        return cm.exception

    def run_request(self, op_id: str, **over) -> dict:
        req = {"operation_id": op_id, "actor": self.kit.actor, "domain_id": self.kit.domain,
               "catalog_version": RICH_VERSION, "type": "lab_run", "label": "Synthetic run 1",
               "attributes": typed_attributes(self.kit.actor)}
        req.update(over)
        return req

    def sample_request(self, op_id: str, label: str, **over) -> dict:
        req = {"operation_id": op_id, "actor": self.kit.actor, "domain_id": self.kit.domain,
               "catalog_version": RICH_VERSION, "type": "film_sample", "label": label,
               "attributes": {"material": "Ga2O3"}}
        req.update(over)
        return req

    def create(self, request: dict) -> dict:
        return self.f.create_record(request)["receipt"]

    def revise(self, op_id: str, record_id: str, base: int, label: str, attributes: dict, **over) -> dict:
        req = {"operation_id": op_id, "actor": self.kit.actor, "domain_id": self.kit.domain, "record_id": record_id,
               "base_revision": base, "reason": "synthetic correction", "label": label, "attributes": attributes}
        req.update(over)
        return self.f.revise_record(req)["receipt"]

    def get(self, record_id: str, revision: int | None = None, **kw) -> dict:
        args = {"actor": self.kit.actor, "domain_id": self.kit.domain, "record_id": record_id, "revision": revision}
        args.update(kw)
        return self.f.get_record(**args)

    def capture(self, op_id: str, text: str, **over) -> dict:
        return self.f.capture_source(self.kit.capture_request(op_id, text=text, **over))["receipt"]

    def assert_pt_t(self) -> None:
        """PT-T: every record pointer equals its newest revision; revision chain contiguous."""
        bad = self.conn.execute(
            "SELECT r.record_id FROM record r WHERE r.current_revision IS NOT "
            "(SELECT max(revision) FROM record_revision v WHERE v.record_id = r.record_id) OR "
            "(SELECT count(*) FROM record_revision v WHERE v.record_id = r.record_id) <> r.current_revision"
        ).fetchall()
        self.assertEqual(bad, [])
        chain = self.conn.execute(
            "SELECT record_id, revision FROM record_revision WHERE (revision = 1 AND base_revision IS NOT NULL) OR "
            "(revision > 1 AND base_revision IS NOT revision - 1)").fetchall()
        self.assertEqual(chain, [])

    def assert_ev_t(self) -> None:
        """EV-T: every evidence / actor-slot / operation-anchor row resolves to exactly one existing
        target revision in its own domain, and manual evidence links to a manual_entry source."""
        q = self.conn.execute
        self.assertEqual(q(
            "SELECT e.evidence_id FROM field_evidence e WHERE e.target_kind = 'record' AND "
            "(SELECT count(*) FROM record_revision v WHERE v.record_id = e.record_id AND "
            "v.revision = e.record_revision AND v.domain_id = e.domain_id) <> 1").fetchall(), [])
        self.assertEqual(q(
            "SELECT e.evidence_id FROM field_evidence e WHERE (SELECT count(*) FROM source_capture s WHERE "
            "s.source_id = e.source_id AND s.revision = e.source_revision AND s.domain_id = e.domain_id) <> 1"
        ).fetchall(), [])
        self.assertEqual(q(
            "SELECT e.evidence_id FROM field_evidence e JOIN source_capture s ON s.source_id = e.source_id AND "
            "s.revision = e.source_revision WHERE e.evidence_origin = 'manual_entry' AND (s.channel <> "
            "'manual_entry' OR e.basis IS NOT NULL OR e.anchor_start IS NOT NULL OR e.anchor_quote IS NOT NULL)"
        ).fetchall(), [])
        self.assertEqual(q(
            "SELECT a.record_id FROM actor_slot a WHERE (SELECT count(*) FROM record_revision v WHERE "
            "v.record_id = a.record_id AND v.revision = a.record_revision AND v.domain_id = a.domain_id) <> 1 OR "
            "(a.evidence_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM field_evidence e WHERE "
            "e.evidence_id = a.evidence_id AND e.record_id = a.record_id AND e.record_revision = a.record_revision "
            "AND e.path = a.path AND e.domain_id = a.domain_id))").fetchall(), [])
        self.assertEqual(q(
            "SELECT o.anchor_row_id FROM operation_anchor o WHERE o.target_kind = 'record' AND "
            "(SELECT count(*) FROM record_revision v WHERE v.record_id = o.record_id AND "
            "v.revision = o.record_revision AND v.domain_id = o.domain_id) <> 1").fetchall(), [])


# ---------------------------------------------------------------------------
# Catalog engine (DS-12 §5; DS-10 §2.2)


def _mutate(fn):
    def build(n):
        c = copy.deepcopy(RICH_CATALOG)
        c["version"] = f"prims.catalog/bad-{n}"
        fn(c)
        return c
    return build


def _set(path, value):
    def fn(c):
        node = c
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return fn


def _delete(path):
    def fn(c):
        node = c
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
    return fn


INVALID_CATALOGS = {
    "extra_top_level_key": _mutate(_set(("extra",), {})),
    "missing_relation_types": _mutate(_delete(("relation_types",))),
    "version_free_text": _mutate(_set(("version",), "Catalog V1")),
    "version_not_string": _mutate(_set(("version",), 1)),
    "object_types_empty": _mutate(_set(("object_types",), {})),
    "object_types_list": _mutate(_set(("object_types",), [])),
    "type_key_invalid": _mutate(lambda c: c["object_types"].__setitem__("Lab-Run", c["object_types"]["lab_run"])),
    "type_extra_key": _mutate(_set(("object_types", "film_sample", "label"), "x")),
    "type_missing_version": _mutate(_delete(("object_types", "film_sample", "type_version"))),
    "bad_kind": _mutate(_set(("object_types", "film_sample", "kind"), "spaceship")),
    "kind_case_variant": _mutate(_set(("object_types", "film_sample", "kind"), "Specimen")),
    "type_version_zero": _mutate(_set(("object_types", "film_sample", "type_version"), 0)),
    "type_version_bool": _mutate(_set(("object_types", "film_sample", "type_version"), True)),
    "type_version_string": _mutate(_set(("object_types", "film_sample", "type_version"), "1")),
    "type_version_float": _mutate(_set(("object_types", "film_sample", "type_version"), 1.0)),
    "attributes_list": _mutate(_set(("object_types", "film_sample", "attributes"), ["material"])),
    "attribute_name_invalid": _mutate(_set(("object_types", "film_sample", "attributes", "Note"), "text")),
    "attribute_kind_float": _mutate(_set(("object_types", "film_sample", "attributes", "mass"), "float")),
    "attribute_kind_ref": _mutate(_set(("object_types", "film_sample", "attributes", "parent"), "ref")),
    "enum_empty": _mutate(_set(("object_types", "lab_run", "attributes", "phase"), {"enum": []})),
    "enum_duplicate": _mutate(_set(("object_types", "lab_run", "attributes", "phase"), {"enum": ["a", "a"]})),
    "enum_not_keys": _mutate(_set(("object_types", "lab_run", "attributes", "phase"), {"enum": ["Alpha"]})),
    "enum_not_list": _mutate(_set(("object_types", "lab_run", "attributes", "phase"), {"enum": "alpha"})),
    "enum_extra_key": _mutate(_set(("object_types", "lab_run", "attributes", "phase"),
                                   {"enum": ["alpha"], "default": "alpha"})),
    "relation_missing_qualifiers": _mutate(_delete(("relation_types", "run_of_sample", "qualifiers"))),
    "relation_unknown_subject_type": _mutate(_set(("relation_types", "run_of_sample", "subject"), ["ghost_type"])),
    "relation_unknown_object_type": _mutate(_set(("relation_types", "run_of_sample", "object"), ["ghost_type"])),
    "relation_empty_subject": _mutate(_set(("relation_types", "run_of_sample", "subject"), [])),
    "relation_duplicate_subject": _mutate(_set(("relation_types", "run_of_sample", "subject"),
                                               ["lab_run", "lab_run"])),
    "relation_key_invalid": _mutate(lambda c: c["relation_types"].__setitem__(
        "Run-Of", c["relation_types"]["run_of_sample"])),
    "qualifier_not_list": _mutate(_set(("relation_types", "run_of_sample", "qualifiers", "role"), "specimen")),
    "qualifier_empty": _mutate(_set(("relation_types", "run_of_sample", "qualifiers", "role"), [])),
    "unknown_evidence_status": _mutate(_set(("relation_types", "run_of_sample", "qualifiers", "evidence_status"),
                                            ["stated", "proven"])),
    "catalog_not_object": lambda n: [copy.deepcopy(RICH_CATALOG)],
}


class CatalogEngineTests(StoreCase):
    label = "catalog"
    rich = False

    def install(self, op_id: str, catalog) -> dict:
        return self.f.install_catalog({"operation_id": op_id, "actor": self.kit.actor, "domain_id": self.kit.domain,
                                       "catalog": catalog})

    def test_ds10_catalog_digest_equals_manifest_and_round_trips(self) -> None:
        expected = manifest_catalog_digest()
        fixture = load_fixture("ds10/catalog.json")
        self.assertEqual(catalog_engine.parse_catalog(fixture).digest, expected)
        view = self.f.get_catalog(actor=self.kit.actor, domain_id=self.kit.domain, catalog_version=DS10_VERSION)
        self.assertEqual(view["catalog_digest"], expected)
        self.assertEqual(view["catalog_version"], DS10_VERSION)
        self.assertEqual(view["catalog"], fixture)
        row = self.conn.execute("SELECT catalog_canonical, catalog_digest, status FROM catalog_version WHERE "
                                "catalog_version = ?", (DS10_VERSION,)).fetchone()
        self.assertEqual(row[0], canonical.canonical_text(fixture))
        self.assertEqual(row[1:], (expected, "active"))
        self.assertEqual(canonical.digest("prims.catalog/1", canonical.strict_loads(row[0].encode("utf-8"))),
                         expected)
        # Membership equals the catalog's object and relation types exactly.
        members = {k for (k,) in self.conn.execute("SELECT type_key FROM catalog_object_type WHERE catalog_version = ?",
                                                   (DS10_VERSION,))}
        self.assertEqual(members, set(fixture["object_types"]))
        rels = {k for (k,) in self.conn.execute("SELECT rel_type FROM catalog_relation_type WHERE catalog_version = ?",
                                                (DS10_VERSION,))}
        self.assertEqual(rels, set(fixture["relation_types"]))
        # Replaying the kit's install (same operation id, same catalog) returns the same digest.
        again = self.kit.install_catalog()
        self.assertTrue(again["replayed"])
        self.assertEqual(again["receipt"]["catalog_digest"], expected)

    def test_wire_kinds_map_through_the_catalog(self) -> None:
        for op, type_key, kind in (("k1", "specimen", "specimen"), ("k2", "instrument", "instrument"),
                                   ("k3", "measurement_event", "event"), ("k4", "configuration_change", "event")):
            rec = self.create({"operation_id": op, "actor": self.kit.actor, "domain_id": self.kit.domain,
                               "catalog_version": DS10_VERSION, "type": type_key, "label": f"synthetic {type_key}",
                               "attributes": {}})
            view = self.get(rec["record_id"])
            self.assertEqual((view["type"], view["kind"], view["type_version"], view["catalog_version"]),
                             (type_key, kind, 1, DS10_VERSION))

    def test_invalid_catalogs_are_cat_invalid_and_write_nothing(self) -> None:
        for n, (name, build) in enumerate(sorted(INVALID_CATALOGS.items())):
            with self.subTest(case=name):
                self.refused("CAT_INVALID", self.install, f"bad-cat-{n}", build(n))
        self.assertEqual([v for (v,) in self.conn.execute("SELECT catalog_version FROM catalog_version")],
                         [DS10_VERSION])

    def test_duplicate_catalog_version_is_definition_conflict(self) -> None:
        install_rich(self.kit)
        self.refused("CAT_DEFINITION_CONFLICT", self.install, "rich-again", copy.deepcopy(RICH_CATALOG))
        changed = copy.deepcopy(RICH_CATALOG)
        changed["object_types"]["film_sample"]["attributes"]["batch"] = "text"
        err = self.refused("CAT_DEFINITION_CONFLICT", self.install, "rich-changed", changed)
        self.assertEqual(err.outcome, "conflict")

    def test_same_type_version_redefined_differently_is_definition_conflict(self) -> None:
        ds10 = load_fixture("ds10/catalog.json")
        attrs_changed = copy.deepcopy(ds10)
        attrs_changed["version"] = "prims.catalog/ds10-attrs"
        attrs_changed["object_types"]["specimen"]["attributes"] = {"material": "text"}
        self.refused("CAT_DEFINITION_CONFLICT", self.install, "redef-attrs", attrs_changed)
        kind_changed = copy.deepcopy(ds10)
        kind_changed["version"] = "prims.catalog/ds10-kind"
        kind_changed["object_types"]["specimen"]["kind"] = "material"
        self.refused("CAT_DEFINITION_CONFLICT", self.install, "redef-kind", kind_changed)
        attr_kind_changed = copy.deepcopy(ds10)
        attr_kind_changed["version"] = "prims.catalog/ds10-attr-kind"
        attr_kind_changed["object_types"]["measurement_event"]["attributes"]["attempt_count"] = "text"
        self.refused("CAT_DEFINITION_CONFLICT", self.install, "redef-attr-kind", attr_kind_changed)

    def test_identical_definitions_are_reused_and_new_type_versions_coexist(self) -> None:
        ds10 = load_fixture("ds10/catalog.json")
        same = copy.deepcopy(ds10)
        same["version"] = "prims.catalog/ds10-copy"
        receipt = self.install("ds10-copy", same)["receipt"]
        self.assertEqual(receipt["catalog_version"], "prims.catalog/ds10-copy")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM type_def WHERE type_key = 'specimen'").fetchone()[0], 1)
        v2 = copy.deepcopy(ds10)
        v2["version"] = "prims.catalog/ds10-v2"
        v2["object_types"]["specimen"] = {"kind": "specimen", "type_version": 2,
                                          "attributes": {"material": "text", "note": "text", "batch": "text"}}
        self.install("ds10-v2", v2)
        rows = self.conn.execute("SELECT type_version FROM type_def WHERE type_key = 'specimen' ORDER BY 1").fetchall()
        self.assertEqual(rows, [(1,), (2,)])
        rec = self.create({"operation_id": "v2-rec", "actor": self.kit.actor, "domain_id": self.kit.domain,
                           "catalog_version": "prims.catalog/ds10-v2", "type": "specimen", "label": "v2 specimen",
                           "attributes": {"batch": "B-7"}})
        self.assertEqual(self.get(rec["record_id"])["type_version"], 2)
        # The batch attribute does not exist under the original catalog.
        self.refused("CAT_NOT_MEMBER", self.f.create_record, {
            "operation_id": "v1-batch", "actor": self.kit.actor, "domain_id": self.kit.domain,
            "catalog_version": DS10_VERSION, "type": "specimen", "label": "v1", "attributes": {"batch": "B-7"}})

    def test_install_replay_and_operation_conflict(self) -> None:
        first = install_rich(self.kit, "rich-op")
        self.assertFalse(first["replayed"])
        self.assertEqual(first["receipt"]["catalog_digest"], canonical.digest("prims.catalog/1", RICH_CATALOG))
        before = self.counts()
        again = install_rich(self.kit, "rich-op")
        self.assertTrue(again["replayed"])
        self.assertEqual(canonical.canonical_text(again["receipt"]), canonical.canonical_text(first["receipt"]))
        self.assertEqual(self.counts(), before)
        other = copy.deepcopy(RICH_CATALOG)
        other["version"] = "prims.catalog/wp01-rich-2"
        err = self.refused({"OP_CONFLICT", "CAT_DEFINITION_CONFLICT"}, self.install, "rich-op", other)
        self.assertEqual(err.outcome, "conflict")

    def test_get_catalog_unknown_version_and_denial(self) -> None:
        for version in ("prims.catalog/none", "not a catalog version", 7):
            with self.subTest(version=version):
                with self.assertRaises(PrimsError) as cm:
                    self.f.get_catalog(actor=self.kit.actor, domain_id=self.kit.domain, catalog_version=version)
                self.assertEqual(cm.exception.code, "CAT_NOT_MEMBER")
        with self.assertRaises(PrimsError) as cm:
            self.f.get_catalog(actor="actor_" + "1" * 32, domain_id=self.kit.domain, catalog_version=DS10_VERSION)
        self.assertEqual(cm.exception.code, DENY)

    def test_unknown_type_or_catalog_version_is_not_member(self) -> None:
        base = {"operation_id": "nm", "actor": self.kit.actor, "domain_id": self.kit.domain,
                "catalog_version": DS10_VERSION, "type": "specimen", "label": "x", "attributes": {}}
        install_rich(self.kit)
        for name, over in (("unknown_type", {"type": "ghost_type"}), ("type_not_string", {"type": 7}),
                           ("unknown_version", {"catalog_version": "prims.catalog/none"}),
                           ("malformed_version", {"catalog_version": "no version"}),
                           ("type_of_other_catalog", {"type": "lab_run"}),
                           ("other_catalog_lacks_type", {"catalog_version": RICH_VERSION})):
            with self.subTest(case=name):
                err = self.refused("CAT_NOT_MEMBER", self.f.create_record, dict(base, **over))
                self.assertEqual(err.outcome, "rejected")


# ---------------------------------------------------------------------------
# Manual create: typed attributes and rejection (DS-09 I-S05; DS-10 §2.3.1; DS-12 §5)


INVALID_VALUES = [
    # (case, attribute, value, accepted codes)
    ("integer_bool", "attempt_count", True, {"VAL_INVALID"}),
    ("integer_string", "attempt_count", "3", {"VAL_INVALID"}),
    ("integer_float", "attempt_count", 3.0, {"VAL_INVALID", "CANON_FLOAT_FORBIDDEN"}),
    ("integer_out_of_range", "attempt_count", 2 ** 53 + 1, {"VAL_INVALID", "CANON_INT_RANGE"}),
    ("text_empty", "note", "", {"VAL_INVALID"}),
    ("text_nul", "note", "a\x00b", {"VAL_INVALID"}),
    ("text_not_string", "note", 5, {"VAL_INVALID"}),
    ("text_lone_surrogate", "note", "a\ud800b", {"VAL_INVALID", "CANON_SURROGATE"}),
    ("text_too_long", "note", "x" * 4001, {"VAL_INVALID"}),
    ("time_not_object", "occurred", "2026-01-05", {"VAL_INVALID"}),
    ("time_bad_kind", "occurred", {"kind": "sometime"}, {"VAL_INVALID"}),
    ("time_instant_without_value", "occurred", {"kind": "instant"}, {"VAL_INVALID"}),
    ("time_named_zone_guess", "occurred", {"kind": "instant", "value": "2026-01-05T11:00",
                                           "timezone": "Asia/Shanghai"}, {"VAL_INVALID"}),
    ("time_relative_without_literal", "occurred", {"kind": "relative", "value": "2026-01-04"}, {"VAL_INVALID"}),
    ("time_relative_resolved_without_reference", "occurred", {"kind": "relative", "literal": "昨天",
                                                              "value": "2026-01-04"}, {"VAL_INVALID"}),
    ("time_interval_missing_end", "occurred", {"kind": "interval", "start": {"kind": "instant", "value": "x"}},
     {"VAL_INVALID"}),
    ("time_bad_precision", "occurred", {"kind": "instant", "value": "x", "precision": "fortnight"}, {"VAL_INVALID"}),
    ("time_unknown_with_value", "occurred", {"kind": "unknown", "value": "x"}, {"VAL_INVALID"}),
    ("time_extra_key", "occurred", {"kind": "instant", "value": "x", "guessed": True}, {"VAL_INVALID"}),
    ("qty_missing_uncertainty", "thickness", {k: v for k, v in QTY.items() if k != "uncertainty"},
     {"VAL_INVALID"}),
    ("qty_bad_decimal", "thickness", dict(QTY, value="1.2.3"), {"VAL_INVALID"}),
    ("qty_number_not_string", "thickness", dict(QTY, value=120), {"VAL_INVALID"}),
    ("qty_known_with_unknown_value", "thickness", dict(QTY, value={"unknown": True, "reason": "lost"}),
     {"VAL_INVALID"}),
    ("qty_bad_uncertainty_kind", "thickness", dict(QTY, uncertainty={"kind": "sigma"}), {"VAL_INVALID"}),
    ("qty_bad_definition", "thickness", dict(QTY, definition={"id": "Thickness", "version": 1}), {"VAL_INVALID"}),
    ("qty_default_unit_field", "thickness", dict(QTY, default_unit="nm"), {"VAL_INVALID"}),
    ("enum_not_declared", "phase", "gamma", {"VAL_INVALID"}),
    ("enum_case_variant", "phase", "Alpha", {"VAL_INVALID"}),
    ("enum_not_string", "phase", 1, {"VAL_INVALID"}),
    ("actor_free_text_id", "operator", {"actor_id": "Synthetic Person"}, {"VAL_INVALID"}),
    ("actor_bare_string", "operator", "actor_" + "2" * 32, {"VAL_INVALID"}),
    ("actor_wrong_shape", "operator", {"name": "Synthetic Person"}, {"VAL_INVALID"}),
    ("unknown_without_reason", "note", {"unknown": True}, {"VAL_INVALID"}),
    ("unknown_empty_reason", "note", {"unknown": True, "reason": ""}, {"VAL_INVALID"}),
    ("unknown_not_true", "note", {"unknown": False, "reason": "x"}, {"VAL_INVALID"}),
    ("unknown_extra_key", "note", {"unknown": True, "reason": "x", "id": "rec_x"}, {"VAL_INVALID"}),
    ("attribute_not_in_type", "ghost_attribute", "x", {"CAT_NOT_MEMBER"}),
]


class ManualCreateTests(StoreCase):
    label = "create"

    def test_create_with_every_typed_attribute_round_trips_exactly(self) -> None:
        request = self.run_request("typed-1", unknowns=[{"slot": "plan_ref", "reason": "plan not identified"}])
        result = self.f.create_record(request)
        self.assertFalse(result["replayed"])
        receipt = result["receipt"]
        self.assertEqual((receipt["revision"], receipt["catalog_version"], receipt["domain_id"]),
                         (1, RICH_VERSION, self.kit.domain))
        self.assertEqual(receipt["operation"], {"kind": "manual_create", "operation_id": "typed-1"})
        view = self.get(receipt["record_id"])
        self.assertEqual(view["attributes"], typed_attributes(self.kit.actor))
        self.assertEqual(view["unknowns"], [{"slot": "plan_ref", "reason": "plan not identified"}])
        self.assertEqual((view["record_id"], view["domain_id"], view["type"], view["kind"], view["type_version"],
                          view["catalog_version"], view["revision"], view["current_revision"], view["is_current"],
                          view["revision_kind"], view["origin"], view["status"], view["actor_id"],
                          view["revision_id"]),
                         (receipt["record_id"], self.kit.domain, "lab_run", "attempt", 1, RICH_VERSION, 1, 1, True,
                          "initial", "manual", "admitted", self.kit.actor, receipt["revision_id"]))
        self.assertNotIn("base_revision", view)
        self.assert_pt_t()
        self.assert_ev_t()

    def test_explicit_unknown_values_are_kept_not_defaulted(self) -> None:
        attrs = {"note": {"unknown": True, "reason": "not written down"},
                 "attempt_count": {"unknown": True, "reason": "count not recorded"},
                 "occurred": {"kind": "unknown", "literal": "某天", "status": "unknown"},
                 "thickness": {"definition": {"unknown": True, "reason": "quantity kind unclear"},
                               "value": {"unknown": True, "reason": "not measured"},
                               "unit": {"unknown": True, "reason": "unit not stated"},
                               "original_literal": "厚度未知", "uncertainty": {"kind": "unknown"},
                               "reported_precision": {"unknown": True, "reason": "precision not stated"},
                               "status": "unknown"},
                 "phase": {"unknown": True, "reason": "phase not determined"},
                 "operator": {"unknown": True, "reason": "operator not recorded"}}
        rec = self.create(self.run_request("unk-1", attributes=copy.deepcopy(attrs)))
        view = self.get(rec["record_id"])
        self.assertEqual(view["attributes"], attrs)
        # Missing stays missing: an omitted attribute is absent, never filled.
        rec2 = self.create(self.run_request("unk-2", attributes={"phase": "alpha"}))
        self.assertEqual(self.get(rec2["record_id"])["attributes"], {"phase": "alpha"})

    def test_text_and_literals_are_stored_exactly(self) -> None:
        label = "Ga₂O₃ film A é μ vs µ"
        note = "line one\r\nline two tail  "
        qty = dict(QTY, value="120.00", original_literal="120.00 nm", reported_precision="0.01 nm")
        rec = self.create(self.run_request("exact-1", label=label,
                                           attributes={"note": note, "thickness": qty,
                                                        "occurred": copy.deepcopy(TIME_RELATIVE)}))
        view = self.get(rec["record_id"])
        self.assertEqual(view["label"], label)
        self.assertEqual(view["attributes"]["note"], note)
        self.assertEqual(view["attributes"]["thickness"], qty)
        self.assertEqual(view["attributes"]["occurred"], TIME_RELATIVE)

    def test_invalid_values_rejected_without_writes(self) -> None:
        for n, (name, attr, value, codes) in enumerate(INVALID_VALUES):
            with self.subTest(case=name):
                attrs = typed_attributes(self.kit.actor)
                attrs[attr] = value
                err = self.refused(codes, self.f.create_record, self.run_request(f"bad-val-{n}", attributes=attrs))
                self.assertEqual(err.outcome, "rejected")
        self.assertEqual(self.counts()["record"], 0)

    def test_request_shape_rejections(self) -> None:
        base = self.run_request("shape-x")
        no_label = {k: v for k, v in base.items() if k != "label"}
        cases = [
            ("not_object", ["x"], {"MAN_INVALID"}),
            ("missing_label", no_label, {"MAN_INVALID"}),
            ("extra_field", dict(base, status="admitted"), {"MAN_INVALID"}),
            ("label_empty", dict(base, label=""), {"MAN_INVALID"}),
            ("label_not_string", dict(base, label=5), {"MAN_INVALID"}),
            ("label_nul", dict(base, label="a\x00b"), {"MAN_INVALID"}),
            ("label_too_long", dict(base, label="x" * 4001), {"MAN_INVALID"}),
            ("bad_operation_id", dict(base, operation_id="has spaces in it"), {"MAN_INVALID"}),
            ("attributes_list", dict(base, attributes=[]), {"MAN_INVALID"}),
            ("unknowns_not_list", dict(base, unknowns="plan_ref"), {"VAL_INVALID", "MAN_INVALID"}),
            ("unknowns_bad_slot", dict(base, unknowns=[{"slot": "Bad Slot", "reason": "r"}]),
             {"VAL_INVALID", "MAN_INVALID"}),
            ("unknowns_duplicate", dict(base, unknowns=[{"slot": "plan_ref", "reason": "a"},
                                                        {"slot": "plan_ref", "reason": "b"}]),
             {"VAL_INVALID", "MAN_INVALID"}),
            ("unknowns_carry_id", dict(base, unknowns=[{"slot": "plan_ref", "reason": "a",
                                                        "existing_id": MISSING_RECORD}]),
             {"VAL_INVALID", "MAN_INVALID"}),
            ("unknowns_empty_reason", dict(base, unknowns=[{"slot": "plan_ref", "reason": ""}]),
             {"VAL_INVALID", "MAN_INVALID"}),
            ("slot_valued_and_unknown", dict(base, unknowns=[{"slot": "note", "reason": "a"}]), {"MAN_INVALID"}),
        ]
        for name, request, codes in cases:
            with self.subTest(case=name):
                self.refused(codes, self.f.create_record, request)

    def test_rejections_never_echo_submitted_values(self) -> None:
        secret = "SYNTHETIC-SECRET-7f3a91"
        for n, (attr, value) in enumerate((("phase", secret), ("attempt_count", secret),
                                           ("operator", {"actor_id": secret}),
                                           ("occurred", {"kind": "instant", "value": "x", "timezone": secret}))):
            with self.subTest(attribute=attr):
                attrs = typed_attributes(self.kit.actor)
                attrs[attr] = value
                err = self.refused("VAL_INVALID", self.f.create_record,
                                   self.run_request(f"echo-{n}", attributes=attrs))
                self.assertNotIn(secret, json.dumps(err.as_dict(), ensure_ascii=False))
                self.assertNotIn(secret, str(err))
        ghost_actor = "actor_" + "9" * 32
        attrs = typed_attributes(ghost_actor)
        err = self.refused("MAN_INVALID", self.f.create_record, self.run_request("echo-actor", attributes=attrs))
        self.assertNotIn(ghost_actor, json.dumps(err.as_dict()))

    def test_create_replay_and_conflict(self) -> None:
        request = self.run_request("replay-1")
        first = self.f.create_record(copy.deepcopy(request))
        before = self.counts()
        again = self.f.create_record(copy.deepcopy(request))
        self.assertTrue(again["replayed"])
        self.assertEqual(canonical.canonical_text(again["receipt"]), canonical.canonical_text(first["receipt"]))
        self.assertEqual(self.counts(), before)
        op = self.f.get_operation(actor=self.kit.actor, domain_id=self.kit.domain, kind="manual_create",
                                  operation_id="replay-1")
        self.assertEqual(op["state"], "completed")
        self.assertEqual(op["receipt"], first["receipt"])
        err = self.refused("MAN_OPERATION_CONFLICT", self.f.create_record, dict(request, label="Changed label"))
        self.assertEqual(err.outcome, "conflict")

    def test_identical_payload_under_new_operation_id_is_a_new_record(self) -> None:
        a = self.create(self.run_request("same-a"))
        b = self.create(self.run_request("same-b"))
        self.assertNotEqual(a["record_id"], b["record_id"])
        self.assertNotEqual(a["source_id"], b["source_id"])
        self.assertEqual(self.counts()["record"], 2)

    def test_create_is_atomic_under_simulated_disk_full(self) -> None:
        big = "合成" * 1900
        request = self.sample_request("full-1", big, attributes={"material": big, "note": big},
                                      aliases=[f"alias {i} " + "x" * 380 for i in range(16)])
        before = self.counts()
        pages = self.conn.execute("PRAGMA page_count").fetchone()[0]
        self.conn.execute(f"PRAGMA max_page_count = {pages}")
        try:
            with self.assertRaises(PrimsError) as cm:
                self.f.create_record(copy.deepcopy(request))
        finally:
            self.conn.execute("PRAGMA max_page_count = 1073741823")
        self.assertIn(cm.exception.outcome, ("failed", "unknown"))
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.counts(), before)
        state = self.f.get_operation(actor=self.kit.actor, domain_id=self.kit.domain, kind="manual_create",
                                     operation_id="full-1")
        self.assertEqual(state, {"state": "not_found"})
        retried = self.f.create_record(copy.deepcopy(request))
        self.assertFalse(retried["replayed"])
        self.assertEqual(self.get(retried["receipt"]["record_id"])["label"], big)
        self.assert_pt_t()
        self.assert_ev_t()


# ---------------------------------------------------------------------------
# EV-T: manual field evidence (DS-12 §6.2 manual mapping; DS-10 §2.3.1)


class ManualEvidenceTests(StoreCase):
    label = "evidence"

    def test_every_entered_path_has_manual_evidence_linked_to_the_manual_source(self) -> None:
        rec = self.create(self.run_request("ev-1"))
        view = self.get(rec["record_id"])
        expected_paths = {"$assertion"} | {f"attributes.{n}" for n in typed_attributes(self.kit.actor)}
        self.assertEqual(set(view["evidence"]), expected_paths)
        for path, ev in view["evidence"].items():
            with self.subTest(path=path):
                self.assertEqual(ev["source"], {"source_id": rec["source_id"], "revision": 1})
                self.assertEqual(ev["evidence_origin"], "manual_entry")
                self.assertNotIn("basis", ev)
                self.assertNotIn("anchor", ev)
        rows = self.conn.execute(
            "SELECT path, target_kind, record_id, record_revision, domain_id, basis, anchor_start, anchor_quote, "
            "anchor_digest, source_id, source_revision FROM field_evidence WHERE record_id = ?",
            (rec["record_id"],)).fetchall()
        self.assertEqual({r[0] for r in rows}, expected_paths)
        self.assertEqual(len(rows), len(expected_paths))  # exactly one row per path
        for r in rows:
            self.assertEqual(r[1:], ("record", rec["record_id"], 1, self.kit.domain, None, None, None, None,
                                     rec["source_id"], 1))
        src = self.f.get_source(actor=self.kit.actor, domain_id=self.kit.domain, source_id=rec["source_id"])
        self.assertEqual((src["channel"], src["submission_mode"], src["revision"]),
                         ("manual_entry", "manual_structured", 1))
        self.assert_ev_t()

    def test_manual_source_text_is_the_canonical_json_of_the_entry(self) -> None:
        unknowns = [{"slot": "plan_ref", "reason": "plan not identified"}]
        request = self.run_request("ev-text", unknowns=unknowns)
        rec = self.create(copy.deepcopy(request))
        src = self.f.get_source(actor=self.kit.actor, domain_id=self.kit.domain, source_id=rec["source_id"])
        text = src["text"]
        entry = canonical.strict_loads(text.encode("utf-8"))
        self.assertEqual(canonical.canonical_text(entry), text)  # canonical bytes, exactly
        self.assertEqual(src["text_sha256"], canonical.text_sha256(text))
        self.assertEqual(entry["attributes"], request["attributes"])  # as entered (actor slot included)
        self.assertEqual((entry["label"], entry["type"], entry["unknowns"], entry["record_id"], entry["revision"],
                          entry["catalog_version"]),
                         (request["label"], "lab_run", unknowns, rec["record_id"], 1, RICH_VERSION))
        # A revision gets its own manual source holding that revision's entry.
        new_attrs = {"phase": "alpha", "operator": {"actor_id": self.kit.actor}}
        rev = self.revise("ev-text-2", rec["record_id"], 1, "Synthetic run 1 (corrected)", copy.deepcopy(new_attrs))
        self.assertNotEqual(rev["source_id"], rec["source_id"])
        src2 = self.f.get_source(actor=self.kit.actor, domain_id=self.kit.domain, source_id=rev["source_id"])
        entry2 = canonical.strict_loads(src2["text"].encode("utf-8"))
        self.assertEqual(canonical.canonical_text(entry2), src2["text"])
        self.assertEqual((entry2["attributes"], entry2["revision"], entry2["label"], entry2["reason"]),
                         (new_attrs, 2, "Synthetic run 1 (corrected)", "synthetic correction"))
        view2 = self.get(rec["record_id"])
        self.assertTrue(all(ev["source"] == {"source_id": rev["source_id"], "revision": 1}
                            for ev in view2["evidence"].values()))

    def test_declared_certainty_kept_and_defaults_only_when_not_stated(self) -> None:
        evidence = {
            "attributes.attempt_count": {"certainty": "contextual_resolution", "epistemic_status": "measured"},
            "attributes.phase": {"certainty": "inferred_interpretation", "derivation": "phase from colour",
                                 "epistemic_status": "inferred"},
            "attributes.note": {"epistemic_status": "estimated"},
            "attributes.thickness": {"certainty": "unknown", "reason": "operator unsure"},
            "$assertion": {"certainty": "explicit_statement", "epistemic_status": "reported"},
        }
        rec = self.create(self.run_request("ev-decl", evidence=copy.deepcopy(evidence)))
        ev = self.get(rec["record_id"])["evidence"]
        self.assertEqual((ev["attributes.attempt_count"]["certainty"], ev["attributes.attempt_count"]["epistemic_status"]),
                         ("contextual_resolution", "measured"))
        self.assertEqual((ev["attributes.phase"]["certainty"], ev["attributes.phase"]["epistemic_status"],
                          ev["attributes.phase"]["derivation"]),
                         ("inferred_interpretation", "inferred", "phase from colour"))
        self.assertEqual((ev["attributes.note"]["certainty"], ev["attributes.note"]["epistemic_status"]),
                         ("explicit_statement", "estimated"))
        self.assertEqual((ev["attributes.thickness"]["certainty"], ev["attributes.thickness"]["epistemic_status"],
                          ev["attributes.thickness"]["reason"]), ("unknown", "reported", "operator unsure"))
        for path in ("attributes.occurred", "attributes.operator"):
            self.assertEqual((ev[path]["certainty"], ev[path]["epistemic_status"]),
                             ("explicit_statement", "reported"))
            self.assertNotIn("derivation", ev[path])
            self.assertNotIn("reason", ev[path])

    def test_evidence_for_a_path_without_a_value_is_rejected(self) -> None:
        attrs = {"phase": "alpha"}
        for n, path in enumerate(("attributes.note", "attributes.ghost_attribute", "qualifiers.role", "phase",
                                  "attributes.")):
            with self.subTest(path=path):
                err = self.refused("MAN_INVALID", self.f.create_record, self.run_request(
                    f"ev-nopath-{n}", attributes=dict(attrs), evidence={path: {"certainty": "explicit_statement"}}))
                self.assertEqual(err.outcome, "rejected")

    def test_invalid_manual_evidence_is_rejected(self) -> None:
        cases = [
            ("bad_certainty", {"certainty": "certain"}, {"VAL_INVALID"}),
            ("bad_epistemic", {"epistemic_status": "believed"}, {"VAL_INVALID"}),
            ("fabricated_basis", {"basis": "source_anchor", "certainty": "explicit_statement"}, {"VAL_INVALID"}),
            ("fabricated_anchor", {"anchor": {"start": 0, "end": 1, "quote": "x"}}, {"VAL_INVALID"}),
            ("inferred_without_derivation", {"certainty": "inferred_interpretation"}, {"VAL_INVALID"}),
            ("empty_reason", {"reason": ""}, {"VAL_INVALID"}),
            ("not_object", "explicit", {"VAL_INVALID", "MAN_INVALID"}),
        ]
        for n, (name, ev, codes) in enumerate(cases):
            with self.subTest(case=name):
                self.refused(codes, self.f.create_record,
                             self.run_request(f"ev-bad-{n}", evidence={"attributes.phase": ev}))
        self.refused("MAN_INVALID", self.f.create_record, self.run_request("ev-bad-map", evidence=["x"]))

    def test_unknowns_entry_accepts_and_records_evidence_at_its_slot_path(self) -> None:
        # DS-10 §2.3.1: field evidence is keyed by attributes.<n>, unknowns.<slot> or $assertion and is
        # required for every unknowns entry; DS-09 I-S05: manual entry applies the same validation;
        # DS-12 §6.2 lists unknowns.<slot> as an evidence path.
        request = self.run_request("ev-unknowns", unknowns=[{"slot": "plan_ref", "reason": "plan not identified"}],
                                   evidence={"unknowns.plan_ref": {"certainty": "unknown",
                                                                   "epistemic_status": "unknown"}})
        rec = self.create(request)
        ev = self.get(rec["record_id"])["evidence"]
        self.assertIn("unknowns.plan_ref", ev)
        self.assertEqual((ev["unknowns.plan_ref"]["certainty"], ev["unknowns.plan_ref"]["epistemic_status"],
                          ev["unknowns.plan_ref"]["source"]),
                         ("unknown", "unknown", {"source_id": rec["source_id"], "revision": 1}))

    def test_ev_t_holds_after_mixed_writes(self) -> None:
        a = self.create(self.run_request("mix-1"))
        self.create(self.sample_request("mix-2", "Film S2", aliases=["S2"]))
        self.revise("mix-3", a["record_id"], 1, "Run corrected", {"operator": {"unknown": True, "reason": "unsure"}})
        self.capture("mix-cap", "synthetic quick note")
        self.revise("mix-4", a["record_id"], 2, "Run corrected again", typed_attributes(self.kit.actor))
        self.assert_ev_t()
        self.assert_pt_t()


# ---------------------------------------------------------------------------
# Actor slots (DS-12 §6.3)


class ActorSlotTests(StoreCase):
    label = "actors"

    def test_actor_slot_is_a_row_outside_attributes_and_merged_on_read(self) -> None:
        rec = self.create(self.run_request("slot-1"))
        stored = self.conn.execute("SELECT attributes FROM record_revision WHERE record_id = ?",
                                   (rec["record_id"],)).fetchone()[0]
        self.assertNotIn("operator", canonical.strict_loads(stored.encode("utf-8")))
        self.assertNotIn(self.kit.actor, stored)
        slot = self.conn.execute("SELECT path, actor_id, unknown_reason, evidence_id, domain_id FROM actor_slot "
                                 "WHERE record_id = ?", (rec["record_id"],)).fetchall()
        self.assertEqual(len(slot), 1)
        path, actor_id, reason, evidence_id, domain_id = slot[0]
        self.assertEqual((path, actor_id, reason, domain_id),
                         ("attributes.operator", self.kit.actor, None, self.kit.domain))
        ev = self.conn.execute("SELECT path, record_revision FROM field_evidence WHERE evidence_id = ?",
                               (evidence_id,)).fetchone()
        self.assertEqual(ev, ("attributes.operator", 1))
        self.assertEqual(self.get(rec["record_id"])["attributes"]["operator"], {"actor_id": self.kit.actor})

    def test_unknown_actor_slot_value_is_explicit(self) -> None:
        unknown = {"unknown": True, "reason": "operator not recorded"}
        rec = self.create(self.run_request("slot-unk", attributes={"operator": dict(unknown)}))
        row = self.conn.execute("SELECT actor_id, unknown_reason FROM actor_slot WHERE record_id = ?",
                                (rec["record_id"],)).fetchone()
        self.assertEqual(row, (None, "operator not recorded"))
        self.assertEqual(self.get(rec["record_id"])["attributes"], {"operator": unknown})

    def test_unresolved_actor_is_rejected(self) -> None:
        ghost = "actor_" + "3" * 32
        err = self.refused({"MAN_INVALID", "VAL_INVALID"}, self.f.create_record,
                           self.run_request("slot-ghost", attributes={"operator": {"actor_id": ghost}}))
        self.assertEqual(err.outcome, "rejected")
        rec = self.create(self.run_request("slot-ok"))
        self.refused({"MAN_INVALID", "VAL_INVALID"}, self.revise, "slot-ghost-rev", rec["record_id"], 1, "x",
                     {"operator": {"actor_id": ghost}})

    def test_new_actor_resolves_and_historical_slot_kept(self) -> None:
        colleague = self.f.create_actor({"operation_id": "actor-colleague", "actor": self.kit.actor,
                                         "domain_id": self.kit.domain, "actor_kind": "person",
                                         "display_label": "Synthetic Colleague"})["receipt"]["actor_id"]
        rec = self.create(self.run_request("slot-a"))
        self.revise("slot-b", rec["record_id"], 1, "Run by colleague", {"operator": {"actor_id": colleague}})
        self.assertEqual(self.get(rec["record_id"])["attributes"]["operator"], {"actor_id": colleague})
        self.assertEqual(self.get(rec["record_id"], 1)["attributes"]["operator"], {"actor_id": self.kit.actor})


# ---------------------------------------------------------------------------
# PT-T: revisions and the current pointer (DS-12 §5.2, §18)


class RevisionTests(StoreCase):
    label = "revise"

    def raw_revision_rows(self, record_id: str, revision: int) -> tuple:
        q = self.conn.execute
        return (q("SELECT * FROM record_revision WHERE record_id = ? AND revision = ?", (record_id, revision)).fetchall(),
                q("SELECT * FROM field_evidence WHERE record_id = ? AND record_revision = ? ORDER BY path",
                  (record_id, revision)).fetchall(),
                q("SELECT * FROM actor_slot WHERE record_id = ? AND record_revision = ? ORDER BY path",
                  (record_id, revision)).fetchall())

    def test_revise_advances_the_pointer_by_exactly_one(self) -> None:
        rec = self.create(self.run_request("pt-1"))
        rid = rec["record_id"]
        self.assert_pt_t()
        for base in (1, 2, 3):
            receipt = self.revise(f"pt-rev-{base}", rid, base, f"label r{base + 1}", {"attempt_count": base + 3})
            self.assertEqual((receipt["record_id"], receipt["revision"]), (rid, base + 1))
            pointer = self.conn.execute("SELECT current_revision FROM record WHERE record_id = ?", (rid,)).fetchone()[0]
            self.assertEqual(pointer, base + 1)
            self.assert_pt_t()
        view = self.get(rid)
        self.assertEqual((view["revision"], view["current_revision"], view["is_current"], view["revision_kind"],
                          view["base_revision"], view["reason"], view["label"], view["attributes"]),
                         (4, 4, True, "correction", 3, "synthetic correction", "label r4", {"attempt_count": 6}))
        # Full replacement: attributes not restated in the revision are absent from it.
        self.assertNotIn("note", view["attributes"])

    def test_historical_revision_is_exact_and_unchanged(self) -> None:
        rec = self.create(self.run_request("hist-1", aliases=["H-1"]))
        rid = rec["record_id"]
        before_view = self.get(rid)
        before_rows = self.raw_revision_rows(rid, 1)
        before_source = self.conn.execute("SELECT * FROM source_capture WHERE source_id = ?",
                                          (rec["source_id"],)).fetchall()
        self.revise("hist-2", rid, 1, "corrected label", {"phase": "alpha"})
        after_view = self.get(rid, 1)
        self.assertEqual(self.raw_revision_rows(rid, 1), before_rows)
        self.assertEqual(self.conn.execute("SELECT * FROM source_capture WHERE source_id = ?",
                                           (rec["source_id"],)).fetchall(), before_source)
        self.assertEqual((after_view["revision"], after_view["is_current"], after_view["current_revision"]),
                         (1, False, 2))
        for key in ("label", "attributes", "unknowns", "evidence", "revision_id", "catalog_version", "type_version",
                    "revision_kind", "recorded_utc", "actor_id"):
            self.assertEqual(after_view[key], before_view[key], key)
        current = self.get(rid)
        self.assertEqual((current["revision"], current["is_current"], current["label"], current["attributes"]),
                         (2, True, "corrected label", {"phase": "alpha"}))

    def test_stale_or_future_base_is_man_stale_base(self) -> None:
        rec = self.create(self.run_request("stale-1"))
        rid = rec["record_id"]
        self.revise("stale-2", rid, 1, "r2", {"phase": "alpha"})
        for n, base in enumerate((1, 3, 99)):
            with self.subTest(base=base):
                err = self.refused("MAN_STALE_BASE", self.revise, f"stale-x{n}", rid, base, "r?", {"phase": "beta"})
                self.assertEqual(err.outcome, "conflict")
        self.assertEqual(self.get(rid)["revision"], 2)
        self.assert_pt_t()

    def test_two_revisions_from_the_same_base_only_first_wins(self) -> None:
        rid = self.create(self.run_request("race-0"))["record_id"]
        self.revise("race-a", rid, 1, "branch a", {"phase": "alpha"})
        self.refused("MAN_STALE_BASE", self.revise, "race-b", rid, 1, "branch b", {"phase": "beta"})
        self.assertEqual([r["label"] for r in self.f.list_revisions(actor=self.kit.actor, domain_id=self.kit.domain,
                                                                    record_id=rid)],
                         ["Synthetic run 1", "branch a"])

    def test_revision_parameter_is_never_substituted(self) -> None:
        rid = self.create(self.run_request("sub-1"))["record_id"]
        self.revise("sub-2", rid, 1, "r2", {"phase": "alpha"})
        for missing in (3, 99):
            with self.subTest(revision=missing):
                with self.assertRaises(PrimsError) as cm:
                    self.get(rid, missing)
                self.assertEqual(cm.exception.code, DENY)
        for bad in (0, -1, True, "1"):
            with self.subTest(revision=bad):
                with self.assertRaises(PrimsError) as cm:
                    self.get(rid, bad)
                self.assertEqual(cm.exception.code, "QRY_INVALID")
        self.assertEqual(self.get(rid, 1)["revision"], 1)
        self.assertEqual(self.get(rid, 2)["revision"], 2)

    def test_list_revisions(self) -> None:
        rid = self.create(self.run_request("list-1"))["record_id"]
        self.revise("list-2", rid, 1, "second", {"phase": "alpha"})
        self.revise("list-3", rid, 2, "third", {"phase": "beta"})
        revs = self.f.list_revisions(actor=self.kit.actor, domain_id=self.kit.domain, record_id=rid)
        self.assertEqual([(r["revision"], r["revision_kind"], r["label"]) for r in revs],
                         [(1, "initial", "Synthetic run 1"), (2, "correction", "second"), (3, "correction", "third")])
        ids = [r["revision_id"] for r in revs]
        self.assertEqual(ids, [self.get(rid, n)["revision_id"] for n in (1, 2, 3)])
        self.assertEqual(len(set(ids)), 3)
        for bad in (MISSING_RECORD, "not-an-id", 5):
            with self.subTest(record_id=bad):
                with self.assertRaises(PrimsError) as cm:
                    self.f.list_revisions(actor=self.kit.actor, domain_id=self.kit.domain, record_id=bad)
                self.assertEqual(cm.exception.code, DENY)

    def test_revise_request_rejections(self) -> None:
        rid = self.create(self.run_request("rr-1"))["record_id"]
        base = {"operation_id": "rr-x", "actor": self.kit.actor, "domain_id": self.kit.domain, "record_id": rid,
                "base_revision": 1, "reason": "fix", "label": "l", "attributes": {}}
        cases = [
            ("base_zero", dict(base, base_revision=0), {"MAN_INVALID"}),
            ("base_bool", dict(base, base_revision=True), {"MAN_INVALID"}),
            ("base_string", dict(base, base_revision="1"), {"MAN_INVALID"}),
            ("reason_empty", dict(base, reason=""), {"MAN_INVALID"}),
            ("reason_missing", {k: v for k, v in base.items() if k != "reason"}, {"MAN_INVALID"}),
            ("aliases_not_revisable", dict(base, aliases=["x"]), {"MAN_INVALID"}),
            ("type_change", dict(base, type="film_sample"), {"MAN_INVALID"}),
            ("bad_value", dict(base, attributes={"phase": "gamma"}), {"VAL_INVALID"}),
            ("missing_record", dict(base, record_id=MISSING_RECORD), {DENY}),
            ("malformed_record_id", dict(base, record_id="not an id"), {DENY}),
            ("catalog_without_type", dict(base, catalog_version=DS10_VERSION), {"CAT_NOT_MEMBER"}),
        ]
        for name, request, codes in cases:
            with self.subTest(case=name):
                self.refused(codes, self.f.revise_record, request)
        self.assertEqual(self.get(rid)["revision"], 1)

    def test_pointer_cannot_be_moved_to_a_non_successor(self) -> None:
        rid = self.create(self.run_request("raw-1"))["record_id"]
        self.revise("raw-2", rid, 1, "r2", {"phase": "alpha"})
        for target in (1, 3, 4):
            with self.subTest(target=target):
                self.conn.execute("BEGIN IMMEDIATE")
                try:
                    with self.assertRaises(sqlite3.IntegrityError) as cm:
                        self.conn.execute("UPDATE record SET current_revision = ? WHERE record_id = ?", (target, rid))
                    self.assertIn("POINTER_NOT_SUCCESSOR", str(cm.exception))
                finally:
                    self.conn.execute("ROLLBACK")
        self.assertEqual(self.get(rid)["current_revision"], 2)
        self.assert_pt_t()

    def test_revise_under_a_later_catalog_keeps_old_revisions(self) -> None:
        rid = self.create(self.run_request("cat-1"))["record_id"]
        later = copy.deepcopy(RICH_CATALOG)
        later["version"] = "prims.catalog/wp01-rich-2"
        self.f.install_catalog({"operation_id": "cat-later", "actor": self.kit.actor, "domain_id": self.kit.domain,
                                "catalog": later})
        self.revise("cat-2", rid, 1, "under later catalog", {"phase": "alpha"}, catalog_version=later["version"])
        self.revise("cat-3", rid, 2, "inherits later catalog", {"phase": "beta"})
        self.assertEqual([self.get(rid, n)["catalog_version"] for n in (1, 2, 3)],
                         [RICH_VERSION, later["version"], later["version"]])

    def test_revise_replay_and_conflict(self) -> None:
        rid = self.create(self.run_request("rp-1"))["record_id"]
        req = {"operation_id": "rp-2", "actor": self.kit.actor, "domain_id": self.kit.domain, "record_id": rid,
               "base_revision": 1, "reason": "fix", "label": "r2", "attributes": {"phase": "alpha"}}
        first = self.f.revise_record(copy.deepcopy(req))
        before = self.counts()
        again = self.f.revise_record(copy.deepcopy(req))
        self.assertTrue(again["replayed"])
        self.assertEqual(again["receipt"], first["receipt"])
        self.assertEqual(self.counts(), before)
        self.refused("MAN_OPERATION_CONFLICT", self.f.revise_record, dict(req, label="different"))


# ---------------------------------------------------------------------------
# Aliases and identifier claims (DS-12 §5, §6.3; SC rule 10)


class AliasIdentifierTests(StoreCase):
    label = "alias"

    def test_aliases_kept_exactly_with_a_derived_lookup_key(self) -> None:
        aliases = ["Ｇａ２Ｏ３　ＦＩＬＭ", "Film  A", "étude"]
        rec = self.create(self.sample_request("al-1", "Synthetic film", aliases=list(aliases)))
        view = self.get(rec["record_id"])
        self.assertEqual(sorted(view["aliases"]), sorted(aliases))
        rows = dict(self.conn.execute("SELECT alias_text, alias_norm FROM record_alias WHERE record_id = ?",
                                      (rec["record_id"],)).fetchall())
        self.assertEqual(set(rows), set(aliases))
        self.assertEqual(rows["Ｇａ２Ｏ３　ＦＩＬＭ"], "ga2o3 film")
        self.assertEqual(rows["Film  A"], "film a")
        for text, norm in rows.items():
            self.assertEqual(norm, alias_key(text))

    def test_identifiers_are_unverified_claims_read_back_exactly(self) -> None:
        idents = [{"scheme": "serial", "value": "SN-0042", "issuer_namespace": "synthetic-vendor", "scope": "lab"},
                  {"scheme": "lab", "value": "GA-001"}]
        rec = self.create(self.sample_request("id-1", "Synthetic film", identifiers=copy.deepcopy(idents)))
        got = self.get(rec["record_id"])["identifiers"]
        self.assertEqual(sorted((i["scheme"], i["value"], i["issuer_namespace"], i["scope"], i["verification"])
                                for i in got),
                         [("lab", "GA-001", "", "", "unverified"),
                          ("serial", "SN-0042", "synthetic-vendor", "lab", "unverified")])

    def test_alias_and_identifier_rejections(self) -> None:
        cases = [
            ("aliases_not_list", {"aliases": "S1"}),
            ("alias_empty", {"aliases": [""]}),
            ("alias_not_string", {"aliases": [5]}),
            ("alias_nul", {"aliases": ["a\x00"]}),
            ("alias_duplicate", {"aliases": ["S1", "S1"]}),
            ("alias_too_long", {"aliases": ["x" * 401]}),
            ("too_many_aliases", {"aliases": [f"a{i}" for i in range(33)]}),
            ("identifier_missing_value", {"identifiers": [{"scheme": "lab"}]}),
            ("identifier_extra_key", {"identifiers": [{"scheme": "lab", "value": "1", "verified": True}]}),
            ("identifier_not_object", {"identifiers": ["lab:1"]}),
            ("identifier_empty_value", {"identifiers": [{"scheme": "lab", "value": ""}]}),
            ("identifiers_not_list", {"identifiers": {"scheme": "lab", "value": "1"}}),
        ]
        for n, (name, over) in enumerate(cases):
            with self.subTest(case=name):
                self.refused("MAN_INVALID", self.f.create_record, self.sample_request(f"al-bad-{n}", "x", **over))


# ---------------------------------------------------------------------------
# Domain scoping: cross-domain access is indistinguishable from missing (DS-12 §4, §12)


class CrossDomainTests(StoreCase):
    label = "xdomain"

    def setUp(self) -> None:
        super().setUp()
        self.dom_b = self.f.create_domain({"operation_id": "dom-b", "actor": self.kit.actor,
                                           "domain_id": self.kit.domain,
                                           "label": "Synthetic Domain B"})["receipt"]["created_domain_id"]
        self.outsider = self.f.create_actor({"operation_id": "outsider", "actor": self.kit.actor,
                                             "domain_id": self.kit.domain, "actor_kind": "person",
                                             "display_label": "Synthetic Outsider"})["receipt"]["actor_id"]
        self.rec = self.create(self.sample_request("xd-1", "Spectrometer A film", aliases=["XD-ALIAS"],
                                                   identifiers=[{"scheme": "lab", "value": "XD-001"}]))
        self.capture("xd-cap", "跨域合成笔记 spectrometer film")
        self.f.refresh_projection(actor=owner_of(self.f))

    def deny_doc(self, fn, **kw) -> dict:
        with self.assertRaises(PrimsError) as cm:
            fn(**kw)
        self.assertEqual(cm.exception.code, DENY)
        return cm.exception.as_dict()

    def test_reads_of_another_domain_are_indistinguishable_from_missing(self) -> None:
        rid = self.rec["record_id"]
        cross = self.deny_doc(self.f.get_record, actor=self.kit.actor, domain_id=self.dom_b, record_id=rid,
                              revision=None)
        missing = self.deny_doc(self.f.get_record, actor=self.kit.actor, domain_id=self.dom_b,
                                record_id=MISSING_RECORD, revision=None)
        malformed = self.deny_doc(self.f.get_record, actor=self.kit.actor, domain_id=self.dom_b,
                                  record_id="not-an-id", revision=None)
        historical = self.deny_doc(self.f.get_record, actor=self.kit.actor, domain_id=self.dom_b, record_id=rid,
                                   revision=1)
        revs = self.deny_doc(self.f.list_revisions, actor=self.kit.actor, domain_id=self.dom_b, record_id=rid)
        source = self.deny_doc(self.f.get_source, actor=self.kit.actor, domain_id=self.dom_b,
                               source_id=self.rec["source_id"])
        self.assertTrue(cross == missing == malformed == historical == revs == source, cross)
        self.assertNotIn("detail", cross)

    def test_revise_in_another_domain_is_indistinguishable_from_missing(self) -> None:
        base = {"operation_id": "xd-rev", "actor": self.kit.actor, "domain_id": self.dom_b,
                "record_id": self.rec["record_id"], "base_revision": 1, "reason": "x", "label": "x",
                "attributes": {}}
        cross = self.refused(DENY, self.f.revise_record, dict(base))
        missing = self.refused(DENY, self.f.revise_record, dict(base, operation_id="xd-rev-2",
                                                                 record_id=MISSING_RECORD))
        self.assertEqual(cross.as_dict(), missing.as_dict())
        self.assertEqual(self.get(self.rec["record_id"])["revision"], 1)

    def test_actor_without_grants_is_denied_uniformly(self) -> None:
        o = self.outsider
        docs = [
            self.deny_doc(self.f.get_record, actor=o, domain_id=self.kit.domain, record_id=self.rec["record_id"],
                          revision=None),
            self.deny_doc(self.f.list_revisions, actor=o, domain_id=self.kit.domain, record_id=self.rec["record_id"]),
            self.deny_doc(self.f.find_candidates, actor=o, domain_id=self.kit.domain, mention="XD-ALIAS"),
            self.deny_doc(self.f.search_sources, actor=o, domain_id=self.kit.domain, query="spectrometer"),
            self.deny_doc(self.f.list_stream, actor=o, domain_id=self.kit.domain),
            self.deny_doc(self.f.get_catalog, actor=o, domain_id=self.kit.domain, catalog_version=RICH_VERSION),
        ]
        self.assertTrue(all(d == docs[0] for d in docs), docs)
        self.refused(DENY, self.f.create_record, self.sample_request("xd-out", "outsider film", actor=o))

    def test_candidates_search_and_stream_never_cross_domains(self) -> None:
        for mention in ("XD-ALIAS", "XD-001", "Spectrometer A film", "film", "XD"):
            with self.subTest(mention=mention):
                got = self.f.find_candidates(actor=self.kit.actor, domain_id=self.dom_b, mention=mention)
                self.assertEqual((got["items"], got["truncated"]), ([], False))
                self.assertTrue(self.f.find_candidates(actor=self.kit.actor, domain_id=self.kit.domain,
                                                       mention=mention)["items"])
        for query in ("spectrometer", "跨域", "film"):
            with self.subTest(query=query):
                got = self.f.search_sources(actor=self.kit.actor, domain_id=self.dom_b, query=query)
                self.assertEqual((got["items"], got["truncated"]), ([], False))
                self.assertTrue(self.f.search_sources(actor=self.kit.actor, domain_id=self.kit.domain,
                                                      query=query)["items"])
        self.assertEqual(self.f.list_stream(actor=self.kit.actor, domain_id=self.dom_b)["items"], [])
        own = self.capture("xd-cap-b", "domain B only note", domain_id=self.dom_b)
        stream_a = self.f.list_stream(actor=self.kit.actor, domain_id=self.kit.domain)["items"]
        self.assertNotIn(own["source_id"], [i["source_id"] for i in stream_a])


# ---------------------------------------------------------------------------
# Search and the derived projection (DS-12 §12; T-PROJ)


class SearchTests(StoreCase):
    label = "search"
    rich = False

    def search(self, query, limit=20) -> dict:
        return self.f.search_sources(actor=self.kit.actor, domain_id=self.kit.domain, query=query, limit=limit)

    def test_projection_lag_is_reported_before_refresh(self) -> None:
        src = self.capture("s-1", "光谱仪A测量了氧化镓薄膜")
        before = self.search("氧化镓")
        self.assertEqual(before["mode"], "fts_trigram")
        self.assertGreater(before["projection_lag"], 0)
        self.assertEqual(before["items"], [])
        self.assertGreater(self.f.refresh_projection(actor=owner_of(self.f))["indexed"], 0)
        after = self.search("氧化镓")
        self.assertEqual((after["mode"], after["projection_lag"], after["truncated"]), ("fts_trigram", 0, False))
        self.assertEqual([(i["source_id"], i["revision"]) for i in after["items"]], [(src["source_id"], 1)])
        self.capture("s-2", "another 氧化镓 note")
        self.assertGreater(self.search("氧化镓")["projection_lag"], 0)

    def test_short_queries_use_a_bounded_scan_without_projection(self) -> None:
        src = self.capture("s-short", "薄膜 ab 测量")
        for query in ("薄", "薄膜", "ab", "b"):
            with self.subTest(query=query):
                got = self.search(query)
                self.assertEqual((got["mode"], got["projection_lag"]), ("bounded_scan", 0))
                self.assertEqual([i["source_id"] for i in got["items"]], [src["source_id"]])
        self.assertEqual(self.search("abc")["mode"], "fts_trigram")
        self.assertEqual(self.search("薄膜 ")["mode"], "fts_trigram")  # three code points

    def test_bounded_scan_is_literal_not_a_pattern(self) -> None:
        self.capture("s-lit", "plain synthetic text")
        for query in ("%", "_", "%%", "*", "?"):
            with self.subTest(query=query):
                self.assertEqual(self.search(query)["items"], [])

    def test_fts_query_syntax_is_escaped(self) -> None:
        src = self.capture("s-syntax", 'measured "x" OR y AND NOT z*')
        self.f.refresh_projection(actor=owner_of(self.f))
        for query in ('"x"', "OR y", "NOT z*", 'a"b', "(((", "NEAR(", "x:y"):
            with self.subTest(query=query):
                got = self.search(query)
                self.assertEqual(got["mode"], "fts_trigram")
        # Two code points: below the trigram minimum, so the escaped bounded scan answers (DS-09 §9).
        self.assertEqual(self.search("z*")["mode"], "bounded_scan")
        self.assertEqual([i["source_id"] for i in self.search("z*")["items"]], [src["source_id"]])
        self.assertEqual([i["source_id"] for i in self.search('"x" OR')["items"]], [src["source_id"]])
        self.assertEqual(self.search("AND NOT z*")["items"][0]["source_id"], src["source_id"])

    def test_truncated_flag_and_limit(self) -> None:
        for n in range(3):
            self.capture(f"s-tr-{n}", f"synthetic repeated phrase number {n}")
        self.f.refresh_projection(actor=owner_of(self.f))
        two = self.search("repeated phrase", limit=2)
        self.assertEqual((len(two["items"]), two["truncated"]), (2, True))
        three = self.search("repeated phrase", limit=3)
        self.assertEqual((len(three["items"]), three["truncated"]), (3, False))
        short = self.search("d ", limit=1)
        self.assertEqual((short["mode"], len(short["items"]), short["truncated"]), ("bounded_scan", 1, True))

    def test_limit_and_query_bounds(self) -> None:
        for limit in (0, -1, 101, 10 ** 6, True, "5", None):
            with self.subTest(limit=limit):
                with self.assertRaises(PrimsError) as cm:
                    self.search("abc", limit=limit)
                self.assertEqual(cm.exception.code, "QRY_INVALID")
        for query in ("", "   ", "x" * 201, "a\x00b", 5, None):
            with self.subTest(query=query):
                with self.assertRaises(PrimsError) as cm:
                    self.search(query)
                self.assertEqual(cm.exception.code, "QRY_INVALID")
        self.assertEqual(self.search("x" * 200)["items"], [])
        self.assertEqual(self.search("abc", limit=1)["items"], [])

    def test_correction_is_reindexed_as_the_current_revision(self) -> None:
        src = self.capture("s-corr", "原始文本 alpha-old")
        self.f.refresh_projection(actor=owner_of(self.f))
        self.f.correct_capture({"operation_id": "s-corr-2", "actor": self.kit.actor, "domain_id": self.kit.domain,
                                "source_id": src["source_id"], "base_revision": 1, "reason": "typo",
                                "original": {"encoding": "UTF-8", "language": "und", "normalization": "none",
                                             "text": "更正文本 beta-new"}})
        self.assertGreater(self.search("beta-new")["projection_lag"], 0)
        self.f.refresh_projection(actor=owner_of(self.f))
        self.assertEqual(self.search("alpha-old")["items"], [])
        new = self.search("beta-new")["items"]
        self.assertEqual([(i["source_id"], i["revision"]) for i in new], [(src["source_id"], 2)])
        self.assertEqual(self.search("原始")["items"], [])  # bounded scan reads current revisions only
        self.assertEqual([i["revision"] for i in self.search("更正")["items"]], [2])


# ---------------------------------------------------------------------------
# Stream paging (DS-09 §9 limits; facade contract: order by recorded_seq)


class StreamTests(StoreCase):
    label = "stream"
    rich = False

    def stream(self, **kw) -> dict:
        return self.f.list_stream(actor=self.kit.actor, domain_id=self.kit.domain, **kw)

    def test_cursor_paging_returns_every_source_once_in_recorded_order(self) -> None:
        ids = []
        for n, hour in enumerate((9, 8, 7, 6, 5)):  # asserted capture times run backwards
            ids.append(self.capture(f"st-{n}", f"synthetic stream note {n}",
                                    captured_at=f"2026-12-11T0{hour}:00:00+09:00")["source_id"])
        seen, cursor, pages = [], 0, 0
        while True:
            page = self.stream(after_seq=cursor, limit=2)
            pages += 1
            self.assertLessEqual(len(page["items"]), 2)
            seen.extend(page["items"])
            if page["next_after_seq"] is None:
                break
            self.assertEqual(page["next_after_seq"], page["items"][-1]["recorded_seq"])
            cursor = page["next_after_seq"]
        self.assertEqual(pages, 3)
        self.assertEqual([i["source_id"] for i in seen], ids)
        seqs = [i["recorded_seq"] for i in seen]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(len(set(seqs)), len(seqs))
        exact = self.stream(after_seq=seen[1]["recorded_seq"], limit=3)
        self.assertEqual(([i["source_id"] for i in exact["items"]], exact["next_after_seq"]), (ids[2:], None))
        self.assertEqual(self.stream(after_seq=seqs[-1])["items"], [])
        self.assertEqual(len(self.stream()["items"]), 5)  # default page holds them all

    def test_cursor_and_limit_validation(self) -> None:
        for kw in ({"after_seq": -1}, {"after_seq": True}, {"after_seq": "0"}, {"after_seq": None},
                   {"limit": 0}, {"limit": True}, {"limit": "10"}, {"limit": 10 ** 6}):
            with self.subTest(**{k: repr(v) for k, v in kw.items()}):
                with self.assertRaises(PrimsError) as cm:
                    self.stream(**kw)
                self.assertEqual(cm.exception.code, "QRY_INVALID")

    def test_stream_page_maximum_is_two_hundred(self) -> None:
        # DS-09 §9: "stream page 50/200" (default 50, maximum 200; limits owned by DS-10 §3.3).
        self.capture("st-max", "synthetic note")
        self.assertEqual(len(self.stream(limit=200)["items"]), 1)
        with self.assertRaises(PrimsError) as cm:
            self.stream(limit=201)
        self.assertEqual(cm.exception.code, "QRY_INVALID")


# ---------------------------------------------------------------------------
# Candidates (DS-12 §12 match classes; DS-10 §3.3 page)


class CandidateTests(StoreCase):
    label = "candidates"

    def setUp(self) -> None:
        super().setUp()
        self.ident = self.create(self.sample_request("c-ident", "Housing unit",
                                                     identifiers=[{"scheme": "serial", "value": "SPA-001"}]))
        self.both = self.create(self.sample_request("c-both", "Spare housing", aliases=["SPA-001"],
                                                    identifiers=[{"scheme": "serial", "value": "SPA-001"}]))
        self.alias = self.create(self.sample_request("c-alias", "Other film", aliases=["spa-001"]))
        self.sub = self.create(self.run_request("c-sub", label="calibration of SPA-001 head", attributes={}))
        self.none = self.create(self.sample_request("c-none", "Unrelated film"))

    def find(self, mention, **kw) -> dict:
        return self.f.find_candidates(actor=self.kit.actor, domain_id=self.kit.domain, mention=mention, **kw)

    def test_match_class_order_identifier_then_exact_alias_then_substring(self) -> None:
        got = self.find("SPA-001")
        items = got["items"]
        classes = {i["object_id"]: i["match_class"] for i in items}
        self.assertEqual(classes, {self.ident["record_id"]: "identifier", self.both["record_id"]: "identifier",
                                   self.alias["record_id"]: "exact_alias", self.sub["record_id"]: "substring"})
        self.assertEqual(len(items), len(classes))  # each record once, with its strongest class
        order = ("identifier", "exact_alias", "substring")
        keys = [(order.index(i["match_class"]), i["object_id"]) for i in items]
        self.assertEqual(keys, sorted(keys))  # class first, then id; never similarity
        self.assertFalse(got["truncated"])
        for item in items:
            self.assertEqual(item["revision"], 1)
            self.assertEqual(item["label"], self.get(item["object_id"])["label"])
        self.assertEqual(next(i for i in items if i["object_id"] == self.sub["record_id"])["type"], "lab_run")

    def test_exact_alias_uses_nfkc_casefold_whitespace_key(self) -> None:
        fw = self.create(self.sample_request("c-fw", "Fullwidth film", aliases=["Ｇａ２Ｏ３　ＦＩＬＭ"]))
        for mention in ("ga2o3 film", "GA2O3 FILM", "Ga2O3   film", "Ｇａ２Ｏ３　ＦＩＬＭ"):
            with self.subTest(mention=mention):
                items = self.find(mention)["items"]
                self.assertEqual([(i["object_id"], i["match_class"]) for i in items],
                                 [(fw["record_id"], "exact_alias")])
        label = self.find("UNRELATED   FILM")["items"]
        self.assertEqual([(i["object_id"], i["match_class"]) for i in label], [(self.none["record_id"], "exact_alias")])

    def test_type_filter(self) -> None:
        only_runs = self.find("SPA-001", type_keys=["lab_run"])["items"]
        self.assertEqual([i["object_id"] for i in only_runs], [self.sub["record_id"]])
        samples = self.find("SPA-001", type_keys=["film_sample"])["items"]
        self.assertEqual({i["object_id"] for i in samples},
                         {self.ident["record_id"], self.both["record_id"], self.alias["record_id"]})
        for bad in ("film_sample", [1], [None], ["t"] * 33, {"film_sample": 1}):
            with self.subTest(type_keys=bad):
                with self.assertRaises(PrimsError) as cm:
                    self.find("SPA-001", type_keys=bad)
                self.assertEqual(cm.exception.code, "QRY_INVALID")

    def test_limit_truncation_and_validation(self) -> None:
        one = self.find("SPA-001", limit=1)
        self.assertEqual((len(one["items"]), one["truncated"]), (1, True))
        self.assertEqual(one["items"][0]["match_class"], "identifier")
        self.assertEqual(len(self.find("SPA-001", limit=4)["items"]), 4)
        self.assertFalse(self.find("SPA-001", limit=4)["truncated"])
        for limit in (0, -3, True, "2", None):
            with self.subTest(limit=limit):
                with self.assertRaises(PrimsError) as cm:
                    self.find("SPA-001", limit=limit)
                self.assertEqual(cm.exception.code, "QRY_INVALID")
        for mention in ("", "  ", "x" * 201, "a\x00", 3):
            with self.subTest(mention=mention):
                with self.assertRaises(PrimsError) as cm:
                    self.find(mention)
                self.assertEqual(cm.exception.code, "QRY_INVALID")

    def test_candidate_page_maximum_is_fifty(self) -> None:
        # DS-10 §3.3 "candidate page: default 20, maximum 50"; DS-12 §12 "page 20 (max 50)".
        self.assertEqual(len(self.find("SPA-001", limit=50)["items"]), 4)
        with self.assertRaises(PrimsError) as cm:
            self.find("SPA-001", limit=51)
        self.assertEqual(cm.exception.code, "QRY_INVALID")

    def test_candidates_report_the_current_revision_and_label(self) -> None:
        self.revise("c-sub-2", self.sub["record_id"], 1, "decommissioned head", {})
        self.assertNotIn(self.sub["record_id"], [i["object_id"] for i in self.find("SPA-001")["items"]])
        items = self.find("decommissioned")["items"]
        self.assertEqual([(i["object_id"], i["revision"], i["label"], i["match_class"]) for i in items],
                         [(self.sub["record_id"], 2, "decommissioned head", "substring")])
        self.assertEqual(self.find("calibration of SPA-001 head")["items"], [])


# ---------------------------------------------------------------------------
# Facade surface: typed stubs never fake success


class FacadeSurfaceTests(StoreCase):
    label = "facade"
    rich = False

    def test_every_stub_raises_typed_not_implemented_with_its_owner(self) -> None:
        before = self.counts()
        for name, (owner, checkpoint) in sorted(facade_module.STUBS.items()):
            with self.subTest(stub=name):
                method = getattr(self.f, name)
                # wp01-i1/3: explicit typed signatures (no *args/**kwargs); call each with conforming inputs.
                params = inspect.signature(method).parameters.values()
                args = tuple({"a": 1} for p in params if p.kind is p.POSITIONAL_OR_KEYWORD)
                kwargs = {p.name: "x" for p in params if p.kind is p.KEYWORD_ONLY}
                self.assertFalse([p for p in params if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)])
                for _ in range(2):
                    with self.assertRaises(NotImplementedYet) as cm:
                        method(*args, **kwargs)
                    err = cm.exception
                    self.assertEqual((err.code, err.outcome, err.retryable), ("WP_NOT_IMPLEMENTED",
                                                                              "not_implemented", False))
                    self.assertEqual(err.detail, {"owner_package": owner, "checkpoint": checkpoint})
                    self.assertEqual(err.as_dict()["detail"]["owner_package"], owner)
        self.assertEqual(self.counts(), before)
        self.assertFalse(self.conn.in_transaction)

    def test_implemented_names_exist_and_are_not_stubs(self) -> None:
        self.assertEqual(set(facade_module.IMPLEMENTED) & set(facade_module.STUBS), set())
        self.assertEqual(len(set(facade_module.IMPLEMENTED)), len(facade_module.IMPLEMENTED))
        for name in facade_module.IMPLEMENTED:
            with self.subTest(name=name):
                attr = inspect.getattr_static(PrimsFacade, name)
                func = attr.__func__ if isinstance(attr, (staticmethod, classmethod)) else attr
                self.assertTrue(callable(func))
                self.assertNotIn("_stub(", inspect.getsource(func))
                self.assertNotIn("NotImplementedYet", inspect.getsource(func))

    def test_every_public_method_is_declared_implemented_or_stub(self) -> None:
        public = {n for n in dir(PrimsFacade) if not n.startswith("_")
                  and callable(getattr(PrimsFacade, n)) and not isinstance(inspect.getattr_static(PrimsFacade, n),
                                                                         property)}
        self.assertEqual(public - set(facade_module.IMPLEMENTED) - set(facade_module.STUBS), set())
        self.assertEqual(set(facade_module.STUBS) - public, set())

    def test_closed_facade_refuses_calls(self) -> None:
        self.f.close()
        with self.assertRaises(PrimsError) as cm:
            self.f.get_record(actor=self.kit.actor, domain_id=self.kit.domain, record_id=MISSING_RECORD)
        self.assertEqual(cm.exception.code, "STORE_CLOSED")
        with self.assertRaises(PrimsError) as cm:
            self.f.find_candidates(actor=self.kit.actor, domain_id=self.kit.domain, mention="abc")
        self.assertEqual(cm.exception.code, "STORE_CLOSED")
        self.kit.reopen()


# ---------------------------------------------------------------------------
# Developer CLI (prims.cli.main contract)


CLI_EXIT = {"rejected": 3, "conflict": 3, "denied": 4, "held": 5, "locked": 5, "unavailable": 5, "unsupported": 5,
            "failed": 5, "in_progress": 5, "unknown": 6, "not_implemented": 7}
TOKEN = "SYNTHETICTOKEN5c1e"


def _sorted_pairs(pairs):
    keys = [k for k, _ in pairs]
    if keys != sorted(keys):
        raise AssertionError("JSON object keys are not sorted")
    return dict(pairs)


class CliTests(unittest.TestCase):
    """One prepared store shared by the CLI cases; the facade is closed while the CLI runs."""

    @classmethod
    def setUpClass(cls) -> None:
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.kit = kit = stack.enter_context(synthetic_store("cli", catalog=True))
        install_rich(kit)
        f = kit.facade
        cls.record = f.create_record({"operation_id": "cli-rec-1", "actor": kit.actor, "domain_id": kit.domain,
                                      "catalog_version": RICH_VERSION, "type": "film_sample",
                                      "label": "CLI synthetic film", "attributes": {"material": "Ga2O3"},
                                      "aliases": ["CLI-ALIAS"]})["receipt"]
        cls.source = f.capture_source(kit.capture_request("cli-cap-1", text="CLI synthetic 光谱仪 note"))["receipt"]
        cls.outsider = f.create_actor({"operation_id": "cli-outsider", "actor": kit.actor, "domain_id": kit.domain,
                                       "actor_kind": "person", "display_label": "Synthetic Outsider"})["receipt"][
            "actor_id"]
        f.refresh_projection(actor=owner_of(f))
        f.close()

    # -- helpers ---------------------------------------------------------------
    def scoped(self, cmd: str, *extra: str, actor: str | None = None) -> tuple:
        return (cmd, "--store", str(self.kit.store_dir), "--actor", actor or self.kit.actor,
                "--domain", self.kit.domain, *extra)

    def path_variants(self) -> set:
        out = set()
        for p in (self.kit.store_dir, self.kit.dev_root, self.kit.case, lab_root(), Path.home(), PRODUCT_ROOT):
            for s in {str(p), str(Path(p).resolve()), Path(p).as_posix()}:
                out |= {s.casefold(), s.replace("\\", "\\\\").casefold(), s.replace("\\", "/").casefold()}
        return out

    def cli(self, *args: str) -> tuple:
        proc = self.kit.run_cli(*args)
        out = proc.stdout.decode("utf-8")
        err = proc.stderr.decode("utf-8", "replace")
        lines = out.splitlines()
        self.assertEqual(len(lines), 1, "stdout must hold exactly one JSON document")
        self.assertTrue(out.endswith("\n"))
        doc = json.loads(lines[0], object_pairs_hook=_sorted_pairs)
        self.assertNotIn("Traceback", err)
        blob = (out + err).casefold()
        for variant in self.path_variants():
            self.assertNotIn(variant, blob, "an absolute host path leaked into CLI output")
        self.assertIsInstance(doc.get("ok"), bool)
        if doc["ok"]:
            self.assertEqual(proc.returncode, 0)
            self.assertIn("result", doc)
        else:
            error = doc["error"]
            expected = 2 if error["code"] == "CLI_USAGE" else CLI_EXIT[error["outcome"]]
            self.assertEqual(proc.returncode, expected, error)
            self.assertNotIn("Traceback", json.dumps(error))
        return proc.returncode, doc

    def write_json(self, name: str, value) -> str:
        path = self.kit.case / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return str(path)

    # -- cases -----------------------------------------------------------------
    def test_success_commands_exit_0_with_one_sorted_json_document(self) -> None:
        rid = self.record["record_id"]
        code, doc = self.cli("status", "--store", str(self.kit.store_dir), "--actor", self.kit.actor)
        self.assertEqual((code, doc["result"]["store_id"], doc["result"]["dev_profile"]),
                         (0, self.kit.info["store_id"], True))
        code, doc = self.cli(*self.scoped("record-show", "--record-id", rid))
        self.assertEqual((doc["result"]["record_id"], doc["result"]["label"], doc["result"]["aliases"]),
                         (rid, "CLI synthetic film", ["CLI-ALIAS"]))
        code, doc = self.cli(*self.scoped("record-revisions", "--record-id", rid))
        self.assertEqual([r["revision"] for r in doc["result"]["revisions"]], [1])
        code, doc = self.cli(*self.scoped("candidates", "--mention", "cli-alias"))
        self.assertEqual([(i["object_id"], i["match_class"]) for i in doc["result"]["items"]],
                         [(rid, "exact_alias")])
        code, doc = self.cli(*self.scoped("search", "--query", "光谱仪"))
        self.assertIn(self.source["source_id"], [i["source_id"] for i in doc["result"]["items"]])
        code, doc = self.cli(*self.scoped("stream", "--limit", "1"))
        self.assertEqual(len(doc["result"]["items"]), 1)
        self.assertIsNotNone(doc["result"]["next_after_seq"])

    def test_usage_errors_exit_2_and_never_echo_arguments(self) -> None:
        cases = [
            ("no-such-command-" + TOKEN, "--x", TOKEN),
            self.scoped("record-show", "--record-id", self.record["record_id"], "--bogus-" + TOKEN, TOKEN),
            self.scoped("stream", "--limit", TOKEN),
            ("record-show", "--store", str(self.kit.store_dir), "--record-id", TOKEN),
        ]
        for args in cases:
            with self.subTest(command=args[0][:12]):
                code, doc = self.cli(*args)
                self.assertEqual(code, 2)
                self.assertEqual((doc["ok"], doc["error"]["code"]), (False, "CLI_USAGE"))
                self.assertNotIn(TOKEN, json.dumps(doc))

    def test_rejected_and_conflict_exit_3(self) -> None:
        bad = self.write_json("bad-request.json", {"catalog_version": RICH_VERSION, "type": "lab_run",
                                                   "label": "x", "attributes": {"attempt_count": TOKEN}})
        code, doc = self.cli(*self.scoped("record-create", "--request-file", bad, "--operation-id", "cli-bad-1"))
        self.assertEqual((code, doc["error"]["code"], doc["error"]["outcome"]), (3, "VAL_INVALID", "rejected"))
        self.assertNotIn(TOKEN, json.dumps(doc))
        stale = self.write_json("stale.json", {"record_id": self.record["record_id"], "base_revision": 7,
                                               "reason": "synthetic", "label": "x", "attributes": {}})
        code, doc = self.cli(*self.scoped("record-revise", "--request-file", stale, "--operation-id", "cli-stale"))
        self.assertEqual((code, doc["error"]["code"], doc["error"]["outcome"]), (3, "MAN_STALE_BASE", "conflict"))
        reuse = self.write_json("reuse.json", {"catalog_version": RICH_VERSION, "type": "film_sample",
                                               "label": "different payload", "attributes": {}})
        code, doc = self.cli(*self.scoped("record-create", "--request-file", reuse, "--operation-id", "cli-rec-1"))
        self.assertEqual((code, doc["error"]["code"]), (3, "MAN_OPERATION_CONFLICT"))

    def test_denied_exit_4_is_uniform(self) -> None:
        code, missing = self.cli(*self.scoped("record-show", "--record-id", MISSING_RECORD))
        code2, outsider = self.cli(*self.scoped("record-show", "--record-id", self.record["record_id"],
                                                actor=self.outsider))
        self.assertEqual((code, code2), (4, 4))
        self.assertEqual(missing, outsider)
        self.assertEqual(missing["error"]["code"], DENY)

    def test_unavailable_and_locked_exit_5(self) -> None:
        code, doc = self.cli("status", "--store", str(self.kit.dev_root / "no-such-store"), "--actor", self.kit.actor)
        self.assertEqual((code, doc["error"]["outcome"]), (5, "unavailable"))
        self.kit.reopen()
        try:
            code, doc = self.cli(*self.scoped("record-show", "--record-id", self.record["record_id"]))
        finally:
            self.kit.facade.close()
        self.assertEqual((code, doc["error"]["code"], doc["error"]["outcome"]), (5, "STORE_LOCKED", "locked"))

    def test_not_implemented_exit_7(self) -> None:
        code, doc = self.cli(*self.scoped("grant-issue", "--grantee", self.outsider, "--capability", "ai_egress"))
        self.assertEqual((code, doc["error"]["code"], doc["error"]["detail"]["owner_package"]),
                         (7, "WP_NOT_IMPLEMENTED", "WP02"))

    def test_record_create_from_request_file_generates_an_operation_id(self) -> None:
        attrs = {"note": "CLI 合成", "attempt_count": 2, "phase": "alpha", "thickness": QTY,
                 "operator": {"actor_id": self.kit.actor}}
        req = self.write_json("create.json", {"catalog_version": RICH_VERSION, "type": "lab_run",
                                              "label": "CLI run", "attributes": attrs})
        code, doc = self.cli(*self.scoped("record-create", "--request-file", req))
        self.assertEqual(code, 0)
        result = doc["result"]
        self.assertTrue(result["generated_operation_id"].startswith("cli-"))
        self.assertEqual(result["receipt"]["operation"]["operation_id"], result["generated_operation_id"])
        self.assertFalse(result["replayed"])
        code, shown = self.cli(*self.scoped("record-show", "--record-id", result["receipt"]["record_id"]))
        self.assertEqual(shown["result"]["attributes"], attrs)

    def test_capture_with_journal(self) -> None:
        journal = self.kit.case / "drafts.jsonl"
        text = "CLI journal 合成 note µ"
        code, doc = self.cli(*self.scoped("capture", "--text", text, "--journal", str(journal), "--operation-id",
                                          "cli-journal-1", "--captured-at", "2026-12-11T09:30:00+09:00",
                                          "--language", "zh-Hans"))
        self.assertEqual(code, 0)
        result = doc["result"]
        self.assertEqual(result["receipt"]["capture_operation_id"], "cli-journal-1")
        state = capture_service.DraftJournal(journal).state()
        self.assertEqual(state[result["draft_id"]]["state"], "acknowledged")
        self.assertEqual(state[result["draft_id"]]["ack"], result["receipt"])
        code, shown = self.cli(*self.scoped("source-show", "--source-id", result["receipt"]["source_id"]))
        self.assertEqual((shown["result"]["text"], shown["result"]["revision"]), (text, 1))
        code, replay = self.cli(*self.scoped("journal-replay", "--journal", str(journal)))
        self.assertEqual((code, replay["result"]["results"]), (0, []))

    def test_dev_root_and_init_outputs_disclose_no_paths(self) -> None:
        code, doc = self.cli("dev-root-init", str(self.kit.case / "devroot-second"))
        self.assertEqual((code, doc["result"]), (0, {"prepared": True}))
        target = str(self.kit.dev_root / "store-second")
        code, doc = self.cli("init", "--store", target, "--owner-label", "Synthetic Owner B",
                             "--domain-label", "Synthetic Domain B")
        self.assertEqual(code, 0)
        self.assertTrue(doc["result"]["store_id"])
        code, doc = self.cli("init", "--store", target, "--owner-label", "Synthetic Owner B",
                             "--domain-label", "Synthetic Domain B")
        self.assertEqual((code, doc["error"]["code"]), (3, "STORE_TARGET_EXISTS"))


if __name__ == "__main__":
    unittest.main()
