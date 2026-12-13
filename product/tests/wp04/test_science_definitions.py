
"""Pure checks of the WP04 draft and its synthetic fixture, without product imports."""

import copy
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
DEFINITIONS = ROOT / "product/prims/catalog/definitions/science-v1.json"
FIXTURE = ROOT / "product/fixtures/science/optical-coupon-v1.json"
DS10 = ROOT / "architecture/DS10_R1_MINIMUM_CONTRACT.md"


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
            if shape.get("allow_unresolved") and isinstance(value, dict) and "mention" in value:
                self.assertTrue(value["mention"] and value["reason"])
                self.assertEqual(set(value), {"mention", "reason", "candidate_ids"})
            else:
                self.check_ref(value, shape["mode"], shape["targets"])
        elif kind in self.shapes:
            child = self.shapes[kind]
            if isinstance(child.get("type"), str):
                self.check_slot(child, value)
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
            self.assertEqual(self.current.get(value["actor_id"], {}).get("type"), "actor")
        elif kind == "TypeRef":
            self.assertIsInstance(value, dict)
            self.assertEqual(set(value), {"id", "version"})
            self.assertRegex(value["id"], r"^[a-z][a-z0-9_.]*@[1-9][0-9]*$")
            self.assertIs(type(value["version"]), int)
            self.assertGreater(value["version"], 0)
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
        """Check only the absolute/unknown forms used in this example."""
        self.assertIsInstance(value, dict)
        self.assertIn(value.get("kind"), {"instant", "interval", "unknown"})
        if value["kind"] == "unknown":
            self.assertTrue(isinstance(value.get("reason"), str) and value["reason"].strip())
            self.assertNotIn("value", value)
        elif value["kind"] == "interval":
            self.check_time_literal(value["start"])
            self.check_time_literal(value["end"])
        else:
            self.assertIn(value.get("precision"), {"day", "minute"})
            self.assertTrue(value["literal"])
            if value["precision"] == "day":
                self.assertRegex(value["value"], r"^\d{4}-\d{2}-\d{2}$")
                self.assertEqual(value["timezone"], "unknown")
            else:
                self.assertEqual(value["timezone"], "+00:00")
                self.assertRegex(value["value"], r"T\d{2}:\d{2}\+00:00$")

    def check_quantity_literal(self, value):
        self.assertIsInstance(value, dict)
        self.assertLessEqual({"definition", "value", "unit", "original_literal",
                              "uncertainty", "reported_precision", "status"}, value.keys())
        self.check_slot({"type": "TypeRef"}, value["definition"])
        self.assertIsInstance(value["value"], str)
        self.assertRegex(value["value"], r"^-?\d+(?:\.\d+)?$")
        self.assertIsInstance(value["unit"], str)
        self.assertTrue(value["unit"].strip())
        self.assertTrue(value["original_literal"].endswith(" " + value["unit"]))
        self.assertEqual(value["status"], "known")
        self.assertEqual(value["uncertainty"], {"kind": "unknown"})
        self.assertTrue(is_unknown(value["reported_precision"]))

    def check_ref(self, value, mode, targets):
        self.assertIsInstance(value, dict)
        self.assertEqual(value.get("mode"), mode)
        self.assertIsInstance(value.get("id"), str)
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
        self.assertEqual(source.get("kind"), "manual_entry")
        self.assertIn(source.get("id"), self.fixture["sources"])
        self.assertEqual(source.get("revision"), self.fixture["sources"][source["id"]]["revision"])

    def check_record(self, row, edges):
        definition = self.types[row["type"]]
        self.assertEqual(row["type_version"], definition["type_version"])
        self.assertTrue(row.get("source"), "attributable source required")
        for source in row["source"]:
            self.check_source(source)
        self.outline(definition["fields"], row["attributes"])
        links = definition.get("links", {})
        unknowns = {state["slot"]: state["reason"] for state in row.get("unknowns", [])}
        self.assertEqual(len(unknowns), len(row.get("unknowns", [])))
        self.assertLessEqual(unknowns.keys(), links.keys())
        for name, link in links.items():
            matching = [e for e in edges if e["type"] == link["relation"]]
            if name in unknowns:
                self.assertTrue(link.get("unknown_slot"))
                self.assertFalse(matching, "known edge and explicit unknown cannot coexist")
                self.assertTrue(unknowns[name].strip())
                entry = row.get("field_evidence", {}).get(f"unknowns.{name}", {})
                self.assertEqual(entry.get("basis"), "unknown")
                self.assertEqual(entry.get("reason"), unknowns[name])
            else:
                self.assertGreaterEqual(len(matching), link["min"], f"missing {name}")
                if link["max"] is not None:
                    self.assertLessEqual(len(matching), link["max"], f"duplicate {name}")

        values = row["attributes"]
        for condition in definition.get("required_when", []):
            if values[condition["when"]] in condition["in"]:
                self.assertIn(condition["field"], values)

        if row["type"] in {"specimen_state", "instrument_state"}:
            slot = "custodian" if values["aspect"] == "custody" else "value"
            other = "value" if slot == "custodian" else "custodian"
            self.assertIn(slot, values)
            self.assertNotIn(other, values)
            if slot == "custodian":
                endpoint = next(edge["object"] for edge in edges if edge["type"] == "state_of")
                self.check_ref(endpoint, "pinned", definition["custody_subjects"])
        elif row["type"] == "configuration_use_binding":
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

    def check_binding_bounds(self, row):
        scope = row["attributes"]["effective_scope"]
        if scope.get("kind") != "interval":
            return
        source_text = self.fixture["sources"][row["source"][0]["id"]]["text"]
        for path in self.types[row["type"]]["conflict"]["bound_evidence"]:
            evidence = row.get("field_evidence", {}).get(path, {})
            self.assertEqual(evidence.get("basis"), "source_anchor")
            anchor = evidence["anchor"]
            self.assertLessEqual(0, anchor["start"])
            self.assertLess(anchor["start"], anchor["end"])
            self.assertLessEqual(anchor["end"], len(source_text))
            self.assertEqual(source_text[anchor["start"]:anchor["end"]], anchor["quote"])

    def check_edge(self, edge):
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
        self.assertEqual(edge["evidence_status"], "stated")
        self.check_source(edge["source"])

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
                self.check_record(row, [e for e in self.fixture["relations"]
                                        if e["subject"] == {"mode": "pinned", "id": row["id"],
                                                           "revision": row["revision"]}])
        for edge in self.fixture["relations"]:
            with self.subTest(relation=edge["type"], subject=edge["subject"]):
                self.check_edge(edge)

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
        self.assertGreater(binding["effective_scope"]["end"]["value"], cal["valid_to"]["value"])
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
        self.assertEqual(left["field_evidence"][path], right["field_evidence"][path])
        anchor = left["field_evidence"][path]["anchor"]
        self.assertEqual(self.fixture["sources"][left["source"][0]["id"]]["text"][anchor["start"]:anchor["end"]],
                         "Switched to C3 at 11:30")
        malformed = copy.deepcopy(left)
        del malformed["field_evidence"]["attributes.effective_scope.end"]
        with self.assertRaises(AssertionError):
            self.check_binding_bounds(malformed)

    def test_unknown_binding_requires_either_pin_or_grounded_unknown(self):
        row = copy.deepcopy(self.record("bind-unresolved"))
        edges = self.edges("binding_of_attempt", "bind-unresolved") + self.edges("binding_uses_instrument", "bind-unresolved")
        self.assertFalse(self.edges("binding_uses_calibration", "bind-unresolved"))
        with self.assertRaises(AssertionError):
            self.check_record(row, edges + self.edges("binding_uses_configuration", "bind-c2"))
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
        self.assertEqual(self.record("version-1")["attributes"]["manuscript_status"], "published")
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
            native_version = self.record(f"version-{revision}")["native_version_ref"]
            self.assertEqual(native_version, ref("native-manuscript", revision))
            self.check_ref(native_version, "pinned", ["artifact_revision"])


if __name__ == "__main__":
    unittest.main()
