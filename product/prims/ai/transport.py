"""Candidate transport boundary for caller-bound, already disclosed requests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from .envelope import SCHEMA
from .limits import V1_LIMITS
from .wire import ParsedResponse, RawResponse, parse_response

MAX_REQUEST_BYTES = 512 * 1024
MAX_HTTP_BODY_BYTES = 256 * 1024
Outcome = Literal["not_sent", "timeout", "unknown", "http_error", "response_rejected",
                  "response_received"]
Delivery = Literal["not_sent", "unknown", "response_observed", "manual_unverified"]
ProposalError = Literal["proposal_too_large", "malformed_proposal"]


@dataclass(frozen=True)
class AttemptBinding:
    request_id: str
    attempt_id: str


@dataclass(frozen=True)
class RouteBinding:
    """Exact route revision and disclosure recipient supplied by the caller."""

    route_id: str
    revision: int
    kind: Literal["https", "manual_bridge"]
    recipient: str
    template_version: str


@dataclass(frozen=True)
class InstructionTemplate:
    version: str
    text: str = field(repr=False)


@dataclass(frozen=True)
class TransportRequest:
    binding: AttemptBinding
    route: RouteBinding
    context_bytes: bytes = field(repr=False)
    template: InstructionTemplate
    deadline: float | None = None  # Absolute monotonic time, required for HTTPS.


@dataclass(frozen=True)
class TransportResult:
    binding: AttemptBinding
    outcome: Outcome
    delivery: Delivery
    detail: str | None = None
    http_status: int | None = None
    envelope_bytes: bytes | None = field(default=None, repr=False)
    proposal_bytes: bytes | None = field(default=None, repr=False)


class Transport(Protocol):
    def send(self, request: TransportRequest) -> TransportResult: ...


def request_parts(request: TransportRequest) -> tuple[str, str, str]:
    """Check the local binding and return exact, UTF-8-round-trippable wire text."""
    binding = request.binding
    route = request.route
    version = request.template.version
    instructions = request.template.text
    if (not all(isinstance(value, str) and value for value in
                (binding.request_id, binding.attempt_id, route.route_id, route.recipient,
                 version, instructions))
            or type(route.revision) is not int or route.revision < 1
            or version != route.template_version
            or not isinstance(request.context_bytes, bytes) or not request.context_bytes):
        raise ValueError("invalid_request")
    if len(request.context_bytes) + len(version) + len(instructions) > MAX_REQUEST_BYTES:
        raise ValueError("request_too_large")
    try:
        context = request.context_bytes.decode("utf-8")
        template_bytes = len(version.encode("utf-8")) + len(instructions.encode("utf-8"))
    except UnicodeError:
        raise ValueError("invalid_request") from None
    if len(request.context_bytes) + template_bytes > MAX_REQUEST_BYTES:
        raise ValueError("request_too_large")
    return context, version, instructions


def inspect_proposal(payload: bytes) -> ParsedResponse | ProposalError:
    """Apply the existing V1 wire limits and schema marker at the codec boundary."""
    if len(payload) > V1_LIMITS.proposal_payload_bytes:
        return "proposal_too_large"
    parsed = parse_response(RawResponse.of(payload))
    if not isinstance(parsed, ParsedResponse) or parsed.value.get("schema") != SCHEMA:
        return "malformed_proposal"
    return parsed
