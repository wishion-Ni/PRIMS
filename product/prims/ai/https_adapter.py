"""Isolated candidate HTTPS adapter for a single non-streaming chat JSON profile."""

from __future__ import annotations

import json
import math
import re
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.client import IncompleteRead
from typing import Protocol

from .transport import (MAX_HTTP_BODY_BYTES, MAX_REQUEST_BYTES, RouteBinding, TransportRequest,
                        TransportResult, inspect_proposal, request_parts)

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_ENDPOINT = re.compile(
    rf"https://(?P<host>{_LABEL}(?:\.{_LABEL})*)(?::(?P<port>[1-9][0-9]{{0,4}}))?"
    r"(?P<target>/[A-Za-z0-9_./~-]*)"
)
_BEARER = re.compile(r"[A-Za-z0-9._~+/\-]+=*")
_READ_CHUNK = 16 * 1024


@dataclass(frozen=True)
class HttpsRoute:
    binding: RouteBinding
    endpoint: str
    model: str
    max_completion_tokens: int


@dataclass(frozen=True)
class HttpsEndpoint:
    host: str
    port: int
    target: str


class HttpResponse(Protocol):
    status: int
    content_length: int | None
    content_encoding: str | None

    def read(self, size: int, *, timeout: float) -> bytes:
        """Read up to size octets, with empty bytes only at verified message end."""
        ...


class HttpsConnection(Protocol):
    def post(self, target: str, *, headers: Mapping[str, str], body: bytes,
             timeout: float) -> HttpResponse:
        """Submit exactly once and return final headers, with no redirect or retry."""
        ...

    def close(self) -> None:
        """Release the connection and any response without reading more body bytes."""
        ...


class HttpsConnector(Protocol):
    def __call__(self, endpoint: HttpsEndpoint, *, tls_context: ssl.SSLContext,
                 timeout: float) -> HttpsConnection:
        """Connect only to endpoint, provisioning trusted roots and verifying TLS/SNI.

        Use the supplied context with verification enabled and the exact host as
        server_hostname. No authorization header or request bytes at this stage.
        """
        ...


def _endpoint(url: str) -> HttpsEndpoint:
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("invalid_endpoint")
    match = _ENDPOINT.fullmatch(url)
    if match is None:
        raise ValueError("invalid_endpoint")
    host, port_text, target = match.group("host", "port", "target")
    port = int(port_text) if port_text else 443
    if (len(host) > 253 or port > 65535 or "//" in target
            or any(part in (".", "..") for part in target.split("/"))):
        raise ValueError("invalid_endpoint")
    return HttpsEndpoint(host, port, target)


def _request_body(route: HttpsRoute, request: TransportRequest) -> bytes:
    context, version, instructions = request_parts(request)
    if (not isinstance(route.model, str) or not route.model or len(route.model) > 256
            or type(route.max_completion_tokens) is not int or route.max_completion_tokens < 1):
        raise ValueError("invalid_route_profile")
    data = {
        "model": route.model,
        "max_completion_tokens": route.max_completion_tokens,
        "stream": False,
        "messages": [
            {"role": "system", "content": f"Instruction template {version}\n{instructions}"},
            {"role": "user", "content": context},
        ],
    }
    try:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except ValueError:
        raise ValueError("invalid_route_profile") from None
    if len(body) > MAX_REQUEST_BYTES:
        raise ValueError("request_too_large")
    return body


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _invalid_constant(_value: str) -> None:
    raise ValueError


class _ResponseRefused(ValueError):
    """Fixed local response error with a disclosure-safe reason."""


def _proposal_text(body: bytes) -> bytes:
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_keys,
                          parse_constant=_invalid_constant)
        if not isinstance(data, dict) or data.get("object") != "chat.completion":
            raise ValueError
        choices = data.get("choices")
        if not isinstance(choices, list) or len(choices) != 1:
            raise ValueError
        choice = choices[0]
        if (not isinstance(choice, dict) or type(choice.get("index")) is not int
                or choice["index"] != 0 or "delta" in choice):
            raise ValueError
        if choice.get("finish_reason") == "length":
            raise _ResponseRefused("truncated_proposal")
        if choice.get("finish_reason") != "stop":
            raise ValueError
        message = choice.get("message")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or any(message.get(key) is not None for key in
                       ("tool_calls", "function_call", "refusal", "audio"))
                or not isinstance(message.get("content"), str)):
            raise ValueError
        return message["content"].encode("utf-8")
    except _ResponseRefused:
        raise
    except (ValueError, RecursionError):
        raise _ResponseRefused("malformed_envelope") from None


class HttpsAdapter:
    def __init__(self, route: HttpsRoute, *, connector: HttpsConnector,
                 credential: Callable[[RouteBinding], str | None],
                 clock: Callable[[], float]) -> None:
        self._route = route
        self._connector = connector
        self._credential = credential
        self._clock = clock

    def _remaining(self, deadline: float) -> float:
        remaining = deadline - self._clock()
        if not math.isfinite(remaining) or remaining <= 0:
            raise TimeoutError
        return remaining

    def _read_body(self, response: HttpResponse, deadline: float) -> bytes:
        if response.content_encoding not in (None, "identity"):
            raise _ResponseRefused("unsupported_encoding")
        declared = response.content_length
        if declared is not None:
            if type(declared) is not int or declared < 0:
                raise _ResponseRefused("invalid_framing")
            if declared > MAX_HTTP_BODY_BYTES:
                raise _ResponseRefused("body_too_large")
        body = bytearray()
        while True:
            size = min(_READ_CHUNK, MAX_HTTP_BODY_BYTES - len(body) + 1)
            chunk = response.read(size, timeout=self._remaining(deadline))
            self._remaining(deadline)
            if not isinstance(chunk, bytes) or len(chunk) > size:
                raise _ResponseRefused("invalid_framing")
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > MAX_HTTP_BODY_BYTES:
                raise _ResponseRefused("body_too_large")
            if declared is not None and len(body) > declared:
                raise _ResponseRefused("invalid_framing")
        if declared is not None and len(body) != declared:
            raise _ResponseRefused("truncated_body")
        return bytes(body)

    def send(self, request: TransportRequest) -> TransportResult:
        binding = request.binding
        if request.route != self._route.binding or request.route.kind != "https":
            return TransportResult(binding, "not_sent", "not_sent", "route_mismatch")
        deadline = request.deadline
        try:
            deadline = float(deadline) if type(deadline) in (int, float) else math.nan
        except OverflowError:
            deadline = math.nan
        if not math.isfinite(deadline):
            return TransportResult(binding, "not_sent", "not_sent", "invalid_deadline")
        try:
            endpoint = _endpoint(self._route.endpoint)
            body = _request_body(self._route, request)
        except ValueError as exc:
            return TransportResult(binding, "not_sent", "not_sent", str(exc))
        try:
            self._remaining(deadline)
            secret = self._credential(request.route)
        except TimeoutError:
            return TransportResult(binding, "timeout", "not_sent", "deadline_or_timeout")
        except Exception:
            return TransportResult(binding, "not_sent", "not_sent", "credential_unavailable")
        if not isinstance(secret, str) or len(secret) > 4096 or not _BEARER.fullmatch(secret):
            return TransportResult(binding, "not_sent", "not_sent", "credential_unavailable")
        headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json",
                   "Accept": "application/json", "Accept-Encoding": "identity"}
        try:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            connection = self._connector(endpoint, tls_context=tls, timeout=self._remaining(deadline))
        except TimeoutError:
            return TransportResult(binding, "timeout", "not_sent", "deadline_or_timeout")
        except ssl.SSLCertVerificationError:
            return TransportResult(binding, "not_sent", "not_sent", "tls_verification_failed")
        except Exception:
            return TransportResult(binding, "not_sent", "not_sent", "connect_failed")
        try:
            if not tls.check_hostname or tls.verify_mode != ssl.CERT_REQUIRED:
                return TransportResult(binding, "not_sent", "not_sent", "tls_verification_failed")
            return self._exchange(connection, request, endpoint, headers, body, deadline)
        finally:
            try:
                connection.close()
            except Exception:
                # Cleanup cannot erase a received response or establish delivery.
                pass

    def _exchange(self, connection: HttpsConnection, request: TransportRequest,
                  endpoint: HttpsEndpoint, headers: Mapping[str, str], body: bytes,
                  deadline: float) -> TransportResult:
        binding = request.binding
        try:
            timeout = self._remaining(deadline)
        except TimeoutError:
            return TransportResult(binding, "timeout", "not_sent", "deadline_or_timeout")
        try:
            response = connection.post(endpoint.target, headers=headers, body=body, timeout=timeout)
            status = response.status
        except TimeoutError:
            return TransportResult(binding, "timeout", "unknown", "deadline_or_timeout")
        except Exception:
            return TransportResult(binding, "unknown", "unknown", "post_interrupted")
        if type(status) is not int or not 200 <= status <= 599:
            return TransportResult(binding, "unknown", "unknown", "invalid_http_status")
        try:
            self._remaining(deadline)
            if 300 <= status < 400:
                return TransportResult(binding, "http_error", "response_observed", "redirect_refused", status)
            if status >= 400:
                return TransportResult(binding, "http_error", "response_observed", "http_status", status)
            if status != 200:
                return TransportResult(binding, "response_rejected", "response_observed",
                                       "unsupported_success_status", status)
            envelope = self._read_body(response, deadline)
        except TimeoutError:
            return TransportResult(binding, "timeout", "response_observed", "deadline_or_timeout", status)
        except IncompleteRead:
            return TransportResult(binding, "response_rejected", "response_observed", "truncated_body", status)
        except _ResponseRefused as exc:
            return TransportResult(binding, "response_rejected", "response_observed", str(exc), status)
        except Exception:
            return TransportResult(binding, "unknown", "response_observed", "read_interrupted", status)
        try:
            proposal = _proposal_text(envelope)
        except _ResponseRefused as exc:
            return TransportResult(binding, "response_rejected", "response_observed",
                                   str(exc), status, envelope)
        validation = inspect_proposal(proposal)
        if isinstance(validation, str):
            return TransportResult(binding, "response_rejected", "response_observed",
                                   validation, status, envelope)
        try:
            self._remaining(deadline)
        except TimeoutError:
            return TransportResult(binding, "timeout", "response_observed",
                                   "deadline_or_timeout", status, envelope)
        return TransportResult(binding, "response_received", "response_observed",
                               http_status=status, envelope_bytes=envelope, proposal_bytes=proposal)
