
"""Pure checks of the WP04 draft and its synthetic fixture, without product imports."""

import copy
import json
import re
import unittest
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
DEFINITIONS = ROOT / "product/prims/catalog/definitions/science-v1.json"
FIXTURE = ROOT / "product/fixtures/science/optical-coupon-v1.json"
DS10 = ROOT / "architecture/DS10_R1_MINIMUM_CONTRACT.md"
DECIMAL = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
OFFSET = r"Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]"
CLOCK = rf"[0-9]{{2}}(?::[0-9]{{2}}(?::[0-9]{{2}}(?:\.[0-9]+)?)?)?(?:{OFFSET})?"
ABSOLUTE = re.compile(rf"(?P<day>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})(?:[T ](?P<clock>{CLOCK}))?")


def distinct_keys(pairs):
    """Preserve the ability to detect duplicate keys in checked-in test inputs."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate definition or fixture key {key}")
        result[key] = value
    return result


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=distinct_keys)


def is_unknown(value):
    return (isinstance(value, dict) and set(value) == {"unknown", "reason"}
            and value["unknown"] is True and isinstance(value["reason"], str)
            and bool(value["reason"].strip()))


def ref(record_id, revision=1):
    return {"mode": "pinned", "id": f"syn:{record_id}", "revision": revision}


def contract_json_section(number):
    """Use the published DS-10 vectors in place, including their exact shapes."""
    source = DS10.read_text(encoding="utf-8")
    section = source.split(f"\n### {number} ", 1)[1]
    section = re.split(r"\n##(?:#)? ", section, maxsplit=1)[0]
    return [json.loads(block, object_pairs_hook=distinct_keys)
            for block in re.findall(r"\x60{3}json\n(.*?)\n\x60{3}", section, re.S)]


class ScienceDefinitions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_json(DEFINITIONS)
        cls.fixture = load_json(FIXTURE)
        cls.types = cls.catalog["object_types"]
        cls.relations = cls.catalog["relation_types"]
        cls.shapes = cls.catalog["domain_shapes"]
        all_targets = cls.fixture["records"] + cls.fixture["shared_references"]
        cls.targets = {(r["id"], r["revision"]): r for r in all_targets}
        cls.current = {}
        for row in all_targets:
            record_id = row["id"]
            if record_id not in cls.current or cls.current[record_id]["revision"] < row["revision"]:
                cls.current[record_id] = row

    def record(self, record_id, revision=1):
        return self.targets[(f"syn:{record_id}", revision)]

    def edges(self, type_key, record_id=None, revision=1):
        return [edge for edge in self.fixture["relations"] if edge["type"] == type_key
                and (record_id is None or edge["subject"] == ref(record_id, revision))]

    def outline(self, fields, values):
        """Check explicit slot types in the fixture, delegating no runtime authority."""
        self.assertIsInstance(values, dict)
        self.assertLessEqual(values.keys(), fields.keys())
        for name, shape in fields.items():
            if shape["required"]:
                self.assertIn(name, values)
            if name in values:
                self.check_slot(shape, values[name])

    def check_slot(self, shape, value):
        if shape.get("allow_unknown") and is_unknown(value):
            return
        kind = shape["type"]
        if kind == "list":
            self.assertIsInstance(value, list)
            self.assertGreaterEqual(len(value), shape.get("min_items", 0))
            for member in value:
                self.check_slot(shape["items"], member)
        elif kind == "one_of":
            for choice in shape["choices"]:
                try:
                    self.check_slot(choice, value)
                except AssertionError:
                    continue
                return
            self.fail(f"no declared field shape matched {value!r}")
        elif kind == "ref":
            self.check_ref(value, shape["mode"], shape["targets"])
        elif kind in self.shapes:
            child = self.shapes[kind]
            if isinstance(child.get("type"), str):
                self.check_slot(child, value)
            elif kind in self.catalog["role_binding_constraints"]:
                self.check_role_binding(kind, child, value)
            else:
                self.outline(child, value)
        elif kind == "enum":
            self.assertIn(value, shape["values"])
        elif kind == "text":
            self.assertIsInstance(value, str)
            self.assertTrue(value.strip())
        elif kind in {"AspectEnum", "ParameterEnum"}:
            self.assertIsInstance(value, str)
        elif kind == "ActorRef":
            self.assertIsInstance(value, dict)
            self.assertEqual(set(value), {"actor_id"})
            self.check_slot({"type": "text"}, value["actor_id"])
            self.assertEqual(self.current.get(value["actor_id"], {}).get("type"), "actor")
        elif kind == "TypeRef":
            self.assertIsInstance(value, dict)
            self.assertEqual(set(value), {"id", "version"})
            self.assertRegex(value["id"], r"^[a-z][a-z0-9_.]*@[1-9][0-9]*$")
            self.assertIs(type(value["version"]), int)
            self.assertGreater(value["version"], 0)
            if "value" in shape:
                self.assertEqual(value, shape["value"])
        elif kind == "TimeExpr":
            self.check_time_literal(value)
        elif kind == "Qty":
            self.check_quantity_literal(value)
        elif kind == "SrcRef":
            self.check_source(value)
        else:
            self.assertIn(kind, {"AttrMap", "Uncertainty", "ContentDigest"})
            self.assertIsInstance(value, dict)

    def check_time_literal(self, value):
        """Check encodings and ISO-shaped values without resolving relative times."""
        self.assertIsInstance(value, dict)
        self.assertIn(value.get("kind"), {"instant", "interval", "relative", "unknown"})
        for key in ("literal", "value"):
            if key in value:
                self.check_slot({"type": "text"}, value[key])
        if value["kind"] == "unknown":
            self.assertNotIn("value", value)
            self.assertTrue(value.get("reason") or value.get("literal") or value.get("status") == "unknown")
            if "reason" in value:
                self.check_slot({"type": "text"}, value["reason"])
        elif value["kind"] == "interval":
            for bound in ("start", "end"):
                if bound in value:
                    self.check_time_literal(value[bound])
                    self.assertNotEqual(value[bound]["kind"], "interval")
            self.check_time_order(value.get("start"), value.get("end"))
        elif value["kind"] == "relative":
            self.assertTrue(value.get("literal") or value.get("relative_anchor"))
        else:
            self.assertTrue(value.get("value") or value.get("literal"))
            zone = value.get("timezone", "unknown")
            self.assertIsInstance(zone, str)
            self.assertRegex(zone, rf"^(?:unknown|{OFFSET})$")
            if "precision" in value:
                self.check_slot({"type": "text"}, value["precision"])
            normalized = [self.parse_time(text, zone) for text in (value.get("value"), value.get("literal"))
                          if text is not None]
            if "value" in value and re.fullmatch(r"[0-9:T .+Z-]+", value["value"]):
                self.assertIsNotNone(normalized[0], "malformed normalized calendar or clock")
            if value.get("timezone") == "unknown":
                for parsed in normalized:
                    if isinstance(parsed, (datetime, time)):
                        self.assertIsNone(parsed.utcoffset())
            if len(normalized) == 2:
                canonical, printed = normalized
                if isinstance(canonical, datetime) and isinstance(printed, time):
                    canonical = canonical.timetz()
                if type(canonical) is type(printed) and canonical is not None:
                    self.assertEqual(canonical, printed)

    def parse_time(self, text, zone):
        """Recognize dated, partial ISO and time-only shapes used by the pure vectors."""
        text = re.sub(rf"(?<=\d) (?={OFFSET}$)", "", text)
        match = ABSOLUTE.fullmatch(text)
        try:
            if match:
                if not match["clock"]:
                    return date.fromisoformat(text)
                result = datetime.fromisoformat(text)
            elif re.fullmatch(r"[0-9]{4}(?:-[0-9]{2})?", text):
                return date.fromisoformat(text + ("-01-01" if len(text) == 4 else "-01"))
            elif re.fullmatch(CLOCK, text):
                result = time.fromisoformat(text)
            else:
                return None
            if text.endswith("-00:00"):
                result = result.replace(tzinfo=None)
            if result.utcoffset() is not None:
                if zone == "unknown":
                    return result
                self.assertEqual(result.utcoffset(), time.fromisoformat(f"00:00{zone}").utcoffset())
            elif zone not in {"unknown", "-00:00"}:
                result = result.replace(tzinfo=time.fromisoformat(f"00:00{zone}").tzinfo)
            return result
        except ValueError as error:
            self.fail(f"invalid calendar or clock value {text!r}: {error}")

    def check_time_order(self, start, end):
        if not all(isinstance(bound, dict) and bound.get("kind") == "instant" for bound in (start, end)):
            return
        parsed = [self.parse_time(bound.get("value", bound.get("literal")), bound.get("timezone", "unknown"))
                  for bound in (start, end)]
        if all(isinstance(bound, datetime) and bound.utcoffset() is not None for bound in parsed):
            if all(bound.get("timezone") not in {"unknown", "-00:00"} for bound in (start, end)):
                self.assertLessEqual(*parsed)
        elif all(type(bound) is date for bound in parsed) and all(
                bound.get("precision") == "day" for bound in (start, end)):
            self.assertLessEqual(*parsed)

    def check_quantity_literal(self, value):
        self.assertIsInstance(value, dict)
        self.assertLessEqual({"definition", "value", "unit", "original_literal",
                              "uncertainty", "reported_precision", "status"}, value.keys())
        self.check_slot({"type": "TypeRef"}, value["definition"])
        self.assertIsInstance(value["value"], str)
        self.assertRegex(value["value"], rf"^{DECIMAL}$")
        for key in ("unit", "original_literal"):
            self.check_slot({"type": "text"}, value[key])
        self.assertIn(value["status"], {"known", "unknown"})
        uncertainty = value["uncertainty"]
        self.assertIsInstance(uncertainty, dict)
        self.assertIn(uncertainty.get("kind"), {"unknown", "reported", "standard", "expanded"})
        self.assertLessEqual(uncertainty.keys(), {"kind", "value", "literal", "coverage"})
        if "value" in uncertainty:
            self.assertIsInstance(uncertainty["value"], str)
            self.assertRegex(uncertainty["value"], rf"^{DECIMAL}$")
        for key in ("literal", "coverage"):
            if key in uncertainty:
                self.check_slot({"type": "text"}, uncertainty[key])
        self.check_slot({"type": "text", "allow_unknown": True}, value["reported_precision"])

    def check_ref(self, value, mode, targets):
        self.assertIsInstance(value, dict)
        self.assertEqual(value.get("mode"), mode)
        self.check_slot({"type": "text"}, value.get("id"))
        if mode == "pinned":
            self.assertEqual(set(value), {"mode", "id", "revision"})
            self.assertIs(type(value["revision"]), int)
            self.assertGreater(value["revision"], 0)
            target = self.targets.get((value["id"], value["revision"]))
        else:
            self.assertEqual(set(value), {"mode", "id"})
            target = self.current.get(value["id"])
        self.assertIsNotNone(target, "exact target is unavailable in the fixture")
        self.assertIn(target["type"], targets)
        return target

    def check_source(self, source):
        self.assertIsInstance(source, dict)
        self.assertEqual(set(source), {"kind", "id", "revision"})
        self.assertEqual(source.get("kind"), "manual_entry")
        self.check_slot({"type": "text"}, source["id"])
        self.assertIs(type(source["revision"]), int)
        self.assertIn(source.get("id"), self.fixture["sources"])
        self.assertEqual(source.get("revision"), self.fixture["sources"][source["id"]]["revision"])

    def check_anchor(self, source, anchor):
        self.check_source(source)
        self.assertIsInstance(anchor, dict)
        self.assertEqual(set(anchor), {"start", "end", "quote"})
        text = self.fixture["sources"][source["id"]]["text"]
        start, end = anchor["start"], anchor["end"]
        self.assertIs(type(start), int)
        self.assertIs(type(end), int)
        self.assertTrue(0 <= start < end <= len(text))
        self.assertEqual(text[start:end], anchor["quote"])
        return anchor["quote"]

    def check_unresolved(self, pending, targets):
        profile = self.catalog["unresolved_reference"]
        self.assertIsInstance(pending, dict)
        self.assertEqual(set(pending), set(profile["required"]))
        for field in ("mention", "reason", "scope"):
            self.check_slot({"type": "text"}, pending[field])
        self.assertEqual(self.check_anchor(pending["source_ref"], pending["anchor"]), pending["mention"])
        candidates = pending["candidates"]
        self.assertIsInstance(candidates, list)
        for candidate in candidates:
            self.check_ref(candidate, profile["candidate_mode"], targets)
        self.assertEqual(len({(candidate["id"], candidate["revision"]) for candidate in candidates}),
                         len(candidates))

    def check_role_binding(self, kind, fields, value):
        participant_shape = fields["participant"]
        constraints = self.catalog["role_binding_constraints"][kind]
        self.assertIsInstance(value, dict)
        self.assertIn("participant", value)
        role = value.get("role")
        self.check_slot(fields["role"], role)
        targets = constraints["role_targets"].get(role, participant_shape["targets"])
        participant = value["participant"]
        pending = value.get("evidence_status") == constraints["unresolved_status"]
        if pending:
            self.assertTrue(participant_shape["allow_unresolved"])
            self.check_unresolved(participant, targets)
        else:
            self.check_ref(participant, participant_shape["mode"], targets)
        self.outline({key: shape for key, shape in fields.items() if key != "participant"},
                     {key: slot for key, slot in value.items() if key != "participant"})

    def check_record(self, row, edges):
        definition = self.types[row["type"]]
        self.assertEqual(row["type_version"], definition["type_version"])
        self.assertTrue(row.get("source"), "attributable source required")
        for source in row["source"]:
            self.check_source(source)
        self.outline(definition["fields"], row["attributes"])
        values = row["attributes"]
        for start, end in definition.get("ordered_time_fields", []):
            self.check_time_order(values.get(start), values.get(end))
        for path, evidence in row.get("field_evidence", {}).items():
            if evidence.get("basis") == "source_anchor":
                self.assertIn(evidence.get("source_ref"), row["source"], path)
                self.check_anchor(evidence["source_ref"], evidence["anchor"])
        links = definition.get("links", {})
        for state in row.get("unknowns", []):
            self.assertEqual(set(state), {"slot", "reason"})
            self.check_slot({"type": "text"}, state["slot"])
        unknowns = {state["slot"]: state["reason"] for state in row.get("unknowns", [])}
        self.assertEqual(len(unknowns), len(row.get("unknowns", [])))
        self.assertLessEqual(unknowns.keys(), links.keys())
        pending_slots = set()
        for pending in row.get("unresolved", []):
            self.assertIsInstance(pending, dict)
            self.assertIn(pending.get("slot"), unknowns)
            name = pending["slot"]
            self.assertNotIn(name, pending_slots)
            pending_slots.add(name)
            link = links[name]
            self.assertTrue(link.get("unresolved_slot"))
            self.assertEqual(pending.get("reason"), unknowns[name])
            self.assertIn(pending.get("source_ref"), row["source"])
            self.check_unresolved({key: val for key, val in pending.items() if key != "slot"},
                                  self.relations[link["relation"]]["object"])
        for name, link in links.items():
            matching = [e for e in edges if e["type"] == link["relation"]
                        and e["subject"] == {"mode": "pinned", "id": row["id"], "revision": row["revision"]}]
            condition = link.get("not_applicable_when")
            if condition and self.attribute_at(values, condition["field"]) in condition["in"]:
                self.assertFalse(matching)
                self.assertNotIn(name, unknowns)
            elif name in unknowns:
                self.assertTrue(link.get("unknown_slot"))
                self.assertFalse(matching, "known edge and explicit unknown cannot coexist")
                self.check_slot({"type": "text"}, unknowns[name])
                entry = row.get("field_evidence", {}).get(f"unknowns.{name}", {})
                self.assertEqual(entry.get("basis"), "unknown")
                self.assertEqual(entry.get("reason"), unknowns[name])
            else:
                self.assertGreaterEqual(len(matching), link["min"], f"missing {name}")
                if link["max"] is not None:
                    self.assertLessEqual(len(matching), link["max"], f"duplicate {name}")

        for condition in definition.get("required_when", []):
            if values[condition["when"]] in condition["in"]:
                field = condition["field"]
                self.assertIn(field, values)
                if condition.get("known"):
                    self.assertFalse(is_unknown(values[field]))
                    if values[field].get("kind") == "manual_entry":
                        self.assertIn(values[field], row["source"])

        if constraints := definition.get("aspect_constraints"):
            self.check_aspect_constraints(row, edges, definition, constraints)
        elif "conflict" in definition:
            self.check_binding_bounds(row)
        elif row["type"] == "figure":
            for panel in values["panels"]:
                for source in panel["sources"]:
                    if source["role"] == "quantitative":
                        self.assertIn("selection_ref", source)
                        self.assertTrue("result_ref" in source or "dataset_ref" in source)
                    elif "representation_ref" in source and "result_ref" not in source:
                        self.assertTrue(source.get("limitation"))
        elif row["type"] == "evidence_link":
            evidence = values["evidence"]
            source_shape = self.shapes["EvidenceTarget"]["ref"]
            target = self.check_ref(evidence["ref"], "pinned", source_shape["targets_by_kind"][evidence["kind"]])
            if evidence["kind"] == "figure_panel":
                self.assertIn(evidence.get("panel_id"),
                              {panel["panel_id"] for panel in target["attributes"]["panels"]})
        elif row["type"] == "evidence_package":
            if any(m["availability"] != "available" for m in values["manifest"]):
                self.assertTrue(values["limitations"], "incomplete fixture needs a stated limitation")

    def attribute_at(self, attributes, path):
        value = attributes
        for field in path.split("."):
            if not isinstance(value, dict):
                return None
            value = value.get(field)
        return value

    def check_aspect_constraints(self, row, edges, definition, constraints):
        values = row["attributes"]
        custody = constraints["custody"]
        aspect = self.shapes[custody["matches"]]
        if values["aspect"]["id"] == aspect["value"]["id"]:
            self.check_slot(aspect, values["aspect"])
            rule = custody
            link = definition["links"][rule["subject_link"]]
            [edge] = [edge for edge in edges if edge["type"] == link["relation"]]
            self.check_ref(edge["object"], self.relations[link["relation"]]["ref_modes"]["object"],
                           rule["subject_targets"])
        else:
            rule = constraints["otherwise"]
        self.assertLessEqual(set(rule["require"]), values.keys())
        self.assertTrue(set(rule["forbid"]).isdisjoint(values))

    def check_binding_bounds(self, row):
        scope = row["attributes"]["effective_scope"]
        if scope.get("kind") != "interval":
            return
        conflict = self.types[row["type"]]["conflict"]
        for path in conflict["bound_evidence"]:
            bound = path.rsplit(".", 1)[1]
            self.assertIn(bound, scope)
            entry = row.get("field_evidence", {}).get(path, {})
            if scope[bound]["kind"] == "unknown" and entry.get("basis") == "unknown":
                self.check_slot({"type": "text"}, entry.get("reason"))
                self.assertEqual(scope[bound].get("reason"), entry["reason"])
                continue
            self.assertEqual(entry.get("basis"), "source_anchor")
            self.assertIn(entry.get("source_ref"), row["source"])
            quote = self.check_anchor(entry["source_ref"], entry["anchor"])
            literal = scope[bound].get(conflict["bound_anchor_value"])
            self.assertIsInstance(literal, str)
            self.assertRegex(quote, rf"(?<![\w:]){re.escape(literal)}(?![\w:])")

    def check_edge(self, edge):
        self.assertIn(edge["type"], self.relations)
        definition = self.relations[edge["type"]]
        subject, object_ = (
            self.check_ref(edge[end], definition["ref_modes"][end], definition[end])
            for end in ("subject", "object")
        )
        if "allowed_pairs" in definition:
            self.assertIn(object_["type"], definition["allowed_pairs"][subject["type"]])
        role_targets = definition.get("role_targets", {})
        role = edge["qualifiers"].get("role")
        if role in role_targets:
            self.assertIn(object_["type"], role_targets[role])
        self.outline(definition["qualifiers"], edge["qualifiers"])
        self.assertIn(edge["evidence_status"], {"stated", "inferred"})
        self.check_source(edge["source"])
        evidence_entries = edge.get("field_evidence", {}).values()
        if edge["evidence_status"] == "inferred":
            self.assertTrue(any(entry.get("basis") == "derived"
                                and entry.get("certainty") == "inferred_interpretation"
                                for entry in evidence_entries))
        for evidence in evidence_entries:
            self.assertEqual(evidence.get("source_ref"), edge["source"])
            if evidence.get("basis") == "source_anchor":
                self.check_anchor(evidence["source_ref"], evidence["anchor"])
            else:
                self.assertEqual(evidence.get("basis"), "derived")
                self.check_slot({"type": "text"}, evidence.get("derivation"))
        if lineage := definition.get("lineage"):
            event_ref = edge["qualifiers"][lineage["event_qualifier"]]
            event = self.check_ref(event_ref, "pinned", ["event"])["attributes"]
            self.assertEqual(event["event_type"], lineage["event_type"])
            self.assertEqual(subject["attributes"]["origin"]["kind"], lineage["child_origin_kind"])
            self.assertEqual(self.attribute_at(subject["attributes"], lineage["child_event_field"]), event_ref)
            for side in ("subject", "object"):
                self.assertIn(edge[side], [participant["participant"] for participant in event["participants"]
                                           if participant["role"] == lineage[f"{side}_role"]
                                           and participant["evidence_status"] != "pending"])

    def check_unique_relations(self, edges):
        seen = set()
        for edge in edges:
            definition = self.relations[edge["type"]]
            if "unique_by" in definition:
                key = (edge["type"], *(json.dumps(edge[field], sort_keys=True)
                                       for field in definition["unique_by"]))
                self.assertNotIn(key, seen)
                seen.add(key)

    def record_edges(self, row):
        subject = {"mode": "pinned", "id": row["id"], "revision": row["revision"]}
        return [edge for edge in self.fixture["relations"] if edge["subject"] == subject]

    def assert_fixture_fact(self, row, path, value, source_id, quote):
        """Check an independently specified fact from this exact synthetic log."""
        self.assertEqual(self.attribute_at(row, path), value)
        evidence = row["field_evidence"][path]
        self.assertEqual(evidence["basis"], "source_anchor")
        self.assertEqual(evidence["certainty"], "explicit_statement")
        source = evidence["source_ref"]
        self.assertEqual(source["id"], f"syn:source:{source_id}")
        sources = row["source"] if isinstance(row["source"], list) else [row["source"]]
        self.assertIn(source, sources)
        self.assertEqual(self.check_anchor(source, evidence["anchor"]), quote)

    def test_definition_keys_and_source_version(self):
        self.assertEqual(self.catalog["definition_format"], "prims.wp04.logical-definitions/1")
        self.assertEqual(self.catalog["catalog_draft_version"], self.fixture["catalog_draft_version"])
        self.assertEqual(len({d["type_id"] for d in self.types.values()}), len(self.types))
        self.assertTrue(self.types.keys().isdisjoint(self.catalog["shared_targets"]))
        self.assertTrue(self.relations.keys().isdisjoint(self.catalog["relation_views"]))
        self.assertTrue(self.relations.keys().isdisjoint(self.catalog["prohibited_writable_relations"]))
        target_keys = self.types.keys() | self.catalog["shared_targets"].keys()
        for key, definition in self.types.items():
            self.assertEqual(definition["type_id"], f"prims.{key}@1")
            self.assertEqual(definition["type_version"], 1)
            self.assertTrue(definition["contract"] and definition["identity"])
            fields = definition["fields"]
            self.assertTrue(fields.keys().isdisjoint(definition.get("links", {})))
            for link in definition.get("links", {}).values():
                self.assertIn(key, self.relations[link["relation"]]["subject"])
            for conditional in definition.get("required_when", []):
                self.assertIn(conditional["field"], fields)
                self.assertLessEqual(set(conditional["in"]), set(fields[conditional["when"]]["values"]))
        for definition in self.relations.values():
            self.assertEqual(definition["relation_version"], 1)
            self.assertTrue(definition["contract"] and definition["rules"])
            for side in ("subject", "object"):
                self.assertLessEqual(set(definition[side]), target_keys)
                self.assertEqual(len(set(definition[side])), len(definition[side]))
                self.assertIn(definition["ref_modes"][side], {"logical", "pinned"})
        for key in self.catalog["shared_profiles"]:
            self.assertTrue(self.catalog["shared_profiles"][key])

    def test_no_duplicate_literal_definition_key(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"specimen":{"type_version":1},"specimen":{"type_version":2}}',
                       object_pairs_hook=distinct_keys)

    def test_fixture_records_and_relations_match_draft(self):
        self.assertEqual(len(self.targets),
                         len(self.fixture["records"]) + len(self.fixture["shared_references"]))
        for row in self.fixture["records"]:
            with self.subTest(record=row["id"], revision=row["revision"]):
                self.check_record(row, self.record_edges(row))
        for edge in self.fixture["relations"]:
            with self.subTest(relation=edge["type"], subject=edge["subject"]):
                self.check_edge(edge)
        self.check_unique_relations(self.fixture["relations"])

    def test_attempt_participation_has_no_actual_use_or_duplicate_output_channel(self):
        [specimen] = self.edges("attempt_participates", "run")
        self.check_edge(specimen)
        definition = self.relations[specimen["type"]]
        for role, target in (("calibration", "calibration"), ("configuration_use_binding", "bind-c3"),
                             ("instrument", "instrument"), ("other", "instrument"),
                             ("other", "pump-path"), ("output", "dataset"), ("output", "signal")):
            with self.subTest(role=role, target=target), self.assertRaises(AssertionError):
                self.check_edge({**specimen, "object": ref(target),
                                 "qualifiers": {"role": role, "intent": "actual"}})
        for role in ("instrument", "configuration_use_binding", "calibration"):
            self.assertNotIn(role, definition["qualifiers"]["role"]["values"])
            self.assertNotIn(role, definition["role_targets"])
        self.check_edge({**specimen, "qualifiers": {"role": "output"}})
        dataset = {**specimen, "type": "produced", "object": ref("dataset"),
                   "qualifiers": {"role": "signal"}}
        self.check_edge(dataset)
        with self.assertRaises(AssertionError):
            self.check_edge({**dataset, "object": ref("signal")})
        with self.assertRaises(AssertionError):
            self.check_slot({"type": "RoleBinding"},
                            {"role": "output", "participant": ref("dataset"), "evidence_status": "stated"})
        with self.assertRaises(AssertionError):
            self.check_unique_relations([dataset, {**dataset, "qualifiers": {"role": "alternate label"}}])

    def test_typed_custody_is_the_only_custody_authority(self):
        custody = self.record("custody")
        rule = self.types[custody["type"]]["aspect_constraints"]["custody"]
        aspect = self.shapes[rule["matches"]]["value"]
        self.assertEqual(aspect, {"id": "prims.aspect.custody@1", "version": 1})
        self.check_record(custody, self.record_edges(custody))
        row = copy.deepcopy(custody)
        attributes = row["attributes"]
        for bad in ("holder", {**aspect, "version": 2}):
            attributes["aspect"] = bad
            with self.subTest(aspect=bad), self.assertRaises(AssertionError):
                self.check_record(row, self.record_edges(row))
        attributes["aspect"] = aspect
        for bad in ("A custodian", {"actor_id": "syn:actor:absent"}):
            attributes["custodian"] = bad
            with self.subTest(custodian=bad), self.assertRaises(AssertionError):
                self.check_record(row, self.record_edges(row))
        attributes["custodian"] = {"unknown": True, "reason": "holder not identified"}
        self.check_record(row, self.record_edges(row))
        attributes["value"] = "A custodian"
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))
        del attributes["custodian"]
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))
        del attributes["value"]
        row["type"] = "instrument_state"
        attributes["custodian"] = {"actor_id": "syn:actor:custodian"}
        [edge] = self.edges("state_of", "custody")
        self.check_record(row, [{**edge, "object": ref("instrument")}])
        for wrong in (ref("detector-new"), {"mode": "logical", "id": "syn:instrument"}):
            with self.subTest(subject=wrong), self.assertRaises(AssertionError):
                self.check_record(row, [{**edge, "object": wrong}])

    def test_unresolved_entries_keep_scope_and_validate_snapshot_pins(self):
        pending_role = self.record("rinse")["attributes"]["participants"][1]
        self.check_slot({"type": "RoleBinding"}, pending_role)
        for candidates in ("syn:actor:operator", [ref("absent")], [ref("piece-a")],
                           [{"mode": "logical", "id": "syn:actor:operator"}],
                           [ref("actor:operator"), ref("actor:operator")], [ref("actor:operator", 2)]):
            mutated = {**pending_role["participant"], "candidates": candidates}
            with self.subTest(candidates=candidates), self.assertRaises(AssertionError):
                self.check_slot({"type": "RoleBinding"}, {**pending_role, "participant": mutated})
        self.check_slot({"type": "RoleBinding"}, {**pending_role, "participant":
                        {**pending_role["participant"], "candidates": [ref("actor:operator")]}})
        with self.assertRaises(AssertionError):
            self.check_slot({"type": "RoleBinding"}, {**pending_role, "evidence_status": "stated"})
        row = copy.deepcopy(self.record("unresolved-observation"))
        self.check_record(row, self.record_edges(row))
        row["unresolved"][0]["candidates"] = [ref("dataset")]
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))
        row = copy.deepcopy(self.record("unresolved-observation"))
        row["unresolved"][0]["scope"] = ""
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))

    def test_derivation_requires_consistent_event_inputs_and_outputs(self):
        [edge] = self.edges("derived_from", "piece-b")
        self.check_edge(edge)
        for mutation in (
            {**edge, "qualifiers": {"derivation_event_ref": ref("rinse")}},
            {**edge, "object": ref("piece-a")},
        ):
            with self.subTest(edge=mutation), self.assertRaises(AssertionError):
                self.check_edge(mutation)
        for record, field, replacement in (
            ("piece-b", "origin", {"kind": "derived", "event_ref": ref("rinse")}),
            ("cut", "participants", self.record("cut")["attributes"]["participants"][:2]),
        ):
            attributes = self.record(record)["attributes"]
            original = attributes[field]
            try:
                attributes[field] = replacement
                with self.assertRaises(AssertionError):
                    self.check_edge(edge)
            finally:
                attributes[field] = original
        with self.assertRaises(AssertionError):
            self.check_unique_relations([edge, copy.deepcopy(edge)])
        parent = self.record("parent")
        self.check_record(parent, [])
        self.assertNotIn("unknowns", parent)
        unknown_origin = {**parent, "attributes": {**parent["attributes"], "origin": {"kind": "unknown"}}}
        with self.assertRaises(AssertionError):
            self.check_record(unknown_origin, [])

    def test_actual_applicability_and_binding_anchor_require_support(self):
        row = copy.deepcopy(self.record("bind-c3"))
        attrs = row["attributes"]
        self.check_record(row, self.record_edges(row))
        attrs["applicability"] = "actual"
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))
        attrs["evidence_ref"] = {"unknown": True, "reason": "not established"}
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))
        attrs["evidence_ref"] = row["source"][0]
        self.check_record(row, self.record_edges(row))
        start = attrs["effective_scope"]["start"]
        start.update(literal="11:15", value="2026-02-08T11:15")
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))

    def test_time_offsets_precision_calendar_and_unknown_end(self):
        cf01 = next(obj for obj in contract_json_section("2.8") if obj.get("group_key") == "cf01")
        attempt = next(op for op in cf01["operations"] if op.get("type") == "experiment_attempt")
        cf_start = attempt["attributes"]["actual_start"]
        self.check_time_literal(cf_start)
        explicit = {"kind": "instant", "value": "2026-02-08T12:00:00+09:00", "timezone": "+09:00",
                    "literal": "12:00 +09:00", "precision": "minute"}
        self.check_time_literal(explicit)
        self.check_time_literal({"kind": "instant", "value": "2026-02-08T01:45:33.12Z",
                                 "timezone": "Z", "precision": "millisecond"})
        self.check_time_literal({"kind": "instant", "literal": "2024-02-29T01", "precision": "hour"})
        self.check_time_literal({"kind": "relative", "literal": "yesterday"})
        for bad in (
            {**explicit, "value": "2026-02-08T25:61+09:00"},
            {**explicit, "value": "2026-02-30T12:00+09:00"},
            {**explicit, "timezone": "unknown"},
            {"kind": "instant", "literal": "2026-02-29", "precision": "day"},
            {"kind": "instant", "literal": "25:61", "precision": "minute"},
            {"kind": "ongoing", "evidence": "still installed"},
        ):
            with self.subTest(time=bad), self.assertRaises(AssertionError):
                self.check_time_literal(bad)
        earlier_utc = {"kind": "instant", "value": "2026-02-08T11:00:00+10:00", "timezone": "+10:00",
                       "precision": "second"}
        interval = {"kind": "interval", "start": earlier_utc, "end": explicit}
        self.check_time_literal(interval)
        with self.assertRaises(AssertionError):
            self.check_time_literal({"kind": "interval", "start": explicit, "end": earlier_utc})
        row = copy.deepcopy(self.record("bind-c3"))
        scope = row["attributes"]["effective_scope"]
        end = {"kind": "unknown", "reason": "end not stated"}
        scope["end"] = end
        row["field_evidence"]["attributes.effective_scope.end"] = {
            "basis": "unknown", "reason": end["reason"], "certainty": "unknown", "epistemic_status": "unknown"
        }
        self.check_record(row, self.record_edges(row))
        del scope["end"]
        with self.assertRaises(AssertionError):
            self.check_record(row, self.record_edges(row))

    def test_reported_quantity_literal_and_inferred_relation_are_supported(self):
        cf01 = next(obj for obj in contract_json_section("2.8") if obj.get("group_key") == "cf01")
        observation = next(op for op in cf01["operations"] if op.get("type") == "observation")
        self.check_quantity_literal(observation["attributes"]["quantity"])
        quantity = copy.deepcopy(self.record("signal")["attributes"]["quantity"])
        quantity.update(value="2.4e1", original_literal="24±2 counts", reported_precision="one count",
                        uncertainty={"kind": "reported", "value": "2", "literal": "±2", "coverage": "unknown"})
        self.check_quantity_literal(quantity)
        with self.assertRaises(AssertionError):
            self.check_quantity_literal({**quantity, "value": "\u0662\u0664"})
        [edge] = self.edges("derived_from", "piece-b")
        inferred = {**edge, "evidence_status": "inferred"}
        with self.assertRaises(AssertionError):
            self.check_edge(inferred)
        inferred["field_evidence"] = {"object": {
            "basis": "derived", "certainty": "inferred_interpretation", "source_ref": edge["source"],
            "derivation": "Retain the interpretation of the parent named in the cut account."
        }}
        self.check_edge(inferred)

    def test_corrected_synthetic_sources_support_the_asserted_facts(self):
        manuscript = self.record("version-1")
        self.assert_fixture_fact(manuscript, "attributes.manuscript_status", "submitted",
                                 "publication", "submitted version")
        self.assertNotIn("publication_date", manuscript["attributes"])
        [planned] = self.edges("planned_for", "batch")
        [used] = self.edges("actually_used_in", "batch")
        self.assert_fixture_fact(planned, "qualifiers.amount", planned["qualifiers"]["amount"],
                                 "preparation", "original plan specified 2 uL")
        self.assert_fixture_fact(used, "qualifiers.amount", used["qualifiers"]["amount"],
                                 "run", "Trial two used 2 uL")
        for edge in (planned, used):
            amount = edge["qualifiers"]["amount"]
            self.assertEqual((Decimal(amount["value"]), amount["unit"], amount["original_literal"]),
                             (Decimal(2), "uL", "2 uL"))
        for row, path, literal, quote in (
            (used, "qualifiers.time", "11:15", "at 11:15"),
            (self.record("run"), "attributes.actual_start", "11:00", "started at 11:00"),
            (self.record("run", 2), "attributes.actual_end", "12:00", "ended at 12:00"),
            (self.record("blank"), "attributes.observation_time", "11:20", "At 11:20"),
            (self.record("signal"), "attributes.observation_time", "11:20", "At 11:20"),
        ):
            expected = {"kind": "instant", "value": f"2026-02-08T{literal}", "literal": literal,
                        "timezone": "unknown", "precision": "minute"}
            self.assert_fixture_fact(row, path, expected, "run", quote)
        for key, quantity, window in (("blank", 0, "blank"), ("signal", 24, "signal")):
            row = self.record(key)
            value = row["attributes"]["quantity"]
            self.assert_fixture_fact(row, "attributes.quantity", value, "run",
                                     f"{quantity} counts in the {window} window")
            self.assertEqual((Decimal(value["value"]), value["unit"], value["original_literal"]),
                             (Decimal(quantity), "counts", f"{quantity} counts"))
        for field in ("actual_start", "actual_end"):
            self.assertEqual(self.record("failed")["attributes"][field]["kind"], "unknown")

    def test_required_optional_and_unknown_fields(self):
        attempt = copy.deepcopy(self.record("failed"))
        edges = self.edges("attempt_realizes_plan", "failed") + self.edges("attempt_participates", "failed")
        self.assertNotIn("deviations", attempt["attributes"])
        self.assertTrue(is_unknown(attempt["attributes"]["operator"]))
        for bad in (None, "", "unknown", {"unknown": True, "reason": ""}):
            attempt["attributes"]["operator"] = bad
            with self.assertRaises(AssertionError):
                self.check_record(attempt, edges)
        del attempt["attributes"]["operator"]
        with self.assertRaises(AssertionError):
            self.check_record(attempt, edges)

    def test_exact_pins_and_logical_navigation(self):
        old = self.check_ref(ref("c2"), "pinned", ["configuration_revision"])
        current = self.check_ref({"mode": "logical", "id": "syn:c2"}, "logical", ["configuration_revision"])
        self.assertEqual((old["revision"], current["revision"]), (1, 2))
        for wrong in (ref("c2", 99), {"mode": "logical", "id": "syn:c2"}, ref("c2", True)):
            with self.assertRaises(AssertionError):
                self.check_ref(wrong, "pinned", ["configuration_revision"])
        self.assertEqual(self.record("signal-artifact")["availability"], "external_offline")
        self.assertEqual(self.record("dataset")["members"][0]["artifact_ref"], ref("signal-artifact"))

    def test_specimen_state_repeat_and_pending_roles(self):
        cut = self.record("cut")["attributes"]
        self.assertEqual([r["participant"] for r in cut["participants"] if r["role"] == "input"],
                         [ref("parent")])
        for child in ("piece-a", "piece-b"):
            self.assertEqual(self.edges("derived_from", child)[0]["object"], ref("parent"))
            self.assertIn(ref(child), [r["participant"] for r in cut["participants"] if r["role"] == "output"])
        self.assertEqual(self.edges("state_of", "surface-after")[0]["object"], ref("piece-a"))
        self.assertEqual(self.record("surface-after")["attributes"]["supersedes"], ref("surface-before"))
        self.assertEqual(self.record("rinse")["attributes"]["participants"][1]["evidence_status"], "pending")
        self.assertEqual(self.edges("attempt_realizes_plan", "failed")[0]["object"], ref("plan"))
        self.assertEqual(self.edges("attempt_realizes_plan", "run")[0]["object"], ref("plan"))
        self.assertEqual(self.record("plan", 2)["revision_of"], ref("plan"))
        self.assertEqual(self.record("failed")["attributes"]["status"], "failed")
        self.assertEqual(self.record("run")["attributes"]["status"], "completed")
        self.assertEqual({e["subject"]["id"] for e in self.edges("observation_of_attempt")
                          if e["object"] == ref("run")}, {"syn:blank", "syn:signal"})
        self.assertFalse([e for e in self.edges("observation_of_attempt") if e["object"] == ref("failed")])
        self.assertEqual(self.edges("planned_for", "batch")[0]["object"], ref("plan"))
        self.assertEqual(self.edges("actually_used_in", "batch")[0]["object"], ref("run"))
        unresolved = self.record("unresolved-observation")
        self.assertEqual(unresolved["unresolved"][0]["candidates"], [ref("piece-a"), ref("piece-b")])
        self.assertFalse(self.edges("observation_of_specimen", "unresolved-observation"))

    def test_physical_place_custody_and_file_location(self):
        location = self.edges("located_at", "piece-a")[0]
        self.assertEqual(location["object"], ref("cabinet"))
        self.assertEqual(self.edges("state_of", "custody")[0]["object"], ref("piece-a"))
        self.assertEqual(self.record("custody")["attributes"]["custodian"],
                         {"actor_id": "syn:actor:custodian"})
        self.assertFalse(self.catalog["relation_views"]["custody_of"]["independent_write"])
        with self.assertRaises(AssertionError):
            self.check_edge({**location, "object": ref("location")})
        with self.assertRaises(AssertionError):
            self.check_edge({**self.edges("state_of", "custody")[0], "object": ref("instrument")})

    def test_actor_and_identifier_slots(self):
        for identity in ("unknown", "A person's name", {"actor_id": "syn:actor:absent"},
                         {"actor_id": "syn:actor:operator", "reason": "alternate spelling"}):
            with self.assertRaises(AssertionError):
                self.check_slot({"type": "ActorRef", "allow_unknown": True}, identity)
        a, b = self.fixture["identifier_claims"]
        self.assertEqual(a["normalized_value"], b["normalized_value"])
        self.assertNotEqual(a["issuer_namespace"], b["issuer_namespace"])
        self.assertNotEqual(a["record_ref"], b["record_ref"])
        self.assertNotEqual(a["verification_status"], b["verification_status"])
        for claim in (a, b):
            self.check_source(claim["source"])
            self.check_ref(claim["record_ref"], "pinned", ["component"])
        self.assertNotIn("serial_claims", self.types["component"]["fields"])
        self.assertTrue(is_unknown(self.record("instrument")["attributes"]["product_model"]))

    def test_optical_path_and_configuration_history(self):
        path = self.record("pump-path")["attributes"]
        self.assertEqual(path["group_kind"], "optical_path")
        self.assertEqual(path["host_ref"], {"mode": "logical", "id": "syn:instrument"})
        binding = self.edges("binding_uses_instrument", "bind-c2")[0]
        self.assertEqual(binding["object"], ref("instrument"))
        with self.assertRaises(AssertionError):
            self.check_edge({**binding, "object": ref("pump-path")})
        c2 = self.record("c2")
        correction = self.record("c2", 2)
        c3 = self.record("c3")
        self.assertEqual(c2["id"], correction["id"])
        self.assertEqual(correction["revision_of"], ref("c2"))
        self.assertNotIn("supersedes", correction["attributes"])
        self.assertNotEqual(c3["id"], c2["id"])
        self.assertEqual(c3["attributes"]["supersedes"], ref("c2"))
        self.assertNotIn("revision_of", c3)
        self.assertEqual(c2["attributes"]["template_ref"], ref("template"))
        self.assertEqual(self.record("template")["attributes"]["template_version"], "v2")
        self.assertNotIn("template_version", c2["attributes"])
        pins = self.edges("binding_uses_configuration")
        self.assertEqual([(p["subject"], p["object"]) for p in pins if p["subject"]["revision"] == 1],
                         [(ref("bind-c2"), ref("c2")), (ref("bind-c3"), ref("c3"))])
        with self.assertRaises(AssertionError):
            self.check_edge({**pins[0], "object": ref("template")})

    def test_installation_adjustment_and_calibration(self):
        self.assertEqual(self.edges("replaces", "detector-new")[0]["object"], ref("detector-old"))
        self.assertEqual(self.record("epoch-1")["attributes"]["component_ref"],
                         self.record("epoch-2")["attributes"]["component_ref"])
        self.assertEqual(self.record("epoch-3")["attributes"]["component_ref"], ref("detector-new"))
        cal = self.record("calibration")["attributes"]
        self.assertNotEqual(cal["as_found"], cal["as_left"])
        self.assertEqual(self.record("adjustment")["type"], "adjustment")
        self.assertEqual(self.record("verify")["attributes"]["scope"], "Single reference-emitter condition")
        updated = self.record("calibration-updated")["attributes"]
        self.assertEqual(updated["supersedes"], ref("calibration"))
        self.assertEqual(updated["valid_to"]["kind"], "unknown")
        self.assertEqual(self.edges("binding_uses_calibration", "bind-c3")[0]["object"], ref("calibration"))
        binding = self.record("bind-c3")["attributes"]
        self.assertEqual(cal["valid_to"]["literal"], "11:45")
        replacement = self.record("detector-new")["attributes"]["lifecycle_status"]
        self.assertEqual(replacement["state"], "in_service")
        epoch = self.record("epoch-3")["attributes"]
        self.assertEqual(replacement["effective_time"], epoch["valid_from"])
        self.assertEqual(epoch["valid_to"]["kind"], "unknown")
        self.assertEqual((binding["binding_status"], binding["applicability"]), ("active", "reported"))
        self.assertNotIn("validity_status", self.types["configuration_use_binding"]["fields"])
        self.assertEqual(self.record("incident")["attributes"]["onset_time"]["kind"], "unknown")

    def test_binding_bounds_and_missing_evidence(self):
        definition = self.types["configuration_use_binding"]
        self.assertEqual(definition["conflict"]["key"], ["attempt.record_id", "instrument.record_id", "role"])
        self.assertEqual(definition["conflict"]["interval"], "half_open")
        self.assertEqual(definition["conflict"]["overlap"], "GROUP_ACTUAL_USE_CONFLICT")
        self.assertEqual(definition["conflict"]["indeterminate"], "GROUP_ACTUAL_USE_OVERLAP_UNKNOWN")
        self.assertEqual(self.record("bind-c2", 2)["revision_of"], ref("bind-c2"))
        self.assertEqual(self.edges("binding_uses_calibration", "bind-c2")[0]["object"], ref("calibration"))
        self.assertEqual(self.edges("binding_uses_calibration", "bind-c2", 2)[0]["object"],
                         ref("calibration-updated"))
        original_attempt = self.edges("binding_of_attempt", "bind-c2")[0]["object"]
        corrected_attempt = self.edges("binding_of_attempt", "bind-c2", 2)[0]["object"]
        self.assertEqual((original_attempt, corrected_attempt), (ref("run"), ref("run", 2)))
        self.assertEqual(original_attempt["id"], corrected_attempt["id"])
        path = definition["conflict"]["shared_transition_evidence"]
        left, right = self.record("bind-c2"), self.record("bind-c3")
        identity_fields = definition["conflict"]["shared_transition_identity"]
        transition = left["field_evidence"][path]
        right_transition = right["field_evidence"][path]
        self.assertEqual([self.attribute_at(transition, field) for field in identity_fields],
                         [self.attribute_at(right_transition, field) for field in identity_fields])
        self.assertEqual(self.check_anchor(transition["source_ref"], transition["anchor"]), "Switched to C3 at 11:30")
        malformed = copy.deepcopy(left)
        del malformed["field_evidence"]["attributes.effective_scope.end"]
        with self.assertRaises(AssertionError):
            self.check_binding_bounds(malformed)

    def test_unknown_binding_requires_either_pin_or_grounded_unknown(self):
        row = copy.deepcopy(self.record("bind-unresolved"))
        edges = self.edges("binding_of_attempt", "bind-unresolved") + self.edges("binding_uses_instrument", "bind-unresolved")
        self.assertFalse(self.edges("binding_uses_calibration", "bind-unresolved"))
        [known] = self.edges("binding_uses_configuration", "bind-c2")
        with self.assertRaises(AssertionError):
            self.check_record(row, edges + [{**known, "subject": ref("bind-unresolved")}])
        del row["unknowns"]
        with self.assertRaises(AssertionError):
            self.check_record(row, edges)

    def test_quantity_literal_zero_and_missing_unit(self):
        zero = self.record("blank")["attributes"]["quantity"]
        self.assertEqual(zero["value"], "0")
        self.assertEqual(zero["unit"], "counts")
        self.assertFalse(is_unknown(zero))
        for bad in ({**zero, "value": 0}, {**zero, "unit": ""}, {**zero, "unit": None},
                    {k: v for k, v in zero.items() if k != "definition"}):
            with self.assertRaises(AssertionError):
                self.check_quantity_literal(bad)

    def test_analysis_figure_manuscript_and_evidence(self):
        self.assertEqual(self.record("analysis-b")["attributes"]["alternative_of"], ref("analysis-a"))
        self.assertNotEqual(self.record("derived-a")["attributes"]["quantity"],
                            self.record("derived-b")["attributes"]["quantity"])
        self.assertEqual(self.edges("input_uses_configuration", "input-a")[0]["object"], ref("c2", 2))
        self.assertEqual(self.edges("binding_uses_configuration", "bind-c2")[0]["object"], ref("c2"))
        input_edge = self.edges("input_uses_configuration", "input-a")[0]
        with self.assertRaises(AssertionError):
            self.check_edge({**input_edge, "object": ref("bind-c2")})
        pin = self.edges("input_uses_selection", "input-a")[0]["object"]
        self.assertEqual(self.check_ref(pin, "pinned", ["selection"])["dataset_ref"], ref("dataset"))
        self.assertEqual(self.edges("manuscript_uses_figure", "version-1")[0]["object"], ref("figure"))
        self.assertEqual(self.edges("manuscript_uses_figure", "version-2")[0]["object"], ref("figure", 2))
        self.assertEqual(self.edges("corrects", "version-2")[0]["object"], ref("version-1"))
        self.assertEqual(self.record("version-1")["attributes"]["manuscript_status"], "submitted")
        for key, role in (("evidence", "supports"), ("evidence-other", "not_applicable")):
            evidence = self.record(key)["attributes"]
            self.assertEqual(evidence["role"], role)
            self.assertEqual(evidence["evidence"]["ref"], ref("derived-a"))
        self.assertNotEqual(self.record("evidence")["attributes"]["claim_revision"],
                            self.record("evidence-other")["attributes"]["claim_revision"])

    def test_incomplete_quantitative_and_publication_chains(self):
        manuscript_edge = self.edges("manuscript_uses_figure", "version-1")[0]
        with self.assertRaises(AssertionError):
            self.check_edge({**manuscript_edge, "object": {"mode": "logical", "id": "syn:figure"}})
        figure = copy.deepcopy(self.record("figure"))
        del figure["attributes"]["frozen_at"]
        with self.assertRaises(AssertionError):
            self.check_record(figure, [])
        figure = copy.deepcopy(self.record("figure"))
        src = figure["attributes"]["panels"][1]["sources"][0]
        src["role"] = "quantitative"
        with self.assertRaises(AssertionError):
            self.check_record(figure, [])
        package = copy.deepcopy(self.record("package"))
        self.assertTrue(package["attributes"]["limitations"])
        self.assertTrue(any(m["availability"] == "external_offline" for m in package["attributes"]["manifest"]))
        package["attributes"]["limitations"] = []
        with self.assertRaises(AssertionError):
            self.check_record(package, [])
        del package["attributes"]["limitations"]
        with self.assertRaises(AssertionError):
            self.check_record(package, [])
        no_source = {k: v for k, v in self.record("evidence").items() if k != "source"}
        with self.assertRaises(AssertionError):
            self.check_record(no_source, [])

    def test_dataset_member_resolution_is_not_retroactive(self):
        old = self.record("dataset")
        later = self.record("dataset", 2)
        unresolved = old["members"][1]
        self.assertEqual(unresolved["location_ref"], ref("location"))
        self.assertTrue(unresolved["unresolved_reason"])
        self.assertNotIn("artifact_ref", unresolved)
        self.assertNotIn(unresolved, later["members"])
        self.assertEqual(later["members"][1]["artifact_ref"], ref("background-artifact"))
        self.assertEqual(self.edges("input_uses_dataset", "input-a")[0]["object"], ref("dataset"))

    def test_authoritative_ds10_vectors_remain_distinct_from_fixture(self):
        cf01 = next(obj for obj in contract_json_section("2.8") if obj.get("group_key") == "cf01")
        operations = cf01["operations"]
        attempts = [op for op in operations if op.get("type") == "experiment_attempt"]
        self.assertTrue(self.types["experiment_attempt"]["fields"]["status"]["allow_unknown"])
        self.assertTrue(is_unknown(attempts[0]["attributes"]["status"]))
        bindings = [op for op in operations if op.get("type") == "configuration_use_binding"]
        conflict = self.types["configuration_use_binding"]["conflict"]
        self.assertEqual(len(bindings), 2)
        for op in bindings:
            self.assertLessEqual(set(conflict["bound_evidence"]), op["field_evidence"].keys())
            self.assertNotIn(conflict["shared_transition_evidence"], op["field_evidence"])
            self.assertNotIn("binding_status", op["attributes"])
        self.assertFalse(any(op.get("rel_type") == "binding_uses_calibration" for op in operations))
        self.assertEqual(self.types["configuration_use_binding"]["links"]["calibration_refs"]["min"], 0)

        pin01 = contract_json_section("5.6")
        proposal = next(obj for obj in pin01 if obj.get("schema") == "prims.proposal/1")
        approval = next(obj for obj in pin01 if "base" in obj and "approved_by" in obj)
        [group] = proposal["groups"]
        pins = [(end["existing_id"], end["expected_revision"])
                for op in group["operations"] if op["op"] == "add_relation"
                for end in (op["subject"], op["object"]) if "existing_id" in end]
        [record_id] = approval["base"]
        self.assertEqual(pins, [(record_id, 2), (record_id, 3)])
        self.assertEqual(approval["base"][record_id], [2, 3])
        self.assertEqual(approval["digest_profile"], "prims.canonical/python-sorted-json/1")

    def test_fixture_revision_lineage(self):
        for row in self.fixture["records"]:
            key, version = row["id"], row["revision"]
            if predecessor := row.get("revision_of"):
                self.assertEqual(predecessor, {"mode": "pinned", "id": key, "revision": version - 1})
                self.check_ref(predecessor, "pinned", [row["type"]])
                self.assertTrue(row["reason"])
            else:
                self.assertEqual(version, 1)
            if prior_state := row["attributes"].get("supersedes"):
                self.assertNotEqual(prior_state["id"], key)
                self.assertNotIn("revision_of", row)
        for revision in (1, 2):
            native_version = self.record(f"version-{revision}")["attributes"]["native_version_ref"]
            self.assertEqual(native_version, ref("native-manuscript", revision))
            self.check_ref(native_version, "pinned", ["artifact_revision"])


if __name__ == "__main__":
    unittest.main()
