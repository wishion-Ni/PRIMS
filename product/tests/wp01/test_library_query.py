"""Read-only scientific library contract tests on real synthetic DEV stores."""

from __future__ import annotations

import copy
import unittest
from contextlib import contextmanager

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service.library_query import (
    AdmissionCursor,
    LibraryReadPort,
    RecordCursor,
    RelationCursor,
    RevisionCursor,
    SourceCursor,
    TypeCursor,
)
from tests.support import load_fixture
from tests.integration import support as joint
from tests.support.storekit import session, synthetic_store
from tests.wp02.wp02_support.l1kit import (
    SOURCE_TEXT,
    anchor,
    l1_env,
    measure_group,
    unknown_attr,
    unknown_evidence,
)

TABLES = (
    "record", "record_revision", "relation", "relation_revision", "field_evidence",
    "operation_anchor", "receipt", "source_capture", "catalog_version", "proposal",
    "proposal_request", "approval", "group_admission", "operation", "commit_log",
)


def _fingerprint(store) -> tuple:
    conn = session(store).conn
    counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
              for table in TABLES}
    return (counts, conn.execute("SELECT total_changes()").fetchone()[0],
            conn.execute("PRAGMA schema_version").fetchone()[0])


def _durable_fingerprint(store) -> tuple:
    conn = session(store).conn
    counts = {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
              for table in TABLES}
    return (counts, conn.execute("PRAGMA schema_version").fetchone()[0])


def _reopen_readonly(env):
    env.f = env.kit.reopen(read_only=True)
    env.store = env.f.store
    return env


def _admit_two(env):
    cap, ack, result, ctx = joint.commit_response(
        env, lambda c: [measure_group(c, "g1"), measure_group(c, "g2")])
    batch = joint.open_batch(env, ack["request_id"])
    receipts = []
    for group in batch["groups"]:
        decision = joint.decide(env, result["proposal_id"], 1, group)
        approval_id = decision["approval"]["approval_id"]
        receipts.append(joint.admit(env, result["proposal_id"], 1, group, approval_id)["receipt"])
    return cap, ack, result, ctx, receipts


def _admit_one(env):
    cap, ack, result, ctx = joint.commit_response(
        env, lambda c: [measure_group(c, "g1")])
    batch = joint.open_batch(env, ack["request_id"])
    group = joint.group_of(batch, "g1")
    approval_id = joint.decide(
        env, result["proposal_id"], 1, group)["approval"]["approval_id"]
    receipt = joint.admit(
        env, result["proposal_id"], 1, group, approval_id)["receipt"]
    return cap, receipt


def _two_create_group(context, key: str = "g1") -> dict:
    group = measure_group(context, key)
    group["operations"].append({
        "op": "create_object", "temp_id": "tmp_c",
        "type": "configuration_change", "label": "synthetic change",
        "attributes": {name: unknown_attr()
                       for name in ("occurred", "component", "note")},
        "field_evidence": unknown_evidence(["occurred", "component", "note"]),
        "anchor": anchor(SOURCE_TEXT, "noisy")})
    return group


def _indistinguishable_group(context, key: str = "g1") -> dict:
    base = copy.deepcopy(measure_group(context, key)["operations"][0])
    first = copy.deepcopy(base)
    second = copy.deepcopy(base)
    first["temp_id"] = "tmp_a"
    second["temp_id"] = "tmp_b"
    return {"group_key": key, "summary": "synthetic indistinguishable pair",
            "operations": [first, second]}


def _anchor_distinct_group(context, key: str = "g1") -> dict:
    base = copy.deepcopy(measure_group(context, key)["operations"][0])
    first = copy.deepcopy(base)
    second = copy.deepcopy(base)
    first["temp_id"] = "tmp_a"
    second["temp_id"] = "tmp_b"
    first["anchor"] = anchor(SOURCE_TEXT, "measured")
    second["anchor"] = anchor(SOURCE_TEXT, "noisy")
    return {"group_key": key, "summary": "synthetic anchor-distinct pair",
            "operations": [first, second]}


def _relation_distinguished_group(context, key: str = "g1") -> dict:
    base = copy.deepcopy(measure_group(context, key)["operations"][0])
    first = copy.deepcopy(base)
    second = copy.deepcopy(base)
    first["temp_id"] = "tmp_a"
    second["temp_id"] = "tmp_b"
    relation = copy.deepcopy(measure_group(context, key)["operations"][1])
    relation["subject"] = {"temp_id": "tmp_a"}
    return {"group_key": key,
            "summary": "synthetic relation-distinguished pair",
            "operations": [first, second, relation]}


def _rp04_group(context, key: str = "g1", relation_order=("a", "c")) -> dict:
    base = copy.deepcopy(measure_group(context, key)["operations"][0])
    first = copy.deepcopy(base)
    second = copy.deepcopy(base)
    third = copy.deepcopy(base)
    first["temp_id"] = "tmp_a"
    second["temp_id"] = "tmp_b"
    third["temp_id"] = "tmp_c"
    third["anchor"] = anchor(SOURCE_TEXT, "noisy")
    relation = copy.deepcopy(measure_group(context, key)["operations"][1])
    relation_a = copy.deepcopy(relation)
    relation_c = copy.deepcopy(relation)
    relation_a["subject"] = {"temp_id": "tmp_a"}
    relation_c["subject"] = {"temp_id": "tmp_c"}
    relations = {"a": relation_a, "c": relation_c}
    return {"group_key": key, "summary": "synthetic RP04 mapping",
            "operations": [first, second, third,
                           relations[relation_order[0]],
                           relations[relation_order[1]]]}


def _symmetric_relation_group(context, key: str = "g1") -> dict:
    base = copy.deepcopy(measure_group(context, key)["operations"][0])
    first = copy.deepcopy(base)
    second = copy.deepcopy(base)
    first["temp_id"] = "tmp_a"
    second["temp_id"] = "tmp_b"
    relation = copy.deepcopy(measure_group(context, key)["operations"][1])
    relation_a = copy.deepcopy(relation)
    relation_b = copy.deepcopy(relation)
    relation_a["subject"] = {"temp_id": "tmp_a"}
    relation_b["subject"] = {"temp_id": "tmp_b"}
    return {"group_key": key, "summary": "synthetic symmetric relation pair",
            "operations": [first, second, relation_a, relation_b]}


def _correct(env, source_id: str, *, base_revision: int = 1,
             text: str = "Corrected synthetic library source.") -> dict:
    return env.f.correct_capture({
        "operation_id": new_id("op"), "actor": env.owner, "domain_id": env.domain,
        "source_id": source_id, "base_revision": base_revision,
        "reason": "Synthetic library source correction",
        "original": {"encoding": "UTF-8", "language": "zh-Hans+en",
                     "normalization": "none", "text": text}})["receipt"]


def _actor(facade, owner: str, domain: str, caps) -> str:
    actor = facade.create_actor({
        "operation_id": new_id("op"), "actor": owner, "domain_id": domain,
        "actor_kind": "person", "display_label": "Synthetic library user"})["receipt"]["actor_id"]
    for cap in caps:
        facade.issue_grant({
            "operation_id": new_id("op"), "actor": owner, "domain_id": domain,
            "grantee": actor, "capability": cap})
    return actor


_TEST_RECEIPT_LIMITS = canonical.Limits(
    max_bytes=1 << 20, max_depth=32, max_object_keys=4096,
    max_list_items=100000, max_string=20000)


def _tamper_receipt(env, receipt_id: str, mutate, *,
                    recompute_digest: bool = True) -> None:
    """Synthetic-only fault injection: change a receipt body and its stored digest."""
    conn = session(env.store).conn
    trigger = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = 'receipt_immutable'"
    ).fetchone()
    if trigger is None:
        raise AssertionError("receipt immutability trigger is missing")
    conn.execute("DROP TRIGGER receipt_immutable")
    try:
        text = conn.execute(
            "SELECT receipt_canonical FROM receipt WHERE receipt_id = ?",
            (receipt_id,)).fetchone()[0]
        payload = canonical.strict_loads(text.encode("utf-8"), _TEST_RECEIPT_LIMITS)
        mutate(payload)
        new_text = canonical.canonical_text(payload)
        if recompute_digest:
            new_digest = canonical.digest("prims.admission.receipt/1", payload)
            conn.execute(
                "UPDATE receipt SET receipt_canonical = ?, receipt_digest = ? WHERE receipt_id = ?",
                (new_text, new_digest, receipt_id))
        else:
            conn.execute("UPDATE receipt SET receipt_canonical = ? WHERE receipt_id = ?",
                         (new_text, receipt_id))
    finally:
        conn.execute(trigger[0])


class _RecordingCursor:
    def __init__(self, cursor, record):
        self._cursor = cursor
        self._record = record

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is not None:
            self._record["rows"] += 1
        return row

    def fetchall(self):
        rows = self._cursor.fetchall()
        self._record["rows"] += len(rows)
        return rows

    def __iter__(self):
        for row in self._cursor:
            self._record["rows"] += 1
            yield row

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class _RecordingConnection:
    def __init__(self, conn, records):
        self._conn = conn
        self._records = records

    def execute(self, sql, params=()):
        record = {"sql": sql, "rows": 0}
        self._records.append(record)
        return _RecordingCursor(self._conn.execute(sql, params), record)

    def __getattr__(self, name):
        return getattr(self._conn, name)


@contextmanager
def _record_queries(store):
    session_handle = session(store)
    real = session_handle.conn
    records: list[dict] = []
    session_handle.conn = _RecordingConnection(real, records)
    try:
        yield records
    finally:
        session_handle.conn = real


class ObjectBrowsingTests(unittest.TestCase):
    def test_record_types_browsing_pagination_empty_and_limits(self):
        with synthetic_store("library-types", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            for i in range(3):
                kit.facade.create_record({
                    "operation_id": f"lib-specimen-{i}", "actor": owner, "domain_id": domain,
                    "catalog_version": "prims.catalog/1", "type": "specimen",
                    "label": f"Synthetic specimen {i}",
                    "attributes": {"material": "Ga2O3", "note": f"sample {i}"}})
            kit.facade.create_record({
                "operation_id": "lib-instrument", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "instrument",
                "label": "Synthetic instrument", "attributes": {"model": "SYN-1"}})
            port = LibraryReadPort(kit.facade.store)
            before = _fingerprint(kit.facade.store)

            types = port.list_record_types(owner, domain, limit=50)
            self.assertEqual(types.catalog_version, "prims.catalog/1")
            by_key = {item.type_key: item for item in types.items}
            self.assertEqual(by_key["specimen"].kind, "specimen")
            self.assertTrue(by_key["specimen"].observed_current_records)
            self.assertTrue(by_key["specimen"].active_catalog_type)
            self.assertTrue(by_key["measurement_event"].active_catalog_type)
            self.assertFalse(by_key["measurement_event"].observed_current_records)
            self.assertIn("configuration_change", by_key)
            self.assertTrue(types.coverage.complete)
            self.assertFalse(types.coverage.truncated)

            first_types = port.list_record_types(owner, domain, limit=2)
            self.assertEqual(len(first_types.items), 2)
            self.assertTrue(first_types.coverage.has_more)
            self.assertFalse(first_types.coverage.complete)
            self.assertIsInstance(first_types.next_cursor, TypeCursor)
            second_types = port.list_record_types(
                owner, domain, after=first_types.next_cursor, limit=2)
            self.assertEqual(len(second_types.items), 2)
            self.assertFalse(second_types.coverage.has_more)
            self.assertTrue(second_types.coverage.complete)
            keys = [item.type_key for item in first_types.items + second_types.items]
            self.assertEqual(keys, sorted(keys))
            self.assertEqual(len(set(keys)), 4)

            page1 = port.browse_records(owner, domain, type_key="specimen", limit=2)
            self.assertEqual(len(page1.items), 2)
            self.assertTrue(page1.coverage.has_more)
            self.assertTrue(page1.coverage.truncated)
            self.assertIsInstance(page1.next_cursor, RecordCursor)
            self.assertTrue(all(item.type_key == "specimen" for item in page1.items))
            self.assertTrue(all(item.attributes.get("material") == "Ga2O3"
                                for item in page1.items))
            page2 = port.browse_records(owner, domain, type_key="specimen",
                                        after=page1.next_cursor, limit=2)
            self.assertEqual(len(page2.items), 1)
            self.assertTrue(page2.coverage.complete)
            labels = [item.label for item in page1.items + page2.items]
            self.assertEqual(len(labels), 3)
            self.assertEqual(len(set(item.record_id for item in page1.items
                                     + page2.items)), 3)
            self.assertEqual([item.label for item in page2.items],
                             ["Synthetic specimen 2"])
            self.assertEqual(page2.items[0].current_revision, 1)

            instruments = port.browse_records(owner, domain, type_key="instrument")
            self.assertEqual([item.label for item in instruments.items],
                             ["Synthetic instrument"])
            empty = port.browse_records(owner, domain, type_key="measurement_event")
            self.assertEqual(empty.items, ())
            self.assertTrue(empty.coverage.complete)
            self.assertFalse(empty.coverage.has_more)

            for bad in (0, 201):
                with self.assertRaises(PrimsError) as cm:
                    port.browse_records(owner, domain, limit=bad)
                self.assertEqual(cm.exception.code, "QRY_INVALID")
            with self.assertRaises(PrimsError) as cm:
                port.browse_records(owner, domain, type_key="not_a_catalog_type")
            self.assertEqual(cm.exception.code, "QRY_INVALID")
            with self.assertRaises(PrimsError) as cm:
                port.list_record_types(owner, domain, after=TypeCursor(42))
            self.assertEqual(cm.exception.code, "QRY_INVALID")
            self.assertEqual(_fingerprint(kit.facade.store), before)


class RelationAndSourceTests(unittest.TestCase):
    def test_relationship_direction_evidence_pagination_and_no_label_inference(self):
        with l1_env("library-relations") as env:
            joint.install_integration_catalog(env)
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [measure_group(c, "g1")])
            batch = joint.open_batch(env, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approval = joint.decide(env, result["proposal_id"], 1, group)["approval"]["approval_id"]
            receipt = joint.admit(env, result["proposal_id"], 1, group, approval)["receipt"]
            measurement = receipt["records"][0]["record_id"]
            other = env.create_record("Specimen BETA", "specimen")["record_id"]
            port = LibraryReadPort(env.store)
            before = _fingerprint(env.store)
            catalog_types = {item.type_key for item in port.list_record_types(
                env.owner, env.domain, limit=50).items}
            self.assertIn("measurement_event", catalog_types)
            self.assertIn("configuration_revision", catalog_types)

            outgoing = port.list_record_relations(env.owner, env.domain, measurement,
                                                  direction="outgoing", limit=10)
            self.assertEqual(len(outgoing.items), 2)
            self.assertTrue(outgoing.coverage.complete)
            self.assertEqual({item.rel_type for item in outgoing.items},
                             {"measured_specimen", "used_instrument"})
            self.assertTrue(all(item.direction == "outgoing" for item in outgoing.items))
            self.assertTrue(all(item.subject.record_id == measurement for item in outgoing.items))
            self.assertTrue(all(item.object.available for item in outgoing.items))
            labels = {item.object.label for item in outgoing.items}
            self.assertEqual(labels, {"Specimen BETA", "Instrument ALPHA"})
            for item in outgoing.items:
                self.assertTrue(item.is_current)
                self.assertEqual(item.evidence[0].path, "$assertion")
                self.assertEqual(item.evidence[0].source_revision, 1)
                self.assertEqual(item.operation_anchors[0].path, "$assertion")
                self.assertEqual(item.operation_anchors[0].source_revision, 1)
                self.assertTrue(item.qualifiers.get("role"))

            first = port.list_record_relations(env.owner, env.domain, measurement,
                                               direction="outgoing", limit=1)
            self.assertEqual(len(first.items), 1)
            self.assertTrue(first.coverage.has_more)
            second = port.list_record_relations(
                env.owner, env.domain, measurement, direction="outgoing",
                after=first.next_cursor, limit=1)
            self.assertEqual(len(second.items), 1)
            self.assertFalse(second.coverage.has_more)
            self.assertEqual({first.items[0].relation_id, second.items[0].relation_id},
                             {item["relation_id"] for item in receipt["relations"]})

            relation_views = [env.f.get_relation(
                actor=env.owner, domain_id=env.domain, relation_id=item["relation_id"])
                for item in receipt["relations"]]
            specimen_id = next(view["object"]["record_id"] for view in relation_views
                               if view["rel_type"] == "measured_specimen")
            incoming = port.list_record_relations(env.owner, env.domain, specimen_id,
                                                  direction="incoming")
            self.assertEqual(len(incoming.items), 1)
            self.assertEqual(incoming.items[0].direction, "incoming")
            self.assertEqual(incoming.items[0].rel_type, "measured_specimen")
            self.assertEqual(incoming.items[0].subject.record_id, measurement)
            self.assertEqual(incoming.items[0].object.record_id, specimen_id)
            specimen_out = port.list_record_relations(
                env.owner, env.domain, specimen_id, direction="outgoing")
            self.assertEqual(specimen_out.items, ())
            self.assertTrue(specimen_out.coverage.complete)

            no_inference = port.list_record_relations(env.owner, env.domain, other)
            self.assertEqual(no_inference.items, ())
            self.assertTrue(no_inference.coverage.complete)
            with self.assertRaises(PrimsError) as cm:
                port.list_record_relations(env.owner, env.domain, measurement,
                                           direction="sideways")
            self.assertEqual(cm.exception.code, "QRY_INVALID")
            self.assertEqual(_fingerprint(env.store), before)

    def test_reverse_source_lookup_exact_revisions_pagination_and_later_revision(self):
        with l1_env("library-source") as env:
            cap, ack, result, ctx, receipts = _admit_two(env)
            source_id = cap["source_id"]
            record_ids = {receipt["records"][0]["record_id"] for receipt in receipts}
            relation_ids = {item["relation_id"] for receipt in receipts
                            for item in receipt["relations"]}
            self.assertEqual(len(record_ids), 2)
            self.assertEqual(len(relation_ids), 4)
            port = LibraryReadPort(env.store)
            before = _fingerprint(env.store)

            first = port.list_source_records(env.owner, env.domain, source_id, 1, limit=1)
            self.assertEqual(len(first.items), 1)
            self.assertTrue(first.coverage.has_more)
            self.assertEqual(first.source_revision, 1)
            self.assertEqual(first.source_latest_revision, 1)
            self.assertTrue(first.source_is_current)
            second = port.list_source_records(
                env.owner, env.domain, source_id, 1, after=first.next_cursor, limit=1)
            self.assertEqual(len(second.items), 1)
            self.assertFalse(second.coverage.has_more)
            self.assertTrue(second.coverage.complete)
            self.assertEqual({first.items[0].record_id, second.items[0].record_id},
                             record_ids)
            for item in first.items + second.items:
                self.assertTrue(item.available)
                self.assertEqual(item.record_revision, 1)
                self.assertEqual(item.current_revision, 1)
                self.assertTrue(item.is_current)
                self.assertEqual(item.record_status, "admitted")
                self.assertEqual(item.evidence[0].source_id, source_id)
                self.assertEqual(item.evidence[0].source_revision, 1)
                self.assertEqual(item.operation_anchors[0].source_revision, 1)

            rel_first = port.list_source_relations(env.owner, env.domain, source_id, 1, limit=2)
            self.assertEqual(len(rel_first.items), 2)
            self.assertTrue(rel_first.coverage.has_more)
            rel_second = port.list_source_relations(
                env.owner, env.domain, source_id, 1, after=rel_first.next_cursor, limit=2)
            self.assertEqual(len(rel_second.items), 2)
            self.assertFalse(rel_second.coverage.has_more)
            self.assertEqual({item.relation_id for item in rel_first.items
                              + rel_second.items}, relation_ids)
            for item in rel_first.items + rel_second.items:
                self.assertIsNone(item.direction)
                self.assertEqual(item.revision, 1)
                self.assertTrue(item.subject.available and item.object.available)
                self.assertTrue(item.evidence)
                self.assertTrue(item.operation_anchors)

            first_record = first.items[0]
            related = port.list_record_relations(
                env.owner, env.domain, first_record.record_id, direction="outgoing")
            self.assertEqual({item.object.label for item in related.items},
                             {"Specimen BETA", "Instrument ALPHA"})
            self.assertEqual(_fingerprint(env.store), before)

            _correct(env, source_id)
            after_correction = _fingerprint(env.store)
            old_records = port.list_source_records(env.owner, env.domain, source_id, 1, limit=10)
            self.assertFalse(old_records.source_is_current)
            self.assertEqual(old_records.source_latest_revision, 2)
            self.assertEqual({item.record_id for item in old_records.items}, record_ids)
            self.assertTrue(all(item.evidence[0].source_revision == 1
                                for item in old_records.items))
            new_records = port.list_source_records(env.owner, env.domain, source_id, 2)
            self.assertEqual(new_records.items, ())
            self.assertTrue(new_records.source_is_current)
            self.assertEqual(new_records.source_latest_revision, 2)
            old_relations = port.list_source_relations(
                env.owner, env.domain, source_id, 1, limit=10)
            self.assertEqual({item.relation_id for item in old_relations.items}, relation_ids)
            self.assertTrue(all(item.operation_anchors[0].source_revision == 1
                                for item in old_relations.items))
            new_relations = port.list_source_relations(env.owner, env.domain, source_id, 2)
            self.assertEqual(new_relations.items, ())
            self.assertEqual(_fingerprint(env.store), after_correction)

    def test_record_revision_source_references_distinguish_later_source_revision(self):
        with l1_env("library-source-refs") as env:
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [measure_group(c, "g1")])
            batch = joint.open_batch(env, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approval = joint.decide(env, result["proposal_id"], 1, group)["approval"]["approval_id"]
            receipt = joint.admit(env, result["proposal_id"], 1, group, approval)["receipt"]
            record_id = receipt["records"][0]["record_id"]
            _correct(env, cap["source_id"])
            port = LibraryReadPort(env.store)
            revisions = port.list_record_revisions(env.owner, env.domain, record_id)
            self.assertEqual(len(revisions.items), 1)
            state = revisions.items[0]
            self.assertTrue(state.is_current)
            self.assertTrue(state.source_references)
            self.assertTrue(all(ref.source_id == cap["source_id"] and
                                ref.source_revision == 1 and
                                ref.latest_source_revision == 2 and
                                not ref.is_latest_source_revision
                                for ref in state.source_references))


class AdmissionAndHistoryTests(unittest.TestCase):
    def test_admission_history_durable_after_reopen_and_group_filter(self):
        with l1_env("library-admissions") as env:
            cap, ack, result, ctx, receipts = _admit_two(env)
            expected = {receipt["receipt_id"]: receipt for receipt in receipts}
            env.f = env.kit.reopen()
            env.store = env.f.store
            port = LibraryReadPort(env.store)
            history = port.list_admission_history(env.owner, env.domain, limit=50)
            self.assertEqual(len(history.items), 2)
            self.assertTrue(history.coverage.complete)
            self.assertEqual({item.receipt_id for item in history.items}, set(expected))
            for item in history.items:
                receipt = expected[item.receipt_id]
                self.assertEqual(item.receipt_schema, "prims.admission.receipt/1")
                self.assertEqual(item.operation_id, receipt["operation_id"])
                self.assertEqual(item.commit_seq, receipt["commit_seq"])
                self.assertEqual({link.record_id for link in item.records},
                                 {link["record_id"] for link in receipt["records"]})
                self.assertEqual({link.relation_id for link in item.relations},
                                 {link["relation_id"] for link in receipt["relations"]})
                self.assertEqual(item.proposal_id, receipt["proposal"]["proposal_id"])
                self.assertEqual(item.group_id, receipt["proposal"]["group_id"])
                self.assertEqual(item.group_key, receipt["proposal"]["group_key"])
                self.assertEqual(item.approval_id, receipt["proposal"]["approval_id"])
                self.assertEqual(len(item.source_links), len(receipt["source_links"]))
                self.assertTrue(item.source_links)
                self.assertTrue(item.unanchored_evidence)

            group_id = receipts[0]["proposal"]["group_id"]
            filtered = port.list_admission_history(env.owner, env.domain,
                                                   group_id=group_id, limit=50)
            self.assertEqual([item.group_id for item in filtered.items], [group_id])
            missing_group = port.list_admission_history(
                env.owner, env.domain, group_id=new_id("grp"), limit=50)
            self.assertEqual(missing_group.items, ())
            self.assertTrue(missing_group.coverage.complete)

            page1 = port.list_admission_history(env.owner, env.domain, limit=1)
            self.assertEqual(len(page1.items), 1)
            self.assertTrue(page1.coverage.has_more)
            self.assertIsInstance(page1.next_cursor, AdmissionCursor)
            page2 = port.list_admission_history(
                env.owner, env.domain, after=page1.next_cursor, limit=1)
            self.assertEqual(len(page2.items), 1)
            self.assertFalse(page2.coverage.has_more)
            self.assertEqual({page1.items[0].receipt_id, page2.items[0].receipt_id},
                             set(expected))
            before = _fingerprint(env.store)
            port.list_admission_history(env.owner, env.domain, limit=50)
            self.assertEqual(_fingerprint(env.store), before)

    def test_current_and_historical_record_revisions_are_distinct(self):
        with synthetic_store("library-history", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            created = kit.facade.create_record({
                "operation_id": "lib-history-create", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "specimen",
                "label": "Synthetic specimen v1",
                "attributes": {"material": "Ga2O3", "note": "version one"}})["receipt"]
            record_id = created["record_id"]
            kit.facade.revise_record({
                "operation_id": "lib-history-revise", "actor": owner, "domain_id": domain,
                "record_id": record_id, "base_revision": 1,
                "reason": "Synthetic library revision",
                "label": "Synthetic specimen v2",
                "attributes": {"material": "Al2O3", "note": "version two"}})
            port = LibraryReadPort(kit.facade.store)
            before = _fingerprint(kit.facade.store)
            manual_source = port.list_source_records(
                owner, domain, created["source_id"], 1)
            self.assertEqual([item.record_id for item in manual_source.items], [record_id])
            self.assertTrue(manual_source.items[0].available)
            self.assertTrue(manual_source.items[0].evidence)
            current = port.browse_records(owner, domain, type_key="specimen")
            self.assertEqual(len(current.items), 1)
            self.assertEqual(current.items[0].label, "Synthetic specimen v2")
            self.assertEqual(current.items[0].current_revision, 2)

            first = port.list_record_revisions(owner, domain, record_id, limit=1)
            self.assertEqual(first.current_revision, 2)
            self.assertEqual(len(first.items), 1)
            self.assertFalse(first.items[0].is_current)
            self.assertEqual(first.items[0].revision, 1)
            self.assertEqual(first.items[0].label, "Synthetic specimen v1")
            self.assertEqual(first.items[0].attributes["material"], "Ga2O3")
            self.assertTrue(first.coverage.has_more)
            second = port.list_record_revisions(
                owner, domain, record_id, after=first.next_cursor, limit=1)
            self.assertEqual(len(second.items), 1)
            self.assertTrue(second.items[0].is_current)
            self.assertEqual(second.items[0].revision, 2)
            self.assertEqual(second.items[0].label, "Synthetic specimen v2")
            self.assertEqual(second.items[0].attributes["material"], "Al2O3")
            self.assertTrue(second.coverage.complete)
            self.assertEqual(_fingerprint(kit.facade.store), before)

            with self.assertRaises(PrimsError) as cm:
                port.list_record_revisions(owner, domain, record_id,
                                           after=RevisionCursor(0))
            self.assertEqual(cm.exception.code, "QRY_INVALID")


class BoundaryAndAuthorityTests(unittest.TestCase):
    def test_cross_domain_unauthorized_revocation_and_readonly(self):
        with l1_env("library-authority") as env:
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [measure_group(c, "g1")])
            batch = joint.open_batch(env, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approval = joint.decide(env, result["proposal_id"], 1, group)["approval"]["approval_id"]
            receipt = joint.admit(env, result["proposal_id"], 1, group, approval)["receipt"]
            port = LibraryReadPort(env.store)

            actor = _actor(env.f, env.owner, env.domain, ("read",))
            self.assertTrue(port.list_record_types(actor, env.domain).items)
            env.f.revoke_grant({"operation_id": new_id("op"), "actor": env.owner,
                                "domain_id": env.domain, "grantee": actor,
                                "capability": "read"})
            for call in (
                    lambda: port.list_record_types(actor, env.domain),
                    lambda: port.browse_records(actor, env.domain),
                    lambda: port.list_record_relations(actor, env.domain,
                                                       receipt["records"][0]["record_id"]),
                    lambda: port.list_record_revisions(actor, env.domain,
                                                       receipt["records"][0]["record_id"]),
                    lambda: port.list_source_records(actor, env.domain,
                                                     cap["source_id"], 1),
                    lambda: port.list_source_relations(actor, env.domain,
                                                       cap["source_id"], 1),
                    lambda: port.list_admission_history(actor, env.domain)):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")

            d2 = env.f.create_domain({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "label": "Synthetic Library Domain Two"
            })["receipt"]["created_domain_id"]
            source2 = env.f.capture_source({
                "capture_operation_id": new_id("op"), "actor": env.owner,
                "domain_id": d2, "channel": "quick_note",
                "captured_at": "2026-12-11T09:30:00+09:00",
                "original": {"encoding": "UTF-8", "language": "en",
                             "normalization": "none", "text": "Other-domain source."}}
            )["receipt"]["source_id"]
            record2 = env.f.create_record({
                "operation_id": new_id("op"), "actor": env.owner, "domain_id": d2,
                "catalog_version": env.catalog_version(), "type": "specimen",
                "label": "Other-domain specimen", "attributes": {"material": "Si"}}
            )["receipt"]["record_id"]
            before = _fingerprint(env.store)
            for call in (
                    lambda: port.list_record_relations(env.owner, env.domain, record2),
                    lambda: port.list_record_revisions(env.owner, env.domain, record2),
                    lambda: port.list_source_records(env.owner, env.domain, source2, 1),
                    lambda: port.list_source_relations(env.owner, env.domain, source2, 1)):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")

            for call in (
                    lambda: port.list_record_types(env.owner, env.domain, limit=0),
                    lambda: port.list_record_types(env.owner, env.domain, limit=201),
                    lambda: port.browse_records(env.owner, env.domain, limit=0),
                    lambda: port.browse_records(env.owner, env.domain,
                                                after=RecordCursor(0, "not-an-id")),
                    lambda: port.list_source_records(env.owner, env.domain,
                                                     cap["source_id"], 1,
                                                     after=SourceCursor("not-an-id", 1))):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "QRY_INVALID")

            self.assertEqual(_fingerprint(env.store), before)
            self.assertEqual(port.list_admission_history(env.owner, env.domain).items[0].receipt_id,
                             receipt["receipt_id"])


class AdmissionIntegrityTests(unittest.TestCase):
    def test_receipt_digest_and_required_evidence_collections_fail_closed(self):
        cases = (
            ("digest", "library-receipt-digest",
             lambda payload: payload["records"][0].__setitem__("revision", "1"), False),
            ("empty_links", "library-receipt-empty",
             lambda payload: payload.__setitem__("source_links", []), True),
            ("missing", "library-receipt-missing",
             lambda payload: payload.pop("unanchored_evidence"), True),
        )
        for name, label, mutate, recompute in cases:
            with self.subTest(case=name):
                with l1_env(label) as env:
                    cap, receipt = _admit_one(env)
                    _tamper_receipt(env, receipt["receipt_id"], mutate,
                                    recompute_digest=recompute)
                    with self.assertRaises(PrimsError) as cm:
                        LibraryReadPort(env.store).list_admission_history(
                            env.owner, env.domain)
                    self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

    def test_receipt_nested_field_typing_is_strict(self):
        with l1_env("library-receipt-typing") as env:
            cap, receipt = _admit_one(env)
            _tamper_receipt(
                env, receipt["receipt_id"],
                lambda payload: payload["records"][0].__setitem__("revision", "1"))
            with self.assertRaises(PrimsError) as cm:
                LibraryReadPort(env.store).list_admission_history(env.owner, env.domain)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

    def test_receipt_admission_binding_is_checked_beyond_digest(self):
        with l1_env("library-receipt-binding") as env:
            cap, receipt = _admit_one(env)
            replacement = new_id("appr")
            _tamper_receipt(
                env, receipt["receipt_id"],
                lambda payload: payload["proposal"].__setitem__(
                    "approval_id", replacement))
            with self.assertRaises(PrimsError) as cm:
                LibraryReadPort(env.store).list_admission_history(env.owner, env.domain)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

    def test_receipt_nested_target_authorization_is_enforced_without_disclosure(self):
        with l1_env("library-receipt-nested-record") as env:
            cap, receipt = _admit_one(env)
            d2 = env.f.create_domain({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "label": "Synthetic Receipt Domain Two"
            })["receipt"]["created_domain_id"]
            protected = env.f.create_record({
                "operation_id": new_id("op"), "actor": env.owner, "domain_id": d2,
                "catalog_version": env.catalog_version(), "type": "specimen",
                "label": "Protected other-domain record", "attributes": {"material": "Si"}
            })["receipt"]["record_id"]
            _tamper_receipt(
                env, receipt["receipt_id"],
                lambda payload: payload["records"][0].__setitem__("record_id", protected))
            with self.assertRaises(PrimsError) as cm:
                LibraryReadPort(env.store).list_admission_history(env.owner, env.domain)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
            rendered = str(cm.exception) + repr(cm.exception.as_dict())
            self.assertNotIn(protected, rendered)
            self.assertNotIn(d2, rendered)

        with l1_env("library-receipt-nested-source-link") as env:
            cap, receipt = _admit_one(env)
            d2 = env.f.create_domain({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "label": "Synthetic Receipt Link Domain Two"
            })["receipt"]["created_domain_id"]
            protected = env.f.create_record({
                "operation_id": new_id("op"), "actor": env.owner, "domain_id": d2,
                "catalog_version": env.catalog_version(), "type": "specimen",
                "label": "Protected other-domain link target", "attributes": {"material": "Si"}
            })["receipt"]["record_id"]

            def mutate(payload):
                for link in payload["source_links"]:
                    if link["target_kind"] == "record":
                        link["target_id"] = protected
                        break

            _tamper_receipt(env, receipt["receipt_id"], mutate)
            with self.assertRaises(PrimsError) as cm:
                LibraryReadPort(env.store).list_admission_history(env.owner, env.domain)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
            rendered = str(cm.exception) + repr(cm.exception.as_dict())
            self.assertNotIn(protected, rendered)
            self.assertNotIn(d2, rendered)

    def test_historical_receipt_remains_readable_after_later_changes(self):
        with l1_env("library-receipt-history") as env:
            cap, receipt = _admit_one(env)
            record_id = receipt["records"][0]["record_id"]
            env.f.revise_record({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "record_id": record_id,
                "base_revision": 1, "reason": "Synthetic later revision",
                "label": "Revised admitted measurement", "attributes": {}})
            _correct(env, cap["source_id"])
            history = LibraryReadPort(env.store).list_admission_history(
                env.owner, env.domain)
            self.assertEqual(len(history.items), 1)
            item = history.items[0]
            self.assertEqual(item.receipt_id, receipt["receipt_id"])
            self.assertEqual(item.records[0].record_id, record_id)
            self.assertEqual(item.records[0].revision, 1)
            self.assertEqual(item.source_links[0].target_id, record_id)

    def test_receipt_temp_id_mapping_uses_approved_group_and_fails_on_reopen(self):
        with l1_env("library-temp-map") as env:
            cap, receipt = _admit_one(env)
            d2 = env.f.create_domain({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "label": "Synthetic Temp Map Domain Two"
            })["receipt"]["created_domain_id"]
            protected = env.f.create_record({
                "operation_id": new_id("op"), "actor": env.owner, "domain_id": d2,
                "catalog_version": env.catalog_version(), "type": "specimen",
                "label": "Protected temp-map record", "attributes": {"material": "Si"}
            })["receipt"]["record_id"]
            group_id = receipt["proposal"]["group_id"]
            _tamper_receipt(
                env, receipt["receipt_id"],
                lambda payload: payload["records"][0].__setitem__("temp_id", protected))
            port = LibraryReadPort(env.store)
            for call in (
                    lambda: port.list_admission_history(env.owner, env.domain),
                    lambda: port.list_admission_history(
                        env.owner, env.domain, group_id=group_id)):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                rendered = str(cm.exception) + repr(cm.exception.as_dict())
                self.assertNotIn(protected, rendered)
                self.assertNotIn(d2, rendered)

            durable = _durable_fingerprint(env.store)
            _reopen_readonly(env)
            self.assertEqual(_durable_fingerprint(env.store), durable)
            port = LibraryReadPort(env.store)
            before = _fingerprint(env.store)
            for call in (
                    lambda: port.list_admission_history(env.owner, env.domain),
                    lambda: port.list_admission_history(
                        env.owner, env.domain, group_id=group_id)):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                rendered = str(cm.exception) + repr(cm.exception.as_dict())
                self.assertNotIn(protected, rendered)
                self.assertNotIn(d2, rendered)
            self.assertEqual(_fingerprint(env.store), before)

    def test_receipt_target_field_types_are_checked_before_membership(self):
        cases = (
            ("source-kind", "rp02-sk",
             lambda payload: payload["source_links"][0].__setitem__(
                 "target_kind", ["record"])),
            ("source-id", "rp02-si",
             lambda payload: payload["source_links"][0].__setitem__(
                 "target_id", {"placeholder": "record"})),
            ("unanchored-kind", "rp02-uk",
             lambda payload: payload["unanchored_evidence"][0].__setitem__(
                 "target_kind", ["record"])),
            ("unanchored-id", "rp02-ui",
             lambda payload: payload["unanchored_evidence"][0].__setitem__(
                 "target_id", {"placeholder": "record"})),
        )
        for name, label, mutate in cases:
            with self.subTest(case=name):
                with l1_env(label) as env:
                    cap, receipt = _admit_one(env)
                    _tamper_receipt(env, receipt["receipt_id"], mutate)
                    with self.assertRaises(PrimsError) as cm:
                        LibraryReadPort(env.store).list_admission_history(
                            env.owner, env.domain)
                    self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                    rendered = str(cm.exception) + repr(cm.exception.as_dict())
                    self.assertNotIn("unhashable", rendered)

    def test_receipt_temp_id_mapping_rejects_swap_between_created_records(self):
        with l1_env("library-temp-swap") as env:
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [_two_create_group(c, "g1")])
            batch = joint.open_batch(env, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approval_id = joint.decide(
                env, result["proposal_id"], 1, group)["approval"]["approval_id"]
            receipt = joint.admit(
                env, result["proposal_id"], 1, group, approval_id)["receipt"]
            self.assertEqual(
                {item["temp_id"] for item in receipt["records"]},
                {"tmp_m", "tmp_c"})

            def swap(payload):
                first, second = payload["records"][0], payload["records"][1]
                first["temp_id"], second["temp_id"] = (
                    second["temp_id"], first["temp_id"])

            _tamper_receipt(env, receipt["receipt_id"], swap)
            with self.assertRaises(PrimsError) as cm:
                LibraryReadPort(env.store).list_admission_history(
                    env.owner, env.domain)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

    def test_readonly_reopen_preserves_global_group_history_and_fingerprint(self):
        with l1_env("library-rp02-positive") as env:
            cap, receipt = _admit_one(env)
            record_id = receipt["records"][0]["record_id"]
            env.f.revise_record({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "record_id": record_id,
                "base_revision": 1, "reason": "Synthetic later revision",
                "label": "Revised admission positive control", "attributes": {}})
            _correct(env, cap["source_id"])
            durable = _durable_fingerprint(env.store)
            _reopen_readonly(env)
            self.assertEqual(_durable_fingerprint(env.store), durable)
            before = _fingerprint(env.store)
            port = LibraryReadPort(env.store)
            global_page = port.list_admission_history(env.owner, env.domain)
            group_page = port.list_admission_history(
                env.owner, env.domain,
                group_id=receipt["proposal"]["group_id"])
            self.assertEqual([item.receipt_id for item in global_page.items],
                             [receipt["receipt_id"]])
            self.assertEqual([item.receipt_id for item in group_page.items],
                             [receipt["receipt_id"]])
            self.assertEqual(global_page.items[0].records[0].record_id, record_id)
            self.assertEqual(global_page.items[0].records[0].revision, 1)
            self.assertEqual(_fingerprint(env.store), before)

    def test_ambiguous_creates_refuse_both_assignments_global_group_and_reopen(self):
        for assignment, label in (("valid", "rp03-ambiguous-valid"),
                                  ("exchanged", "rp03-ambiguous-swap")):
            with self.subTest(assignment=assignment):
                with l1_env(label) as env:
                    cap, ack, result, ctx = joint.commit_response(
                        env, lambda c: [_indistinguishable_group(c, "g1")])
                    batch = joint.open_batch(env, ack["request_id"])
                    group = joint.group_of(batch, "g1")
                    approval_id = joint.decide(
                        env, result["proposal_id"], 1, group)["approval"]["approval_id"]
                    receipt = joint.admit(
                        env, result["proposal_id"], 1, group, approval_id)["receipt"]
                    group_id = receipt["proposal"]["group_id"]
                    record_ids = {item["record_id"] for item in receipt["records"]}
                    self.assertEqual(
                        {item["temp_id"] for item in receipt["records"]},
                        {"tmp_a", "tmp_b"})
                    if assignment == "exchanged":
                        def swap(payload):
                            first, second = payload["records"][0], payload["records"][1]
                            first["temp_id"], second["temp_id"] = (
                                second["temp_id"], first["temp_id"])
                        _tamper_receipt(env, receipt["receipt_id"], swap)

                    port = LibraryReadPort(env.store)
                    for call in (
                            lambda: port.list_admission_history(env.owner, env.domain),
                            lambda: port.list_admission_history(
                                env.owner, env.domain, group_id=group_id)):
                        with self.assertRaises(PrimsError) as cm:
                            call()
                        self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                        rendered = str(cm.exception) + repr(cm.exception.as_dict())
                        self.assertNotIn(cap["source_id"], rendered)
                        self.assertNotIn(env.domain, rendered)
                        for record_id in record_ids:
                            self.assertNotIn(record_id, rendered)

                    for item in receipt["records"]:
                        env.f.revise_record({
                            "operation_id": new_id("op"), "actor": env.owner,
                            "domain_id": env.domain, "record_id": item["record_id"],
                            "base_revision": 1, "reason": "Synthetic later ambiguity check",
                            "label": f"Ambiguous later {item['temp_id']}",
                            "attributes": {}})
                    _correct(env, cap["source_id"])
                    durable = _durable_fingerprint(env.store)
                    _reopen_readonly(env)
                    self.assertEqual(_durable_fingerprint(env.store), durable)
                    before = _fingerprint(env.store)
                    port = LibraryReadPort(env.store)
                    for call in (
                            lambda: port.list_admission_history(env.owner, env.domain),
                            lambda: port.list_admission_history(
                                env.owner, env.domain, group_id=group_id)):
                        with self.assertRaises(PrimsError) as cm:
                            call()
                        self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                        rendered = str(cm.exception) + repr(cm.exception.as_dict())
                        for record_id in record_ids:
                            self.assertNotIn(record_id, rendered)
                    self.assertEqual(_fingerprint(env.store), before)

    def test_ambiguous_receipt_refuses_mixed_page_but_unaffected_page_succeeds(self):
        with l1_env("rp03-mixed-page") as env:
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [measure_group(c, "g1"),
                                _indistinguishable_group(c, "g2")])
            batch = joint.open_batch(env, ack["request_id"])
            receipts = []
            for key in ("g1", "g2"):
                group = joint.group_of(batch, key)
                approval_id = joint.decide(
                    env, result["proposal_id"], 1, group)["approval"]["approval_id"]
                receipts.append(joint.admit(
                    env, result["proposal_id"], 1, group, approval_id)["receipt"])
            unambiguous_group = receipts[0]["proposal"]["group_id"]
            ambiguous_group = receipts[1]["proposal"]["group_id"]
            port = LibraryReadPort(env.store)
            with self.assertRaises(PrimsError) as cm:
                port.list_admission_history(env.owner, env.domain, limit=2)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
            with self.assertRaises(PrimsError) as cm:
                port.list_admission_history(
                    env.owner, env.domain, group_id=ambiguous_group)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
            unaffected = port.list_admission_history(
                env.owner, env.domain, group_id=unambiguous_group)
            self.assertEqual([item.receipt_id for item in unaffected.items],
                             [receipts[0]["receipt_id"]])
            first = port.list_admission_history(env.owner, env.domain, limit=1)
            self.assertEqual([item.receipt_id for item in first.items],
                             [receipts[0]["receipt_id"]])
            out = next(iter(first.items), None)
            self.assertIsNotNone(out)
            with self.assertRaises(PrimsError) as cm:
                port.list_admission_history(
                    env.owner, env.domain, after=first.next_cursor, limit=1)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

            durable = _durable_fingerprint(env.store)
            _reopen_readonly(env)
            self.assertEqual(_durable_fingerprint(env.store), durable)
            before = _fingerprint(env.store)
            port = LibraryReadPort(env.store)
            with self.assertRaises(PrimsError) as cm:
                port.list_admission_history(env.owner, env.domain, limit=2)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
            unaffected = port.list_admission_history(
                env.owner, env.domain, group_id=unambiguous_group)
            self.assertEqual([item.receipt_id for item in unaffected.items],
                             [receipts[0]["receipt_id"]])
            self.assertEqual(_fingerprint(env.store), before)

    def test_distinguishable_pair_remains_provable_after_later_revisions(self):
        with l1_env("rp03-distinct-pair") as env:
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [_anchor_distinct_group(c, "g1")])
            batch = joint.open_batch(env, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approval_id = joint.decide(
                env, result["proposal_id"], 1, group)["approval"]["approval_id"]
            receipt = joint.admit(
                env, result["proposal_id"], 1, group, approval_id)["receipt"]
            self.assertEqual(
                {item["temp_id"] for item in receipt["records"]},
                {"tmp_a", "tmp_b"})
            for item in receipt["records"]:
                env.f.revise_record({
                    "operation_id": new_id("op"), "actor": env.owner,
                    "domain_id": env.domain, "record_id": item["record_id"],
                    "base_revision": 1, "reason": "Synthetic later distinction",
                    "label": f"Distinguishable later {item['temp_id']}",
                    "attributes": {}})
            _correct(env, cap["source_id"])
            port = LibraryReadPort(env.store)
            global_page = port.list_admission_history(env.owner, env.domain)
            group_page = port.list_admission_history(
                env.owner, env.domain,
                group_id=receipt["proposal"]["group_id"])
            self.assertEqual([item.receipt_id for item in global_page.items],
                             [receipt["receipt_id"]])
            self.assertEqual([item.receipt_id for item in group_page.items],
                             [receipt["receipt_id"]])

            def swap(payload):
                first, second = payload["records"][0], payload["records"][1]
                first["temp_id"], second["temp_id"] = (
                    second["temp_id"], first["temp_id"])

            _tamper_receipt(env, receipt["receipt_id"], swap)
            with self.assertRaises(PrimsError) as cm:
                port.list_admission_history(env.owner, env.domain)
            self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

    def test_indistinguishable_pair_with_relation_is_provable_and_swap_refused(self):
        with l1_env("rp03-relation-pair") as env:
            cap, ack, result, ctx = joint.commit_response(
                env, lambda c: [_relation_distinguished_group(c, "g1")])
            batch = joint.open_batch(env, ack["request_id"])
            group = joint.group_of(batch, "g1")
            approval_id = joint.decide(
                env, result["proposal_id"], 1, group)["approval"]["approval_id"]
            receipt = joint.admit(
                env, result["proposal_id"], 1, group, approval_id)["receipt"]
            self.assertEqual(
                {item["temp_id"] for item in receipt["records"]},
                {"tmp_a", "tmp_b"})
            self.assertEqual(len(receipt["relations"]), 1)
            port = LibraryReadPort(env.store)
            global_page = port.list_admission_history(env.owner, env.domain)
            group_page = port.list_admission_history(
                env.owner, env.domain,
                group_id=receipt["proposal"]["group_id"])
            self.assertEqual([item.receipt_id for item in global_page.items],
                             [receipt["receipt_id"]])
            self.assertEqual([item.receipt_id for item in group_page.items],
                             [receipt["receipt_id"]])

            def swap(payload):
                first, second = payload["records"][0], payload["records"][1]
                first["temp_id"], second["temp_id"] = (
                    second["temp_id"], first["temp_id"])

            _tamper_receipt(env, receipt["receipt_id"], swap)
            for call in (
                    lambda: port.list_admission_history(env.owner, env.domain),
                    lambda: port.list_admission_history(
                        env.owner, env.domain,
                        group_id=receipt["proposal"]["group_id"])):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")

    def test_relation_candidate_filtering_preserves_rp04_mapping_after_reopen(self):
        for order in (("a", "c"), ("c", "a")):
            with self.subTest(relation_order=order):
                with l1_env(f"rp04-map-{order[0]}{order[1]}") as env:
                    cap, ack, result, ctx = joint.commit_response(
                        env, lambda c: [_rp04_group(c, "g1", order)])
                    batch = joint.open_batch(env, ack["request_id"])
                    group = joint.group_of(batch, "g1")
                    approval_id = joint.decide(
                        env, result["proposal_id"], 1, group)["approval"]["approval_id"]
                    receipt = joint.admit(
                        env, result["proposal_id"], 1, group, approval_id)["receipt"]
                    expected = {item["temp_id"]: item["record_id"]
                                for item in receipt["records"]}
                    self.assertEqual(set(expected), {"tmp_a", "tmp_b", "tmp_c"})
                    self.assertEqual(len(set(expected.values())), 3)
                    for item in receipt["records"]:
                        env.f.revise_record({
                            "operation_id": new_id("op"), "actor": env.owner,
                            "domain_id": env.domain, "record_id": item["record_id"],
                            "base_revision": 1, "reason": "Synthetic RP04 later revision",
                            "label": f"RP04 later {item['temp_id']}",
                            "attributes": {}})
                    _correct(env, cap["source_id"])
                    _reopen_readonly(env)
                    before = _fingerprint(env.store)
                    port = LibraryReadPort(env.store)
                    global_page = port.list_admission_history(env.owner, env.domain)
                    group_page = port.list_admission_history(
                        env.owner, env.domain,
                        group_id=receipt["proposal"]["group_id"])
                    for page in (global_page, group_page):
                        self.assertEqual([item.receipt_id for item in page.items],
                                         [receipt["receipt_id"]])
                        links = {link.temp_id: link.record_id
                                 for link in page.items[0].records}
                        self.assertEqual(links, expected)
                    self.assertEqual(_fingerprint(env.store), before)

    def test_rp04_provable_mapping_rejects_swapped_assignment(self):
        for order in (("a", "c"), ("c", "a")):
            with self.subTest(relation_order=order):
                with l1_env(f"rp04-swap-{order[0]}{order[1]}") as env:
                    cap, ack, result, ctx = joint.commit_response(
                        env, lambda c: [_rp04_group(c, "g1", order)])
                    batch = joint.open_batch(env, ack["request_id"])
                    group = joint.group_of(batch, "g1")
                    approval_id = joint.decide(
                        env, result["proposal_id"], 1, group)["approval"]["approval_id"]
                    receipt = joint.admit(
                        env, result["proposal_id"], 1, group, approval_id)["receipt"]

                    def swap(payload):
                        first, second = payload["records"][0], payload["records"][1]
                        first["temp_id"], second["temp_id"] = (
                            second["temp_id"], first["temp_id"])

                    _tamper_receipt(env, receipt["receipt_id"], swap)
                    _reopen_readonly(env)
                    before = _fingerprint(env.store)
                    port = LibraryReadPort(env.store)
                    for call in (
                            lambda: port.list_admission_history(env.owner, env.domain),
                            lambda: port.list_admission_history(
                                env.owner, env.domain,
                                group_id=receipt["proposal"]["group_id"])):
                        with self.assertRaises(PrimsError) as cm:
                            call()
                        self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                    self.assertEqual(_fingerprint(env.store), before)

    def test_symmetric_relation_case_is_refused_in_both_assignments(self):
        for assignment, label in (("valid", "rp04-symmetric-valid"),
                                  ("exchanged", "rp04-symmetric-swap")):
            with self.subTest(assignment=assignment):
                with l1_env(label) as env:
                    cap, ack, result, ctx = joint.commit_response(
                        env, lambda c: [_symmetric_relation_group(c, "g1")])
                    batch = joint.open_batch(env, ack["request_id"])
                    group = joint.group_of(batch, "g1")
                    approval_id = joint.decide(
                        env, result["proposal_id"], 1, group)["approval"]["approval_id"]
                    receipt = joint.admit(
                        env, result["proposal_id"], 1, group, approval_id)["receipt"]
                    if assignment == "exchanged":
                        def swap(payload):
                            first, second = payload["records"][0], payload["records"][1]
                            first["temp_id"], second["temp_id"] = (
                                second["temp_id"], first["temp_id"])
                        _tamper_receipt(env, receipt["receipt_id"], swap)
                    _reopen_readonly(env)
                    before = _fingerprint(env.store)
                    port = LibraryReadPort(env.store)
                    for call in (
                            lambda: port.list_admission_history(env.owner, env.domain),
                            lambda: port.list_admission_history(
                                env.owner, env.domain,
                                group_id=receipt["proposal"]["group_id"])):
                        with self.assertRaises(PrimsError) as cm:
                            call()
                        self.assertEqual(cm.exception.code, "ADM_RECEIPT_INTEGRITY")
                    self.assertEqual(_fingerprint(env.store), before)


class ContinuationBindingTests(unittest.TestCase):
    def test_continuation_cursors_are_bound_to_method_scope_and_filters(self):
        with l1_env("library-cursor-binding") as env:
            cap, ack, result, ctx, receipts = _admit_two(env)
            source_id = cap["source_id"]
            measurement = receipts[0]["records"][0]["record_id"]
            r1 = env.create_record("Cursor specimen one", "specimen")["record_id"]
            r2 = env.create_record("Cursor specimen two", "specimen")["record_id"]
            env.create_record("Cursor specimen three", "specimen")
            env.f.revise_record({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "record_id": r1,
                "base_revision": 1, "reason": "Synthetic cursor revision",
                "label": "Cursor specimen one v2", "attributes": {}})
            _correct(env, source_id)
            other_source = env.capture(
                new_id("op"), "Cursor binding other synthetic source.")["source_id"]
            actor = _actor(env.f, env.owner, env.domain, ("read",))
            d2 = env.f.create_domain({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": env.domain, "label": "Synthetic Cursor Domain Two"
            })["receipt"]["created_domain_id"]
            env.f.issue_grant({
                "operation_id": new_id("op"), "actor": env.owner,
                "domain_id": d2, "grantee": actor, "capability": "read"})
            port = LibraryReadPort(env.store)

            def bad(call):
                with self.assertRaises(PrimsError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "QRY_INVALID")

            type_page = port.list_record_types(env.owner, env.domain, limit=2)
            self.assertIsInstance(type_page.next_cursor, TypeCursor)
            port.list_record_types(env.owner, env.domain, after=type_page.next_cursor, limit=2)
            bad(lambda: port.list_record_types(
                actor, env.domain, after=type_page.next_cursor, limit=2))
            bad(lambda: port.list_record_types(
                actor, d2, after=type_page.next_cursor, limit=2))

            record_page = port.browse_records(
                env.owner, env.domain, type_key="specimen", limit=1)
            self.assertIsInstance(record_page.next_cursor, RecordCursor)
            port.browse_records(env.owner, env.domain, type_key="specimen",
                                after=record_page.next_cursor, limit=1)
            bad(lambda: port.browse_records(
                env.owner, env.domain, type_key="instrument",
                after=record_page.next_cursor, limit=1))
            bad(lambda: port.browse_records(
                env.owner, env.domain, type_key=None,
                after=record_page.next_cursor, limit=1))
            bad(lambda: port.browse_records(
                actor, env.domain, type_key="specimen",
                after=record_page.next_cursor, limit=1))
            bad(lambda: port.browse_records(
                actor, d2, type_key="specimen",
                after=record_page.next_cursor, limit=1))
            unbound = RecordCursor(record_page.next_cursor.created_seq,
                                   record_page.next_cursor.record_id)
            bad(lambda: port.browse_records(
                env.owner, env.domain, type_key="specimen",
                after=unbound, limit=1))

            relations = port.list_record_relations(
                env.owner, env.domain, measurement, direction="outgoing", limit=1)
            self.assertIsInstance(relations.next_cursor, RelationCursor)
            specimen_id = next(
                view["object"]["record_id"] for view in [
                    env.f.get_relation(
                        actor=env.owner, domain_id=env.domain,
                        relation_id=item["relation_id"])
                    for item in receipts[0]["relations"]]
                if view["rel_type"] == "measured_specimen")
            port.list_record_relations(env.owner, env.domain, measurement,
                                       direction="outgoing",
                                       after=relations.next_cursor, limit=1)
            bad(lambda: port.list_record_relations(
                env.owner, env.domain, measurement, direction="incoming",
                after=relations.next_cursor, limit=1))
            bad(lambda: port.list_record_relations(
                env.owner, env.domain, specimen_id, direction="outgoing",
                after=relations.next_cursor, limit=1))
            bad(lambda: port.list_record_relations(
                actor, env.domain, measurement, direction="outgoing",
                after=relations.next_cursor, limit=1))

            revisions = port.list_record_revisions(
                env.owner, env.domain, r1, limit=1)
            self.assertIsInstance(revisions.next_cursor, RevisionCursor)
            port.list_record_revisions(env.owner, env.domain, r1,
                                       after=revisions.next_cursor, limit=1)
            bad(lambda: port.list_record_revisions(
                env.owner, env.domain, r2, after=revisions.next_cursor, limit=1))
            bad(lambda: port.list_record_revisions(
                actor, env.domain, r1, after=revisions.next_cursor, limit=1))

            source_records = port.list_source_records(
                env.owner, env.domain, source_id, 1, limit=1)
            self.assertIsInstance(source_records.next_cursor, SourceCursor)
            port.list_source_records(env.owner, env.domain, source_id, 1,
                                     after=source_records.next_cursor, limit=1)
            bad(lambda: port.list_source_records(
                env.owner, env.domain, source_id, 2,
                after=source_records.next_cursor, limit=1))
            bad(lambda: port.list_source_records(
                env.owner, env.domain, other_source, 1,
                after=source_records.next_cursor, limit=1))
            bad(lambda: port.list_source_relations(
                env.owner, env.domain, source_id, 1,
                after=source_records.next_cursor, limit=1))
            bad(lambda: port.list_source_records(
                actor, env.domain, source_id, 1,
                after=source_records.next_cursor, limit=1))

            source_relations = port.list_source_relations(
                env.owner, env.domain, source_id, 1, limit=1)
            self.assertIsInstance(source_relations.next_cursor, SourceCursor)
            port.list_source_relations(env.owner, env.domain, source_id, 1,
                                       after=source_relations.next_cursor, limit=1)
            bad(lambda: port.list_source_relations(
                env.owner, env.domain, source_id, 2,
                after=source_relations.next_cursor, limit=1))
            bad(lambda: port.list_source_relations(
                env.owner, env.domain, other_source, 1,
                after=source_relations.next_cursor, limit=1))
            bad(lambda: port.list_source_records(
                env.owner, env.domain, source_id, 1,
                after=source_relations.next_cursor, limit=1))
            bad(lambda: port.list_source_relations(
                actor, env.domain, source_id, 1,
                after=source_relations.next_cursor, limit=1))

            admissions = port.list_admission_history(
                env.owner, env.domain, limit=1)
            self.assertIsInstance(admissions.next_cursor, AdmissionCursor)
            port.list_admission_history(env.owner, env.domain,
                                        after=admissions.next_cursor, limit=1)
            group_id = receipts[0]["proposal"]["group_id"]
            bad(lambda: port.list_admission_history(
                env.owner, env.domain, group_id=group_id,
                after=admissions.next_cursor, limit=1))
            bad(lambda: port.list_admission_history(
                env.owner, d2, after=admissions.next_cursor, limit=1))
            bad(lambda: port.list_admission_history(
                actor, env.domain, after=admissions.next_cursor, limit=1))


class BoundedMaterializationTests(unittest.TestCase):
    def test_type_page_does_not_load_the_entire_active_catalog(self):
        with synthetic_store("library-bounded-types", catalog=False) as kit:
            catalog = copy.deepcopy(load_fixture("ds10/catalog.json"))
            catalog["version"] = "prims.catalog/library-bounded-1"
            for index in range(30):
                catalog["object_types"][f"bounded_type_{index:02d}"] = {
                    "kind": "specimen", "type_version": 1, "attributes": {}}
            kit.facade.install_catalog({
                "operation_id": "library-bounded-catalog", "actor": kit.actor,
                "domain_id": kit.domain, "catalog": catalog})
            port = LibraryReadPort(kit.facade.store)
            with _record_queries(kit.facade.store) as queries:
                page = port.list_record_types(kit.actor, kit.domain, limit=5)
            type_queries = [query for query in queries
                            if "catalog_object_type" in query["sql"]]
            self.assertTrue(type_queries)
            self.assertLessEqual(max(query["rows"] for query in type_queries), 6)
            self.assertEqual(len(page.items), 5)
            self.assertTrue(page.coverage.has_more)
            self.assertEqual([item.type_key for item in page.items],
                             sorted(item.type_key for item in page.items))

    def test_source_revision_metadata_does_not_load_the_full_history(self):
        with l1_env("library-bounded-source") as env:
            cap, receipt = _admit_one(env)
            source_id = cap["source_id"]
            current = 1
            for _ in range(20):
                _correct(env, source_id, base_revision=current,
                         text=f"Bounded source correction {current + 1}")
                current += 1
            port = LibraryReadPort(env.store)
            with _record_queries(env.store) as queries:
                records = port.list_source_records(
                    env.owner, env.domain, source_id, 1, limit=50)
                relations = port.list_source_relations(
                    env.owner, env.domain, source_id, 1, limit=50)
            source_queries = [query for query in queries
                              if "source_capture" in query["sql"]]
            self.assertTrue(source_queries)
            self.assertLessEqual(max(query["rows"] for query in source_queries), 1)
            self.assertEqual(records.source_latest_revision, 21)
            self.assertEqual(relations.source_latest_revision, 21)
            self.assertEqual(len(records.items), 1)
            self.assertEqual(len(relations.items), 2)

    def test_observed_type_uses_one_definition_and_active_catalog_wins(self):
        with synthetic_store("library-type-map", catalog=False) as kit:
            def install(version, types):
                kit.facade.install_catalog({
                    "operation_id": f"rp02-catalog-{version.rsplit('-', 1)[-1]}",
                    "actor": kit.actor, "domain_id": kit.domain,
                    "catalog": {
                        "version": version,
                        "object_types": {
                            key: {"kind": kind, "type_version": number,
                                  "attributes": {}}
                            for key, (kind, number) in types.items()},
                        "relation_types": {}}})

            install("prims.catalog/rp02-v1", {
                "ambiguous_type": ("instrument", 1),
                "control_type": ("instrument", 1)})
            for operation_id, type_key, label in (
                    ("rp02-record-ambiguous", "ambiguous_type",
                     "Synthetic ambiguous observed record"),
                    ("rp02-record-control", "control_type",
                     "Synthetic active-control record")):
                kit.facade.create_record({
                    "operation_id": operation_id, "actor": kit.actor,
                    "domain_id": kit.domain, "catalog_version": "prims.catalog/rp02-v1",
                    "type": type_key, "label": label, "attributes": {}})
            install("prims.catalog/rp02-v2", {
                "ambiguous_type": ("specimen", 2),
                "control_type": ("specimen", 2)})
            install("prims.catalog/rp02-v3", {
                "control_type": ("instrument", 1)})
            port = LibraryReadPort(kit.facade.store)
            with _record_queries(kit.facade.store) as queries:
                first = port.list_record_types(kit.actor, kit.domain, limit=1)
                second = port.list_record_types(
                    kit.actor, kit.domain, after=first.next_cursor, limit=1)
            type_queries = [query for query in queries
                            if "catalog_object_type" in query["sql"]]
            self.assertTrue(type_queries)
            self.assertLessEqual(max(query["rows"] for query in type_queries), 2)
            self.assertEqual(first.catalog_version, "prims.catalog/rp02-v3")
            self.assertTrue(first.coverage.has_more)
            self.assertTrue(first.coverage.truncated)
            self.assertFalse(first.coverage.complete)
            self.assertIsInstance(first.next_cursor, TypeCursor)
            self.assertFalse(second.coverage.has_more)
            self.assertTrue(second.coverage.complete)
            items = first.items + second.items
            self.assertEqual([item.type_key for item in items],
                             ["ambiguous_type", "control_type"])
            self.assertEqual(len({item.type_key for item in items}), 2)
            ambiguous = items[0]
            self.assertEqual((ambiguous.kind, ambiguous.type_version), ("specimen", 2))
            self.assertFalse(ambiguous.active_catalog_type)
            self.assertTrue(ambiguous.catalog_defined)
            self.assertTrue(ambiguous.observed_current_records)
            control = items[1]
            self.assertEqual((control.kind, control.type_version), ("instrument", 1))
            self.assertTrue(control.active_catalog_type)
            self.assertTrue(control.catalog_defined)
            self.assertTrue(control.observed_current_records)


if __name__ == "__main__":
    unittest.main()
