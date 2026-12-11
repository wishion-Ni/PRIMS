"""Targeted hardening: malformed JSON bytes, exact typing, surrogates, identifier
guards and current-authority boundaries (Project Control B-P1 findings)."""

import ast
import copy
import inspect
import json
import re
import subprocess
import sys
import unittest

from support import FIXTURE, OWNER, PKG_ROOT, SliceTest, runtime_root
from prims_ds12 import canonical, fixture_model, native, recovery, service
from prims_ds12.proposal import BindingContext, validate
from prims_ds12.store import PrimsError, Store

HOSTILE = [[], {}, [[]], [{}], {"a": []}, True, False, 0, 1, -1, 1.0, 1e300, None, "", "x", "\u0000",
           {"unknown": True}, {"unknown": 1}, {"temp_id": []}, {"existing_id": [], "expected_revision": True}]


def paths(obj, prefix=()):
    yield prefix
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from paths(v, prefix + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from paths(v, prefix + (i,))


def at(obj, path):
    for p in path:
        obj = obj[p]
    return obj


def replaced(obj, path, value):
    obj = copy.deepcopy(obj)
    if not path:
        return copy.deepcopy(value)
    cur = obj
    for p in path[:-1]:
        cur = cur[p]
    cur[path[-1]] = copy.deepcopy(value)
    return obj


class MalformedBytesTests(SliceTest):
    """Each case: actual JSON bytes through response ingress -> typed outcome, no records."""

    def run_case(self, mutate_text):
        src = self.capture()
        req = self.request(src["source_id"])
        good = fixture_model.propose(req["context"])
        raw = mutate_text(json.loads(good), good).encode("utf-8")
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            service.ingest_response(self.store, OWNER, req["request_id"], raw)
        after = self.counts()
        for table in ("proposal", "object", "relation", "approval", "admission_receipt"):
            self.assertEqual(after[table], before[table], table)
        self.assertEqual(after["held_response"], before["held_response"] + 1)
        status = self.store.conn.execute("SELECT status FROM proposal_request WHERE request_id=?",
                                         (req["request_id"],)).fetchone()[0]
        self.assertEqual(status, "responded")  # attempt spent; a later response is late, not a retry
        return ctx.exception

    @staticmethod
    def setp(fn):
        def m(p, _t):
            fn(p)
            return json.dumps(p, ensure_ascii=False)
        return m

    def test_unhashable_and_mistyped_values_rejected(self):
        cases = {
            "group_key list": lambda p: p["groups"][0].__setitem__("group_key", ["g1"]),
            "group_key object": lambda p: p["groups"][0].__setitem__("group_key", {"k": 1}),
            "group_key empty": lambda p: p["groups"][0].__setitem__("group_key", ""),
            "temp_id list": lambda p: p["groups"][0]["operations"][0].__setitem__("temp_id", ["t"]),
            "temp_id number": lambda p: p["groups"][0]["operations"][0].__setitem__("temp_id", 7),
            "candidate_ids nested list": lambda p: p["unresolved"][0].__setitem__("candidate_ids", [["x"]]),
            "candidate_ids object": lambda p: p["unresolved"][0].__setitem__("candidate_ids", [{"id": 1}]),
            "temp reference object": lambda p: p["groups"][0]["operations"][1]["subject"].__setitem__("temp_id", {}),
            "temp reference list": lambda p: p["groups"][0]["operations"][1]["subject"].__setitem__("temp_id", [1]),
            "existing_id list": lambda p: p["groups"][0]["operations"][1]["object"].__setitem__("existing_id", ["x"]),
            "op list": lambda p: p["groups"][0]["operations"][0].__setitem__("op", ["create_object"]),
            "rel_type object": lambda p: p["groups"][0]["operations"][1].__setitem__("rel_type", {}),
            "request_id list": lambda p: p.__setitem__("request_id", ["r"]),
        }
        for name, fn in cases.items():
            with self.subTest(name):
                err = self.run_case(self.setp(fn))
                self.assertEqual((err.outcome, err.code), ("rejected", "invalid_proposal"), err.as_dict())

    def test_boolean_and_float_do_not_pass_as_marker_or_revision(self):
        cases = {
            "unknown 1": lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("attempt_count", {"unknown": 1}),
            "unknown 1.0": lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("attempt_count", {"unknown": 1.0}),
            "unknown extra key": lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("attempt_count", {"unknown": True, "v": 1}),
            "integer attr true": lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("attempt_count", True),
            "integer attr 3.0": lambda p: p["groups"][0]["operations"][0]["attributes"].__setitem__("attempt_count", 3.0),
            "source.revision true": lambda p: p["source"].__setitem__("revision", True),
            "source.revision 1.0": lambda p: p["source"].__setitem__("revision", 1.0),
            "expected_revision true": lambda p: p["groups"][0]["operations"][1]["object"].__setitem__("expected_revision", True),
            "expected_revision 1.0": lambda p: p["groups"][0]["operations"][1]["object"].__setitem__("expected_revision", 1.0),
            "anchor start false": lambda p: p["groups"][0]["operations"][0]["anchor"].__setitem__("start", False),
        }
        for name, fn in cases.items():
            with self.subTest(name):
                err = self.run_case(self.setp(fn))
                self.assertEqual((err.outcome, err.code), ("rejected", "invalid_proposal"), err.as_dict())

    def test_escaped_unpaired_surrogates_rejected_before_storage(self):
        for name, old, new in (
                ("high in label", '"measurement (fixture proposal)"', '"meas\\ud800urement"'),
                ("low in summary", '"reported measurement and resolved links"', '"x\\udfff"'),
                ("reversed pair", '"measurement (fixture proposal)"', '"\\ude00\\ud83d"'),
                ("in key", '"summary"', '"summ\\ud800ary"')):
            with self.subTest(name):
                err = self.run_case(lambda p, t: t.replace(old, new, 1))
                self.assertEqual((err.outcome, err.code), ("rejected", "malformed_response"), err.as_dict())
                self.assertIn("surrogate", err.message)

    def test_valid_escaped_surrogate_pair_accepted(self):
        src = self.capture()
        req = self.request(src["source_id"])
        good = fixture_model.propose(req["context"])
        raw = good.replace('"measurement (fixture proposal)"', '"m \\ud83d\\ude00"', 1).encode("utf-8")
        ready = service.ingest_response(self.store, OWNER, req["request_id"], raw)
        self.assertEqual(ready["review"]["groups"][0]["operations"][0]["label"], "m \U0001F600")

    def test_invalid_utf8_bytes_and_text_with_lone_surrogate(self):
        src = self.capture()
        req = self.request(src["source_id"])
        with self.assertRaises(PrimsError) as ctx:
            service.ingest_response(self.store, OWNER, req["request_id"], b'{"schema": "\xff"}')
        self.assertOutcome(ctx, "rejected", "malformed_response")
        req2 = self.request(src["source_id"])
        with self.assertRaises(PrimsError) as ctx:
            service.ingest_response(self.store, OWNER, req2["request_id"], '{"schema": "\ud800"}')
        self.assertOutcome(ctx, "rejected", "malformed_response")


class ValidatorFuzzTests(SliceTest):
    """Replace every node of a valid payload by each hostile value: validate() must
    return a report (never raise); anything it accepts must serialize canonically."""

    def test_validate_never_raises_on_structural_mutation(self):
        src = self.capture()
        req = self.request(src["source_id"])
        good = json.loads(fixture_model.propose(req["context"]))
        row = dict(self.store.conn.execute("SELECT * FROM proposal_request WHERE request_id=?",
                                           (req["request_id"],)).fetchone())
        ctx = service.binding_context(self.store, row)
        self.assertIsInstance(ctx, BindingContext)
        n = accepted = 0
        for path in list(paths(good)):
            for value in HOSTILE:
                n += 1
                mutated = replaced(good, path, value)
                report, _ = validate(mutated, ctx)  # must not raise
                if report.ok:
                    accepted += 1
                    canonical.canonical_bytes(mutated)
                    # Accepted only if the substitute has the exact JSON type of the original
                    # (no bool-for-int / float-for-int / object-for-text coercion), or is the
                    # exact unknown marker in an attribute slot.
                    original = at(good, path)
                    exact_unknown = (len(path) >= 2 and path[-2] == "attributes"
                                     and type(value) is dict and value == {"unknown": True}
                                     and value["unknown"] is True)
                    self.assertTrue(type(value) is type(original) or exact_unknown, (path, value))
                try:
                    canonical.strict_loads(json.dumps(mutated, ensure_ascii=False))
                except canonical.StrictJSONError:
                    pass
        self.assertGreater(n, 500)
        print(f"\n  fuzz: {n} mutations, {accepted} accepted (type-preserving only)", file=sys.stderr)


class IdentifierGuardTests(SliceTest):
    def test_surrogate_or_mistyped_identifiers_are_typed_rejections(self):
        bad_values = ["\ud800", ["x"], {"a": 1}, None, 5, "x" * 500]
        long_ok = {"capture text"}  # 500 chars is a legitimate note (limit 20000)
        calls = {
            "query actor": lambda v: service.query(self.store, v, self.dom),
            "query domain": lambda v: service.query(self.store, OWNER, v),
            "query term": lambda v: service.query(self.store, OWNER, self.dom, v),
            "candidates term": lambda v: service.list_candidates(self.store, OWNER, self.dom, v),
            "search term": lambda v: service.search_sources(self.store, OWNER, self.dom, v),
            "source view": lambda v: service.source_view(self.store, OWNER, v),
            "request source": lambda v: service.request_proposal(self.store, OWNER, v, []),
            "build_context": lambda v: service.build_context(self.store, OWNER, v),
            "review": lambda v: service.review(self.store, OWNER, v),
            "ingest request": lambda v: service.ingest_response(self.store, OWNER, v, b"{}"),
            "approve proposal": lambda v: service.approve_group(self.store, OWNER, v, 1, "g1", "d"),
            "admit op": lambda v: service.admit_group(self.store, OWNER, v, "p", 1, "g1", "d"),
            "admit revision": lambda v: service.admit_group(self.store, OWNER, "op", "p", v, "g1", "d"),
            "revise object": lambda v: service.revise_object(self.store, OWNER, v, 1),
            "domain label": lambda v: service.domain_by_label(self.store, v),
            "capture text": lambda v: service.capture_source(self.store, OWNER, self.dom, v),
            "manual label": lambda v: service.create_object_manual(self.store, OWNER, self.dom, "specimen", v),
            "verify ref": lambda v: native.verify_reference(self.store, OWNER, v),
            "bind root": lambda v: native.bind_root(self.store, OWNER, self.dom, v),
        }
        before = self.counts()
        for name, fn in calls.items():
            for v in bad_values:
                if name == "admit revision" and type(v) is int:
                    continue
                if name in long_ok and v == "x" * 500:
                    continue
                with self.subTest(f"{name}={v!r:.20}"):
                    try:
                        fn(v)
                    except PrimsError:
                        pass
                    except Exception as exc:  # pragma: no cover - this is the failure being guarded
                        self.fail(f"{name} raised uncontrolled {type(exc).__name__}")
        self.assertEqual(self.counts(), before)

    def test_reject_unknown_group_has_no_side_effect(self):
        _, _, ready = self.ready_proposal()
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            service.reject_group(self.store, OWNER, ready["proposal_id"], "g-nonexistent")
        self.assertOutcome(ctx, "rejected", "unknown_group")
        self.assertEqual(self.counts(), before)


class AuthorityBoundaryTests(SliceTest):
    def setUp(self):
        super().setUp()
        self.src = self.capture()
        self.req = self.request(self.src["source_id"])
        self.raw = fixture_model.propose(self.req["context"])

    def assertDeniedNoWrite(self, fn, code=None):
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            fn()
        self.assertOutcome(ctx, "denied", code)
        self.assertEqual(self.counts(), before)

    def test_signatures_take_explicit_actor(self):
        for fn in (service.build_context, service.review, service.ingest_response, service.query,
                   service.source_view, service.source_status, service.recent_sources):
            self.assertEqual(list(inspect.signature(fn).parameters)[1], "actor", fn.__name__)

    def test_stranger_cannot_build_context_review_or_ingest(self):
        ready = self.ingest(self.req, json.loads(self.raw))
        self.assertDeniedNoWrite(lambda: service.build_context(self.store, "stranger", self.req["request_id"]),
                                 "not_found_or_denied")
        self.assertDeniedNoWrite(lambda: service.review(self.store, "stranger", ready["proposal_id"]),
                                 "not_found_or_denied")
        req2 = self.request(self.src["source_id"])
        self.assertDeniedNoWrite(lambda: service.ingest_response(self.store, "stranger", req2["request_id"],
                                                                 self.raw))
        self.assertDeniedNoWrite(lambda: service.ingest_response(self.store, "stranger", "req_any", b"{}"))

    def test_unknown_and_unauthorized_are_indistinguishable(self):
        with self.assertRaises(PrimsError) as a:
            service.review(self.store, "stranger", "prop_does_not_exist")
        ready = self.ingest(self.req, json.loads(self.raw))
        with self.assertRaises(PrimsError) as b:
            service.review(self.store, "stranger", ready["proposal_id"])
        self.assertEqual(a.exception.as_dict(), b.exception.as_dict())

    def test_other_grantee_cannot_ingest_for_requester(self):
        other = service.add_domain(self.store, "colleague", "shared-lab", grantees=[])
        self.assertTrue(other)
        before = self.counts()
        res = service.ingest_response(self.store, "colleague", self.req["request_id"], self.raw)
        self.assertEqual((res["outcome"], res["code"]), ("held", "unmatched_request"))
        self.assertEqual(self.counts()["proposal"], before["proposal"])
        self.assertNotIn("review", res)
        # requester still able to deliver its own response
        self.assertEqual(service.ingest_response(self.store, OWNER, self.req["request_id"], self.raw)["outcome"],
                         "proposal_ready")

    def test_revoked_requester_loses_context_ingest_review_query(self):
        ready_req = self.request(self.src["source_id"])
        ready = self.ingest(ready_req, self.fixture_payload(ready_req))
        service.revoke_grants(self.store, OWNER, self.dom)
        self.assertDeniedNoWrite(lambda: service.build_context(self.store, OWNER, self.req["request_id"]))
        self.assertDeniedNoWrite(lambda: service.ingest_response(self.store, OWNER, self.req["request_id"],
                                                                 self.raw))
        self.assertDeniedNoWrite(lambda: service.review(self.store, OWNER, ready["proposal_id"]))
        self.assertDeniedNoWrite(lambda: service.query(self.store, OWNER, self.dom))
        self.assertDeniedNoWrite(lambda: service.source_status(self.store, OWNER, self.src["source_id"]))

    def test_context_not_rebuilt_for_answered_request(self):
        self.ingest(self.req, json.loads(self.raw))
        with self.assertRaises(PrimsError) as ctx:
            service.build_context(self.store, OWNER, self.req["request_id"])
        self.assertOutcome(ctx, "held", "request_not_sendable")

    def test_context_not_rebuilt_after_restore(self):
        recovery.backup(self.store, OWNER, self.run_dir / "bk")
        recovery.restore_inspect(self.run_dir / "bk", self.run_dir / "rs")
        with Store.open(self.run_dir / "rs") as r:
            with self.assertRaises(PrimsError) as ctx:
                service.build_context(r, OWNER, self.req["request_id"])
            self.assertOutcome(ctx, "held", "request_not_sendable")

    def test_cli_requires_actor_for_review_and_ingress(self):
        store_dir = self.store_dir
        self.store.close()
        base = [sys.executable, "-X", "utf8", "-B", "-m", "prims_ds12"]
        no_actor = subprocess.run(base + ["review", str(store_dir), "--proposal", "p"], cwd=PKG_ROOT,
                                  capture_output=True, timeout=60)
        self.assertEqual(no_actor.returncode, 2)  # argparse: --actor required
        stranger = subprocess.run(base + ["fixture-respond", str(store_dir), "--actor", "stranger",
                                          "--request", self.req["request_id"]], cwd=PKG_ROOT,
                                  capture_output=True, timeout=60)
        self.assertEqual(stranger.returncode, 3)
        self.assertEqual(json.loads(stranger.stdout.decode("utf-8"))["outcome"], "denied")
        self.store = Store.open(store_dir)


class TkBoundaryStaticTests(unittest.TestCase):
    """The Tk screen reaches data only through allowlisted service/recovery calls,
    passes the store and its actor, and never opens transactions or runs SQL."""

    ALLOWED = {
        "service": {"domain_by_label", "capture_source", "search_sources", "recent_sources", "source_status",
                    "request_proposal", "ingest_response", "review", "approve_group", "admit_group",
                    "reject_group", "query", "counts"},
        "recovery": {"backup", "restore_inspect"},
        "fixture_model": {"propose"},
    }

    def setUp(self):
        self.src = (PKG_ROOT / "prims_ds12" / "ui_tk.py").read_text(encoding="utf-8")
        self.tree = ast.parse(self.src)

    def test_imports_and_forbidden_tokens(self):
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = {a.name for a in node.names} | {getattr(node, "module", None) or ""}
                self.assertFalse(names & {"sqlite3", "os", "shutil", "subprocess"}, names)
        for token in (".conn", "execute(", ".begin(", ".commit(", ".rollback(", ".log(", "sqlite"):
            self.assertNotIn(token, self.src)
        sql = re.compile(r"\b(BEGIN\s+(IMMEDIATE|EXCLUSIVE|DEFERRED|TRANSACTION)|INSERT\s+INTO|"
                         r"UPDATE\s+\w+\s+SET|DELETE\s+FROM|SELECT\s+.+\s+FROM)\b", re.I)
        self.assertIsNone(sql.search(self.src))

    def test_service_calls_allowlisted_and_actor_bound(self):
        from prims_ds12 import recovery as rec, service as svc, fixture_model as fm
        modules = {"service": svc, "recovery": rec, "fixture_model": fm}
        seen = set()
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name):
                continue
            mod = node.value.id
            if mod in self.ALLOWED:
                self.assertIn(node.attr, self.ALLOWED[mod], f"{mod}.{node.attr}")
                seen.add((mod, node.attr))
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "call"):
                continue
            target = node.args[1]
            fn = getattr(modules[target.value.id], target.attr)
            params = list(inspect.signature(fn).parameters)
            passed = [ast.unparse(a) for a in node.args[2:]]
            if params[0] == "store":
                self.assertEqual(passed[0], "self.store", ast.unparse(node))
            if len(params) > 1 and params[1] == "actor":
                self.assertEqual(passed[1], "self.actor", ast.unparse(node))
        self.assertIn(("service", "admit_group"), seen)
        self.assertNotIn(("service", "create_object_manual"), seen)  # no review bypass from the screen

    def test_from_tk_joins_pairs_and_keeps_lone_surrogates(self):
        from prims_ds12.ui_tk import from_tk
        self.assertEqual(from_tk("a😀b"), "a\U0001F600b")
        self.assertEqual(from_tk("硅片"), "硅片")
        self.assertEqual(from_tk("x\ud800"), "x\ud800")  # left for typed service rejection


if __name__ == "__main__":
    unittest.main()
