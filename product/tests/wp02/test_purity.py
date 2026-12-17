"""Static boundary checks for pure WP02 logic and the isolated transport candidate.

Every module is inspected without importing it. Only https_adapter.py has
exceptions for HTTPS envelope encoding and the injected exchange. The typed
contract and manual codec have the same purity restrictions as legacy logic.
"""

from __future__ import annotations

import ast
from importlib.util import resolve_name
import re
import unittest
from pathlib import Path

AI = Path(__file__).resolve().parents[2] / "prims" / "ai"
HTTPS_ADAPTER = "https_adapter.py"
TRANSPORT_DEPENDENCIES = {
    "transport.py": {"envelope", "limits", "wire"},
    "manual_bridge.py": {"limits", "transport"},
    HTTPS_ADAPTER: {"transport"},
}

ALLOWED_IMPORTS = {"__future__", "calendar", "copy", "dataclasses", "hashlib", "json", "re", "typing"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input", "print"}
FORBIDDEN_ATTRS = {"now", "utcnow", "today", "time", "monotonic", "perf_counter", "environ", "getenv",
                   "urlopen", "connect", "system", "popen", "random", "uuid4", "sleep",
                   "write_text", "write_bytes", "read_text", "read_bytes", "mkdir", "unlink"}
FORBIDDEN_SQL = re.compile(r"\b(CREATE\s+TABLE|INSERT\s+INTO|ALTER\s+TABLE|PRAGMA)\b", re.I)
PROVIDER_MARKERS = ("https://", "http://", "socket", "dpapi", "api_key", "secret", "password", "bearer")
# The HTTPS endpoint pattern, injected credential local and Authorization construction.
HTTPS_MARKER_LIMITS = {"https://": 1, "secret": 5, "bearer": 3}
# These imports provide deadline math, typing, TLS policy and a framing exception.
# In particular, the HTTP connection classes and TLS I/O APIs stay unavailable.
HTTPS_IMPORTS = {"math", "ssl"}
HTTPS_FROM_IMPORTS = {"collections.abc": {"Callable", "Mapping"}, "http.client": {"IncompleteRead"}}
HTTPS_SSL_REFERENCES = {"SSLContext", "PROTOCOL_TLS_CLIENT", "CERT_REQUIRED", "SSLCertVerificationError"}
TRANSPORT_REFLECTION_CALLS = {"getattr", "setattr", "delattr", "globals", "locals", "vars"}
TRANSPORT_IO_ATTRS = {"read", "write", "open", "close", "post", "request", "send", "sendall",
                      "load_verify_locations", "load_default_certs", "load_cert_chain", "wrap_socket"}
HTTPS_IO_REFERENCES = {"response.read", "connection.close", "connection.post"}


def modules():
    return sorted(p for p in AI.glob("*.py"))


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


class PurityTest(unittest.TestCase):
    def test_modules_exist(self):
        names = {p.stem for p in modules()}
        self.assertTrue({"codes", "context", "envelope", "groups", "limits", "pipeline", "ports", "revision_set", "wire"} <= names)

    def test_only_allowlisted_standard_library_and_package_relative_imports(self):
        for path in modules():
            self.assert_import_boundary(path.name, parse(path))

    def assert_import_boundary(self, name, tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for imported in node.names:
                    if name == HTTPS_ADAPTER and imported.name in HTTPS_IMPORTS | {"json"}:
                        self.assertIsNone(imported.asname, f"{name}: alias would obscure capability checks")
                    else:
                        self.assertIn(imported.name.split(".")[0], ALLOWED_IMPORTS, f"{name}: import {imported.name}")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level == 0:
                    if name == HTTPS_ADAPTER and module in HTTPS_FROM_IMPORTS:
                        for imported in node.names:
                            self.assertIsNone(imported.asname, f"{name}: from {module}")
                            self.assertIn(imported.name, HTTPS_FROM_IMPORTS[module], f"{name}: from {module}")
                    else:
                        self.assertIn(module.split(".")[0], ALLOWED_IMPORTS, f"{name}: from {module}")
                        if name == HTTPS_ADAPTER:
                            self.assertNotEqual(module, "json", f"{name}: use the checked json namespace")
                else:
                    self.assertLessEqual(node.level, 1, f"{name}: parent-package import")
                    self.assertNotIn(module.split(".")[0], {"core", "store", "service", "catalog"})
                    if name in TRANSPORT_DEPENDENCIES:
                        self.assertIn(module, TRANSPORT_DEPENDENCIES[name], f"{name}: unapproved dependency")

    def test_no_io_clock_network_process_or_randomness(self):
        for path in modules():
            self.assert_effect_boundary(path.name, parse(path))

    def assert_effect_boundary(self, name, tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, FORBIDDEN_CALLS, f"{name}: {node.func.id}()")
                if name in TRANSPORT_DEPENDENCIES:
                    self.assertNotIn(node.func.id, TRANSPORT_REFLECTION_CALLS, f"{name}: {node.func.id}()")
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, FORBIDDEN_ATTRS, f"{name}: .{node.attr}")
                if name in TRANSPORT_DEPENDENCIES and node.attr in TRANSPORT_IO_ATTRS:
                    self.assertEqual(name, HTTPS_ADAPTER, f"{name}: .{node.attr}")
                    self.assertIn(ast.unparse(node), HTTPS_IO_REFERENCES, f"{name}: .{node.attr}")
                if name == HTTPS_ADAPTER and isinstance(node.value, ast.Name):
                    if node.value.id == "ssl":
                        self.assertIn(node.attr, HTTPS_SSL_REFERENCES, f"{name}: ssl.{node.attr}")
                    if node.value.id == "json":
                        self.assertIn(node.attr, {"dumps", "loads"}, f"{name}: json.{node.attr}")

    def test_calendar_arithmetic_is_used_only_to_validate_a_supplied_instant_and_no_clock_is_read(self):
        src = (AI / "context.py").read_text(encoding="utf-8")
        self.assertIn("calendar.monthrange", src)
        for path in modules():
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("datetime", text, path.name)
            if path.name != "context.py":
                self.assertNotIn("calendar", text, path.name)

    def test_no_second_canonical_serializer_or_digest_profile(self):
        for path in modules():
            self.assert_serializer_boundary(path.name, path.read_text(encoding="utf-8"))

    def assert_serializer_boundary(self, name, source):
        self.assertNotIn("sort_keys", source, name)
        self.assertNotIn("canonical_bytes", source, name)
        if name != HTTPS_ADAPTER:
            self.assertNotIn("separators", source, name)
            self.assertNotIn("json.dumps", source, name)
            return
        # One compact JSON encoding of the vendor request body. This cannot
        # replace the scientific context bytes or introduce a digest profile.
        tree = ast.parse(source)
        encoders = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and ast.unparse(node.func) == "json.dumps"]
        self.assertEqual((len(encoders), source.count("json.dumps"), source.count("separators")), (1, 1, 1))
        request_body = next(node for node in tree.body
                            if isinstance(node, ast.FunctionDef) and node.name == "_request_body")
        self.assertIn(encoders[0], set(ast.walk(request_body)))
        self.assertEqual([ast.unparse(arg) for arg in encoders[0].args], ["data"])
        self.assertEqual({kw.arg: ast.literal_eval(kw.value) for kw in encoders[0].keywords},
                         {"ensure_ascii": False, "separators": (",", ":")})

    def test_only_raw_byte_hashes_are_computed_locally(self):
        uses = {p.name: len(re.findall(r"hashlib\.sha256", p.read_text(encoding="utf-8"))) for p in modules()}
        self.assertEqual({k: v for k, v in uses.items() if v}, {"context.py": 1, "wire.py": 1})

    def test_no_ddl_provider_or_secret_artefacts(self):
        for path in modules():
            self.assert_artifact_boundary(path.name, path.read_text(encoding="utf-8"))

    def assert_artifact_boundary(self, name, source):
        self.assertIsNone(FORBIDDEN_SQL.search(source), name)
        limits = HTTPS_MARKER_LIMITS if name == HTTPS_ADAPTER else {}
        lower = source.lower()
        for word in PROVIDER_MARKERS:
            self.assertLessEqual(lower.count(word), limits.get(word, 0), f"{name} mentions {word!r}")
        if name == HTTPS_ADAPTER:
            tree = ast.parse(source)
            endpoint = next(node for node in tree.body if isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id == "_ENDPOINT"
                                    for target in node.targets))
            endpoint_parts = set(ast.walk(endpoint))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotIn("secret", node.value.lower(), "credential must come from the injection")
                    if "bearer" in node.value.lower():
                        self.assertEqual(node.value, "Bearer ", "only the header scheme is a literal")
                    if "https://" in node.value.lower():
                        self.assertIn(node, endpoint_parts, "HTTPS literal belongs in the endpoint pattern")

    def test_adapter_effects_are_single_injected_calls(self):
        self.assert_adapter_calls(parse(AI / HTTPS_ADAPTER))

    def assert_adapter_calls(self, tree):
        # Exactly one credential lookup, connection and POST, with no send
        # loop or fallback. The only repeated I/O is bounded response reads.
        adapter = next(node for node in tree.body
                       if isinstance(node, ast.ClassDef) and node.name == "HttpsAdapter")
        methods = {node.name: set(ast.walk(node)) for node in adapter.body if isinstance(node, ast.FunctionDef)}
        repeated = {child for node in ast.walk(tree)
                    if isinstance(node, (ast.For, ast.AsyncFor, ast.While,
                                         ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
                    for child in ast.walk(node)}
        for target, method in {"self._credential": "send", "self._connector": "send",
                               "self._exchange": "send", "connection.post": "_exchange",
                               "connection.close": "send", "response.read": "_read_body"}.items():
            calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                     and ast.unparse(node.func) == target]
            self.assertEqual(len(calls), 1, target)
            self.assertIn(calls[0], methods[method], target)
            references = [node for node in ast.walk(tree) if isinstance(node, ast.Attribute)
                          and isinstance(node.ctx, ast.Load) and ast.unparse(node) == target]
            self.assertEqual(references, [calls[0].func], f"{target}: aliased effect")
            if target != "response.read":
                self.assertNotIn(calls[0], repeated, target)

    def test_no_runtime_module_imports_candidate_transport(self):
        for path in sorted(AI.parent.rglob("*.py")):
            if path.parent != AI or path.name not in TRANSPORT_DEPENDENCIES:
                package = ".".join(path.relative_to(AI.parent.parent).parts[:-1])
                self.assert_no_candidate_imports(package, parse(path), path.name)

    def assert_no_candidate_imports(self, package, tree, name):
        boundary = {"prims.ai." + Path(path).stem for path in TRANSPORT_DEPENDENCIES}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level:
                    module = resolve_name("." * node.level + module, package)
                imported = [module, *(f"{module}.{alias.name}" for alias in node.names)]
            elif (isinstance(node, ast.Call) and node.args
                  and ast.unparse(node.func).split(".")[-1] in {"import_module", "__import__"}
                  and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                imported = [node.args[0].value]
            else:
                continue
            for target in imported:
                self.assertFalse(any(target == entry or target.startswith(entry + ".") for entry in boundary),
                                 f"{name}: activates isolated {target}")

    def test_legacy_and_pure_transports_do_not_inherit_adapter_exceptions(self):
        for name in ("context.py", "wire.py", "future_module.py", "https_adapter_extra.py",
                     "transport.py", "manual_bridge.py"):
            with self.subTest(module=name):
                with self.assertRaises(AssertionError):
                    self.assert_import_boundary(name, ast.parse("import ssl"))
                with self.assertRaises(AssertionError):
                    self.assert_serializer_boundary(name, "json.dumps(data)")
                with self.assertRaises(AssertionError):
                    self.assert_artifact_boundary(name, 'url = "https://fixture.invalid/"')

    def test_adapter_exceptions_exclude_effects_and_activation(self):
        for source in ("from http.client import HTTPSConnection", "import socket", "import os",
                       "import subprocess", "from ..service import request"):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.assert_import_boundary(HTTPS_ADAPTER, ast.parse(source))
        for source in ('open("file")', "os.getenv(value)", "ssl.create_default_context()",
                       "tls.load_cert_chain(cert)", "other_connection.post()", "getattr(tls, operation)"):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.assert_effect_boundary(HTTPS_ADAPTER, ast.parse(source))
        for source in ("import prims.ai.https_adapter", "from prims.ai import manual_bridge",
                       "from .ai.transport import TransportRequest",
                       'importlib.import_module("prims.ai.https_adapter")'):
            with self.subTest(source=source), self.assertRaises(AssertionError):
                self.assert_no_candidate_imports("prims", ast.parse(source), "runtime.py")

    def test_adapter_rejects_a_second_post_and_post_in_a_loop(self):
        source = (AI / HTTPS_ADAPTER).read_text(encoding="utf-8")
        post = "            response = connection.post(endpoint.target, headers=headers, body=body, timeout=timeout)"
        self.assertIn(post, source)
        for replacement in (post + "\n" + post, "            for _ in range(2):\n    " + post,
                            post + "\n            resend = connection.post"):
            with self.subTest(replacement=replacement), self.assertRaises(AssertionError):
                self.assert_adapter_calls(ast.parse(source.replace(post, replacement)))

    def test_all_package_files_are_in_the_authorized_directory(self):
        self.assertEqual(AI.name, "ai")
        self.assertEqual(AI.parent.name, "prims")
        extra = {p.name for p in AI.iterdir() if p.is_file()} - {p.name for p in modules()} - {"INTEGRATION_CONTRACT.md"}
        self.assertEqual(extra, set())


if __name__ == "__main__":
    unittest.main()
