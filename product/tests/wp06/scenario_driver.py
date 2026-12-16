"""Test-only synthetic scenario driver for the WP06 workspace.

This module owns every L1 test seam: route creation, egress grant registration,
deterministic dev-fixture registration and fixture-response take.  Production
WP06 modules receive this object through injection and never import this file.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Sequence

from prims.service import request as request_service
from prims.ui.common.scenarios import ScenarioDescriptor
from tests.wp02.wp02_support.l1kit import (
    L1Env,
    SOURCE_TEXT,
    blocked_group,
    measure_group,
    proposal,
)

SCENARIO_ID = "l1-measurement-fixture"


class SyntheticScenarioDriver:
    """Single-process DEV driver for the accepted deterministic L1 fixture."""

    def __init__(self) -> None:
        self._descriptor = ScenarioDescriptor(
            scenario_id=SCENARIO_ID,
            title="L1 measurement fixture (synthetic)",
            description=(
                "Explicit synthetic scenario. The deterministic fixture builds three groups: "
                "g1 valid, g2 blocked, and g3 duplicate-content advisory review; it also "
                "contains one unresolved 'noisy' mention. Only this exact note text is supported."
            ),
            note_text=SOURCE_TEXT,
            title_i18n={
                "en": "L1 measurement fixture (synthetic)",
                "zh-Hans": "L1 测量示例（合成）",
            },
            description_i18n={
                "en": (
                    "Explicit synthetic scenario. The deterministic fixture builds three groups: "
                    "g1 valid, g2 blocked, and g3 duplicate-content advisory review; it also "
                    "contains one unresolved 'noisy' mention. Only this exact note text is supported."
                ),
                "zh-Hans": (
                    "明确的合成场景。确定性示例会构建三个分组：g1 有效、g2 受阻、g3 可能重复的审核提示；"
                    "还包含一个未解析的“noisy”提及。仅支持此精确笔记文本。"
                ),
            },
        )
        self._env: L1Env | None = None
        self._facade: Any = None
        self._actor: str | None = None
        self._domain: str | None = None

    def scenarios(self) -> Sequence[ScenarioDescriptor]:
        return (self._descriptor,)

    def _ensure_env(self, facade: Any, actor: str, domain_id: str) -> L1Env:
        if self._env is not None and (self._facade is not facade or self._actor != actor
                                      or self._domain != domain_id):
            self._env.cleanup()
            self._env = None
        if self._env is None:
            kit = SimpleNamespace(facade=facade, actor=actor, domain=domain_id)
            self._env = L1Env(kit)
            route_id, route_revision = self._env.seed_route()
            self._env.grant_egress(route_id, route_revision)
            self._facade = facade
            self._actor = actor
            self._domain = domain_id
        return self._env

    def prepare_enrichment(self, *, facade: Any, actor: str, domain_id: str,
                           source_id: str, source_revision: int,
                           scenario_id: str) -> dict:
        if scenario_id != SCENARIO_ID:
            raise ValueError("unsupported synthetic scenario")
        env = self._ensure_env(facade, actor, domain_id)

        def fixture(delivery: dict) -> bytes:
            ctx = delivery["context"]
            text = ctx["source"]["text"]
            specimen = next(c for c in ctx["candidates"] if c["type"] == "specimen")
            start = text.index("noisy")
            unresolved = [{
                "mention": "noisy",
                "anchor": {"start": start, "end": start + len("noisy"), "quote": "noisy"},
                "reason": "Synthetic unresolved mention for workspace review.",
                "candidate_ids": [specimen["object_id"]],
            }]
            return proposal(
                ctx,
                [measure_group(ctx, "g1"), blocked_group("g2"), measure_group(ctx, "g3")],
                unresolved=unresolved,
            )

        env.register_fixture(fixture)
        return env.enrichment(source_id, source_revision)

    def take_response(self, *, facade: Any, actor: str, domain_id: str,
                      attempt_id: str) -> bytes | None:
        if self._env is None:
            raise RuntimeError("synthetic fixture route was not prepared")
        return request_service.take_dev_fixture_response(self._env.store, attempt_id)
