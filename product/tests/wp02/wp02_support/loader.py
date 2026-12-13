"""Fixture loading and small builders shared by the WP02 tests (test-support only)."""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "ai"


@lru_cache(maxsize=None)
def _load(rel: str):
    return json.loads((FIXTURES / rel).read_text(encoding="utf-8"))


def ds10(name: str):
    """A deep copy of an extracted DS-10 fixture (callers may mutate it freely)."""
    return copy.deepcopy(_load(f"ds10/{name}.json"))


def profile(name: str):
    return copy.deepcopy(_load(f"test_profiles/{name}.json"))


def raw(obj) -> bytes:
    """Serialize a test payload to response bytes (test-side only; not a canonical form)."""
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


# Source text of the DS-10 section 2.8 fixture (digest-checked in test_spec_fixtures).
CF01_SOURCE_TEXT = "2026-01-05 11:00-12:00 用光谱仪A测量氧化镓薄膜，11:20 计数 1240 ± 60。泵浦路径 11:00-11:30 使用配置 C2，11:30-12:00 使用配置 C3。"
CF01_SOURCE_SHA256 = "sha256:b6bf895a70f636ca71be80ccce3e8ef97f0dfd3ce67e0c5258425976853bc1e5"
