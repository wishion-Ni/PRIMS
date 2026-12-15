"""DS-10 §3.3 provisional V1 limits (changing one requires a profile/contract version bump)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class Limits:
    capture_text_scalars: int = 20_000
    proposal_payload_bytes: int = 64 * 1024
    string_code_points: int = 4_000
    json_depth: int = 12
    object_keys: int = 64
    list_items: int = 200
    groups_per_proposal: int = 16
    operations_per_proposal: int = 64
    operations_per_group: int = 32
    temp_ids: int = 64
    unresolved_mentions: int = 64
    candidate_snapshot: int = 100
    integer_abs: int = 2**53
    decimal_quantity_chars: int = 64


V1_LIMITS: Final = Limits()
