"""Narrow synthetic-scenario driver contract for the DEV workspace.

The production application never creates a route, an egress grant or a fixture
response.  The DEV launcher injects an object implementing this protocol; all
route/grant/fixture seams remain below ``product/tests/wp06``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence


@dataclass(frozen=True)
class ScenarioDescriptor:
    scenario_id: str
    title: str
    description: str
    note_text: str
    title_i18n: Mapping[str, str] = field(default_factory=dict)
    description_i18n: Mapping[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"scenario_id": self.scenario_id, "title": self.title,
                "description": self.description, "note_text": self.note_text,
                "title_i18n": dict(self.title_i18n),
                "description_i18n": dict(self.description_i18n)}


class SyntheticScenarioDriver(Protocol):
    def scenarios(self) -> Sequence[ScenarioDescriptor]: ...

    def prepare_enrichment(self, *, facade: Any, actor: str, domain_id: str,
                           source_id: str, source_revision: int,
                           scenario_id: str) -> Mapping[str, Any]: ...

    def take_response(self, *, facade: Any, actor: str, domain_id: str,
                      attempt_id: str) -> bytes | None: ...
