"""In-process tests of the isolated A1 transport candidates."""

from __future__ import annotations

import json
import ssl
import unittest
from dataclasses import FrozenInstanceError, replace
from http.client import IncompleteRead

from prims.ai.https_adapter import HttpsAdapter, HttpsEndpoint, HttpsRoute
from prims.ai.limits import V1_LIMITS
from prims.ai.manual_bridge import import_reply, prepare_package
from prims.ai.transport import (MAX_HTTP_BODY_BYTES, MAX_REQUEST_BYTES, AttemptBinding,
                                 InstructionTemplate, RouteBinding, TransportRequest)


_CONTEXT = '{"note":"synthetic α","spaced": true}\n'.encode("utf-8")
_PROPOSAL = '{ "schema": "prims.proposal/1", "request_id": "req-1", "note": "α" }\r\n'
_TOKEN = "synthetic-secret"


def _message(content: str = _PROPOSAL) -> dict:
    return {"role": "assistant", "content": content, "refusal": None}


def _choice(content: str = _PROPOSAL) -> dict:
    return {"index": 0, "finish_reason": "stop", "message": _message(content)}


def _envelope(content: str = _PROPOSAL, *, choices: list | None = None) -> bytes:
    return json.dumps({"object": "chat.completion",
                       "choices": [_choice(content)] if choices is None else choices},
                      ensure_ascii=False).encode("utf-8")


class _Clock:
    now = 10.0

    def __call__(self) -> float:
        return self.now


class _Response:
    def __init__(self, body: bytes, *, status: int = 200, length: int | None = None):
        self.body = body
        self.status = status
        self.content_length = length
        self.content_encoding = None
        self.bytes_read = 0
        self.reads = []
        self.on_read = None
        self.read_error = None

    def read(self, size: int, *, timeout: float) -> bytes:
        self.reads.append((size, timeout))
        if self.read_error is not None:
            raise self.read_error
        chunk = self.body[self.bytes_read:self.bytes_read + size]
        self.bytes_read += len(chunk)
        if self.on_read is not None:
            self.on_read()
        return chunk


class _Connector:
    def __init__(self, response: _Response):
        self.response = response
        self.connects = []
        self.posts = []
        self.closes = 0
        self.connect_error = self.post_error = self.close_error = None
        self.on_connect = self.on_post = None

    def __call__(self, endpoint, *, tls_context, timeout):
        self.connects.append((endpoint, tls_context, timeout))
        if self.connect_error is not None:
            raise self.connect_error
        if self.on_connect is not None:
            self.on_connect(tls_context)
        return self

    def post(self, target, *, headers, body, timeout):
        self.posts.append((target, headers, body, timeout))
        if self.post_error is not None:
            raise self.post_error
        self.response.bytes_read = 0
        self.response.reads.clear()
        if self.on_post is not None:
            self.on_post()
        return self.response

    def close(self):
        self.closes += 1
        if self.close_error is not None:
            raise self.close_error


class HttpsTransportTests(unittest.TestCase):
    def setUp(self):
        self.binding = AttemptBinding("req-1", "attempt-1")
        self.route = RouteBinding("route-1", 1, "https", "synthetic recipient", "v1")
        self.config = HttpsRoute(self.route, "https://fixture.invalid:8443/v1/chat/completions",
                                 "synthetic-model", 128)
        self.request = TransportRequest(self.binding, self.route, _CONTEXT,
                                        InstructionTemplate("v1", "Synthetic instructions."), 20)
        self.clock = _Clock()
        self.response = _Response(_envelope())
        self.connector = _Connector(self.response)
        self.credential_calls = []

    def _credential(self, route):
        self.credential_calls.append(route)
        return _TOKEN

    def _send(self, *, config=None, request=None, credential=None):
        adapter = HttpsAdapter(config or self.config, connector=self.connector,
                               credential=credential or self._credential, clock=self.clock)
        return adapter.send(request or self.request)

    def test_fixed_endpoint_tls_deadline_and_exact_request_and_response_bytes(self):
        self.connector.on_connect = lambda _: setattr(self.clock, "now", 12)
        self.connector.on_post = lambda: setattr(self.clock, "now", 14)
        result = self._send()
        self.assertEqual((result.binding, result.outcome, result.delivery, result.http_status),
                         (self.binding, "response_received", "response_observed", 200))
        self.assertEqual(result.envelope_bytes, self.response.body)
        self.assertEqual(result.proposal_bytes, _PROPOSAL.encode("utf-8"))
        self.assertEqual(self.credential_calls, [self.route])
        [(endpoint, context, timeout)] = self.connector.connects
        self.assertEqual(endpoint, HttpsEndpoint("fixture.invalid", 8443, "/v1/chat/completions"))
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(timeout, 10)
        [(target, headers, body, timeout)] = self.connector.posts
        self.assertEqual(target, endpoint.target)
        self.assertEqual(timeout, 8)
        self.assertEqual(headers["Authorization"], f"Bearer {_TOKEN}")
        self.assertEqual(headers["Accept-Encoding"], "identity")
        sent = json.loads(body)
        self.assertIs(sent["stream"], False)
        self.assertEqual(sent["max_completion_tokens"], 128)
        self.assertEqual(sent["messages"][0]["content"], "Instruction template v1\nSynthetic instructions.")
        self.assertEqual(sent["messages"][1]["content"].encode("utf-8"), _CONTEXT)
        for withheld in ("req-1", "attempt-1", "synthetic recipient", _TOKEN):
            self.assertNotIn(withheld.encode("utf-8"), body)
        self.assertEqual(self.response.reads[0][1], 6)
        self.assertEqual(self.connector.closes, 1)
        self.assertNotIn("synthetic α", repr(self.request))
        self.assertNotIn("prims.proposal", repr(result))

    def test_invalid_or_ambiguous_endpoint_rejected_before_credential_and_connect(self):
        for url in ("http://fixture.invalid/v1", "https://fixture.invalid",
                    "https://who@fixture.invalid/v1", "https://fixture.invalid:65536/v1",
                    "https://fixture.invalid/v1?other=host", "https://fixture.invalid/v1#x",
                    "https://fixture.invalid//host", "https://fixture.invalid/v1/../v2",
                    "https://fixture.invalid/v1%2felsewhere", "https://fixture.invalid/v1\n"):
            with self.subTest(url=url):
                self.assertEqual(self._send(config=replace(self.config, endpoint=url)).detail,
                                 "invalid_endpoint")
        self.assertEqual(self.credential_calls, [])
        self.assertEqual(self.connector.connects, [])

    def test_route_revision_recipient_template_or_transport_mismatch(self):
        for route in (replace(self.route, revision=2), replace(self.route, recipient="other"),
                      replace(self.route, kind="manual_bridge")):
            self.assertEqual(self._send(request=replace(self.request, route=route)).detail, "route_mismatch")
        wrong_template = replace(self.request, template=InstructionTemplate("v2", "Text"))
        self.assertEqual(self._send(request=wrong_template).detail, "invalid_request")
        self.assertEqual(self.credential_calls, [])

    def test_request_cap_counts_actual_json_wire_bytes(self):
        fixed = 420
        too_many_bytes = replace(self.request, context_bytes=b"x" * MAX_REQUEST_BYTES)
        escaped = replace(self.request, context_bytes=b'"' * (MAX_REQUEST_BYTES - fixed))
        for req in (too_many_bytes, escaped):
            self.assertEqual(self._send(request=req).detail, "request_too_large")
        self.assertEqual(self.credential_calls, [])
        self.assertEqual(self.connector.connects, [])
        self._send()
        overhead = len(self.connector.posts[-1][2]) - len(_CONTEXT) - sum(
            _CONTEXT.count(ch) for ch in (b'"', b'\n')
        )
        at_cap = replace(self.request, context_bytes=b" " * (MAX_REQUEST_BYTES - overhead))
        self.assertEqual(self._send(request=at_cap).outcome, "response_received")
        self.assertEqual(len(self.connector.posts[-1][2]), MAX_REQUEST_BYTES)
        over_cap = replace(at_cap, context_bytes=at_cap.context_bytes + b" ")
        self.assertEqual(self._send(request=over_cap).detail, "request_too_large")
        self.assertEqual(len(self.connector.posts), 2)

    def test_tls_failure_and_downgrade_refuse_post(self):
        self.connector.connect_error = ssl.SSLCertVerificationError(_TOKEN)
        denied = self._send()
        self.assertEqual((denied.outcome, denied.detail), ("not_sent", "tls_verification_failed"))
        self.connector.connect_error = None
        self.connector.on_connect = lambda context: setattr(context, "check_hostname", False)
        denied = self._send()
        self.assertEqual((denied.outcome, denied.detail), ("not_sent", "tls_verification_failed"))
        self.assertEqual(self.connector.posts, [])
        self.assertEqual(self.connector.closes, 1)

    def test_redirect_and_http_failure_are_decisive_responses_without_retry(self):
        for status, detail in ((307, "redirect_refused"), (401, "http_status"), (503, "http_status")):
            with self.subTest(status=status):
                self.connector.response = _Response(_TOKEN.encode("ascii"), status=status)
                before = len(self.connector.posts)
                result = self._send()
                self.assertEqual((result.outcome, result.delivery, result.detail, result.http_status),
                                 ("http_error", "response_observed", detail, status))
                self.assertEqual(len(self.connector.posts), before + 1)
                self.assertEqual(self.connector.response.reads, [])
                self.assertIsNone(result.envelope_bytes)
                self.assertNotIn(_TOKEN, repr(result))

    def test_unsupported_success_status_is_rejected_before_body_read(self):
        body = _envelope()
        for status in (205, 206):
            with self.subTest(status=status):
                response = _Response(body, status=status, length=len(body))
                self.connector.response = response
                before = len(self.connector.posts)
                result = self._send()
                self.assertEqual((result.binding, result.outcome, result.delivery, result.detail, result.http_status),
                                 (self.binding, "response_rejected", "response_observed",
                                  "unsupported_success_status", status))
                self.assertEqual(response.reads, [])
                self.assertIsNone(result.envelope_bytes)
                self.assertIsNone(result.proposal_bytes)
                self.assertEqual(len(self.connector.posts), before + 1)

    def test_http_200_complete_response_extracts_exact_bytes(self):
        body = _envelope()
        self.connector.response = _Response(body, status=200, length=len(body))
        result = self._send()
        self.assertEqual((result.binding, result.outcome, result.delivery, result.http_status),
                         (self.binding, "response_received", "response_observed", 200))
        self.assertEqual(result.envelope_bytes, body)
        self.assertEqual(result.proposal_bytes, _PROPOSAL.encode("utf-8"))
        self.assertEqual(len(self.connector.posts), 1)

    def test_preflight_expiry_and_expiry_during_connect_are_not_sent(self):
        for deadline in (None, float("nan"), float("inf"), 10**400, "20"):
            self.assertEqual(self._send(request=replace(self.request, deadline=deadline)).detail,
                             "invalid_deadline")
        expired = self._send(request=replace(self.request, deadline=10))
        self.assertEqual((expired.outcome, expired.delivery), ("timeout", "not_sent"))
        self.assertEqual(self.credential_calls, [])
        self.connector.on_connect = lambda _: setattr(self.clock, "now", 20)
        expired = self._send()
        self.assertEqual((expired.outcome, expired.delivery), ("timeout", "not_sent"))
        self.assertEqual(len(self.connector.connects), 1)
        self.assertEqual(self.connector.posts, [])
        self.assertEqual(self.connector.closes, 1)

    def test_post_timeout_or_disconnect_has_uncertain_delivery_and_no_retry(self):
        for error, outcome in ((TimeoutError(_TOKEN), "timeout"), (ConnectionResetError(_TOKEN), "unknown")):
            with self.subTest(outcome=outcome):
                self.connector.post_error = error
                result = self._send()
                self.assertEqual((result.outcome, result.delivery), (outcome, "unknown"))
                self.assertIsNone(result.http_status)
                self.assertNotIn(_TOKEN, repr(result))
        self.assertEqual(len(self.connector.connects), 2)
        self.assertEqual(len(self.connector.posts), 2)
        self.assertEqual(self.connector.closes, 2)

    def test_late_headers_or_body_never_yield_proposal(self):
        self.connector.on_post = lambda: setattr(self.clock, "now", 20)
        late_headers = self._send()
        self.assertEqual((late_headers.outcome, late_headers.delivery), ("timeout", "response_observed"))
        self.assertEqual(self.response.reads, [])
        self.connector.on_post = None
        self.clock.now = 10
        self.response.on_read = lambda: setattr(self.clock, "now", 21)
        late_body = self._send()
        self.assertEqual((late_body.outcome, late_body.delivery), ("timeout", "response_observed"))
        self.assertIsNone(late_body.proposal_bytes)
        self.assertEqual(len(self.response.reads), 1)

    def test_secret_dependency_and_untrusted_errors_have_fixed_diagnostics(self):
        def unavailable(_route):
            raise RuntimeError(_TOKEN)

        unavailable_result = self._send(credential=unavailable)
        self.assertEqual(unavailable_result.detail, "credential_unavailable")
        error_result = self._send(credential=lambda _: "invalid\r\nheader")
        self.assertEqual(error_result.detail, "credential_unavailable")
        self.assertEqual(self.connector.connects, [])
        self.response.read_error = ValueError([_TOKEN])
        result = self._send()
        self.assertEqual((result.outcome, result.detail), ("unknown", "read_interrupted"))
        self.assertNotIn(_TOKEN, repr(result))
        self.response.read_error = None
        self.connector.close_error = RuntimeError(_TOKEN)
        self.assertEqual(self._send().outcome, "response_received")

    def test_framing_truncation_encoding_and_declared_oversize(self):
        self.connector.response = _Response(_envelope(), length=MAX_HTTP_BODY_BYTES + 1)
        self.assertEqual(self._send().detail, "body_too_large")
        self.assertEqual(self.connector.response.reads, [])
        body = _envelope()
        self.connector.response = _Response(body, length=len(body) + 1)
        self.assertEqual(self._send().detail, "truncated_body")
        self.connector.response = _Response(body, length=len(body) - 1)
        self.assertEqual(self._send().detail, "invalid_framing")
        self.connector.response = _Response(body)
        self.connector.response.read_error = IncompleteRead(b"partial")
        self.assertEqual(self._send().detail, "truncated_body")
        self.connector.response = _Response(body)
        self.connector.response.content_encoding = "gzip"
        self.assertEqual(self._send().detail, "unsupported_encoding")
        self.assertEqual(self.connector.response.reads, [])

    def test_unknown_length_body_and_utf8_proposal_byte_boundaries(self):
        body = _envelope()
        body_at_cap = body + b" " * (MAX_HTTP_BODY_BYTES - len(body))
        self.connector.response = _Response(body_at_cap)
        self.assertEqual(self._send().envelope_bytes, body_at_cap)
        oversized = _Response(body_at_cap + b" " * 100)
        self.connector.response = oversized
        self.assertEqual(self._send().detail, "body_too_large")
        self.assertEqual(oversized.bytes_read, MAX_HTTP_BODY_BYTES + 1)
        proposal_at_cap = _PROPOSAL + " " * (V1_LIMITS.proposal_payload_bytes - len(_PROPOSAL.encode("utf-8")))
        self.connector.response = _Response(_envelope(proposal_at_cap))
        self.assertEqual(self._send().proposal_bytes, proposal_at_cap.encode("utf-8"))
        self.connector.response = _Response(_envelope(proposal_at_cap + " "))
        self.assertEqual(self._send().detail, "proposal_too_large")

    def test_malformed_outer_json_and_multiple_or_nontext_choices(self):
        for body in (b'{"object":', b'\xff', _envelope() + b"{}", _envelope(choices=[]),
                     _envelope(choices=[_choice(), _choice()]),
                     _envelope(choices=[dict(_choice(), index=False)]),
                     _envelope(choices=[dict(_choice(), message={"role": "assistant", "content": ["x"]})]),
                     _envelope().replace(b'"choices"', b'"choices": [], "choices"', 1)):
            with self.subTest(body=body):
                self.connector.response = _Response(body)
                result = self._send()
                self.assertEqual((result.detail, result.envelope_bytes, result.proposal_bytes),
                                 ("malformed_envelope", body, None))

    def test_incomplete_tool_refusal_or_streaming_messages_are_rejected(self):
        for choice, detail in ((dict(_choice(), finish_reason="length"), "truncated_proposal"),
                               (dict(_choice(), finish_reason="tool_calls"), "malformed_envelope"),
                               (dict(_choice(), message=dict(_message(), tool_calls=[{}])), "malformed_envelope"),
                               (dict(_choice(), message=dict(_message(), refusal="refused")), "malformed_envelope"),
                               (dict(_choice(), delta={}), "malformed_envelope")):
            self.connector.response = _Response(_envelope(choices=[choice]))
            self.assertEqual(self._send().detail, detail)

    def test_no_repair_and_existing_v1_structural_limits(self):
        for proposal in (f"```json\n{_PROPOSAL}```", json.dumps(_PROPOSAL), _PROPOSAL + "{}",
                         '{"schema":"prims.proposal/1","schema":"prims.proposal/1"}',
                         '{"schema":"prims.proposal/1","x":NaN}', '{"schema":"prims.proposal/1","x":0.5}',
                         '{"schema":"prims.proposal/1","x":' + "[" * 13 + "]" * 13 + "}",
                         json.dumps({"schema": "prims.proposal/1", "x": "x" * 4001}),
                         '{"schema":"other/1"}'):
            with self.subTest(proposal=proposal[:80]):
                self.connector.response = _Response(_envelope(proposal))
                self.assertEqual(self._send().detail, "malformed_proposal")


class ManualBridgeTests(unittest.TestCase):
    def setUp(self):
        self.binding = AttemptBinding("req-1", "attempt-1")
        self.route = RouteBinding("manual-1", 1, "manual_bridge", "synthetic recipient", "v1")
        self.request = TransportRequest(self.binding, self.route, _CONTEXT,
                                        InstructionTemplate("v1", "Synthetic instructions."))

    def test_exact_immutable_input_and_reply_without_envelope_or_delivery_claim(self):
        package = prepare_package(self.request)
        self.assertEqual(package.label, "Temporary manual bridge")
        self.assertIs(package.context_bytes, _CONTEXT)
        self.assertIs(package.template, self.request.template)
        with self.assertRaises(FrozenInstanceError):
            package.binding = AttemptBinding("x", "y")
        result = import_reply(package, self.binding, _PROPOSAL)
        self.assertEqual((result.outcome, result.delivery), ("response_received", "manual_unverified"))
        self.assertEqual(result.proposal_bytes, _PROPOSAL.encode("utf-8"))
        self.assertIsNone(result.envelope_bytes)
        self.assertEqual(package.binding, self.binding)

    def test_association_uses_caller_binding_before_even_decoding_matching_paste(self):
        package = prepare_package(self.request)
        for binding in (AttemptBinding("req-1", "attempt-2"), AttemptBinding("req-2", "attempt-1")):
            mismatch = import_reply(package, binding, _PROPOSAL)
            self.assertEqual((mismatch.outcome, mismatch.detail), ("response_rejected", "binding_mismatch"))
            self.assertIsNone(mismatch.proposal_bytes)
        self.assertEqual(import_reply(package, self.binding, _PROPOSAL.replace("req-1", "req-2")).detail,
                         "binding_mismatch")

    def test_manual_limits_and_strict_json_without_repair(self):
        with self.assertRaisesRegex(ValueError, "^route_mismatch$"):
            prepare_package(replace(self.request, route=replace(self.route, kind="https")))
        with self.assertRaisesRegex(ValueError, "^request_too_large$"):
            prepare_package(replace(self.request, context_bytes=b" " * MAX_REQUEST_BYTES))
        package = prepare_package(self.request)
        for text in ("```" + _PROPOSAL + "```", _PROPOSAL + "{}", '{"schema":', "\ud800"):
            self.assertEqual(import_reply(package, self.binding, text).detail, "malformed_proposal")
        at_cap = _PROPOSAL + " " * (V1_LIMITS.proposal_payload_bytes - len(_PROPOSAL.encode("utf-8")))
        self.assertEqual(import_reply(package, self.binding, at_cap).proposal_bytes, at_cap.encode("utf-8"))
        self.assertEqual(import_reply(package, self.binding, at_cap + " ").detail, "proposal_too_large")
