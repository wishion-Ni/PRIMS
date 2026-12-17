"""Read-only scientific library contract tests on real synthetic DEV stores."""

from __future__ import annotations

import unittest

from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service.library_query import (
    AdmissionCursor,
    LibraryReadPort,
    RecordCursor,
    RevisionCursor,
    SourceCursor,
    TypeCursor,
)
from tests.integration import support as joint
from tests.support.storekit import session, synthetic_store
from tests.wp02.wp02_support.l1kit import l1_env, measure_group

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


def _correct(env, source_id: str, text: str = "Corrected synthetic library source.") -> dict:
    return env.f.correct_capture({
        "operation_id": new_id("op"), "actor": env.owner, "domain_id": env.domain,
        "source_id": source_id, "base_revision": 1,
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


if __name__ == "__main__":
    unittest.main()
