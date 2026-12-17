"""Temporary manual bridge codecs for exact in-memory packages and pasted replies."""

from __future__ import annotations

from dataclasses import dataclass, field

from .limits import V1_LIMITS
from .transport import (AttemptBinding, InstructionTemplate, RouteBinding, TransportRequest,
                        TransportResult, inspect_proposal, request_parts)

MANUAL_LABEL = "Temporary manual bridge"


@dataclass(frozen=True)
class ManualPackage:
    binding: AttemptBinding
    route: RouteBinding
    context_bytes: bytes = field(repr=False)
    template: InstructionTemplate
    label: str = field(default=MANUAL_LABEL, init=False)


def prepare_package(request: TransportRequest) -> ManualPackage:
    """Keep local association metadata separate from the context and instructions."""
    if request.route.kind != "manual_bridge":
        raise ValueError("route_mismatch")
    request_parts(request)
    return ManualPackage(request.binding, request.route, request.context_bytes, request.template)


def import_reply(package: ManualPackage, binding: AttemptBinding, pasted: str) -> TransportResult:
    """Associate a paste by the caller's exact request/attempt before inspecting the reply."""
    def rejected(detail: str) -> TransportResult:
        return TransportResult(binding, "response_rejected", "manual_unverified", detail)

    if package.route.kind != "manual_bridge" or binding != package.binding:
        return rejected("binding_mismatch")
    if not isinstance(pasted, str):
        return rejected("malformed_proposal")
    if len(pasted) > V1_LIMITS.proposal_payload_bytes:
        return rejected("proposal_too_large")
    try:
        payload = pasted.encode("utf-8")
    except UnicodeError:
        return rejected("malformed_proposal")
    parsed = inspect_proposal(payload)
    if isinstance(parsed, str):
        return rejected(parsed)
    if parsed.value.get("request_id") != binding.request_id:
        return rejected("binding_mismatch")
    return TransportResult(binding, "response_received", "manual_unverified", proposal_bytes=payload)
