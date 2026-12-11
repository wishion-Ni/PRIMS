"""Mock service interface and synthetic data (no Qt, no SQLite, no real records)."""

from __future__ import annotations

import hashlib
import random
import threading
import time
from dataclasses import dataclass
from typing import Protocol

COLUMNS = ("ID", "Title", "Kind", "Status", "Score", "Date", "Source")
KINDS = ("Note", "Measurement", "File", "Review")
STATUSES = ("pending", "held", "approved", "rejected", "unknown")
SOURCES = ("synthetic-a.dat", "synthetic-b.csv", "合成数据-C.txt", "synthetic-d.h5", "合成_E.log")

_SAMPLES = (
    "样品A", "Sample-B", "试样 C3", "NaCl 单晶", "Fe₃O₄ 纳米颗粒",
    "石墨烯/Graphene", "TiO₂ 薄膜", "蛋白 β-lactamase", "合金 Al–Cu–Mg",
)
_MEASUREMENTS = (
    lambda r: f"XRD 衍射峰 2θ={r.uniform(10, 80):.2f}°",
    lambda r: f"拉曼位移 {r.uniform(100, 3000):.0f} cm⁻¹",
    lambda r: f"UV-Vis λmax={r.uniform(200, 900):.1f} nm",
    lambda r: f"厚度 {r.uniform(0.1, 50):.2f} µm ± {r.uniform(0.01, 0.5):.2f}",
    lambda r: f"磁化率 χ={r.uniform(1e-6, 1e-3):.3e} emu",
    lambda r: f"能隙 Eg={r.uniform(0.5, 5):.2f} eV",
    lambda r: f"温度 T={r.uniform(4, 400):.1f} K, ΔT={r.uniform(0.01, 2):.2f} K",
)


@dataclass(frozen=True)
class Query:
    text: str = ""
    sort_col: int = 0
    descending: bool = False


@dataclass(frozen=True)
class Row:
    id: str
    title: str
    kind: str
    status: str
    score: float
    date: str
    source: str

    def cell(self, col: int) -> str:
        return (self.id, self.title, self.kind, self.status, f"{self.score:.3f}", self.date, self.source)[col]


@dataclass(frozen=True)
class Page:
    query: Query
    offset: int
    rows: tuple[Row, ...]
    total: int
    service_ms: float


@dataclass(frozen=True)
class Detail:
    id: str
    title: str
    body: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class EvidenceItem:
    ref: str
    source: str
    locator: str
    quote: str
    sha256: str


@dataclass(frozen=True)
class StoredNote:
    text: str
    sha256: str
    utf8_len: int
    code_points: int


class ReviewService(Protocol):
    """The only thing the widget layer may call."""

    def page(self, query: Query, offset: int, limit: int) -> Page: ...
    def detail(self, row_id: str) -> Detail: ...
    def evidence(self, row_id: str) -> tuple[EvidenceItem, ...]: ...
    def save_note(self, text: str) -> StoredNote: ...


def _sort_key(col: int):
    return (
        lambda r: r.id,
        lambda r: (r.title.casefold(), r.id),
        lambda r: (r.kind, r.id),
        lambda r: (r.status, r.id),
        lambda r: (r.score, r.id),
        lambda r: (r.date, r.id),
        lambda r: (r.source, r.id),
    )[col]


class MockReviewService:
    """In-memory deterministic synthetic service. ``latency_ms`` simulates a slow store."""

    def __init__(self, n_rows: int = 10_000, seed: int = 12, latency_ms: float = 0.0) -> None:
        rng = random.Random(seed)
        rows = []
        for i in range(n_rows):
            sample = rng.choice(_SAMPLES)
            meas = rng.choice(_MEASUREMENTS)(rng)
            rows.append(Row(
                id=f"SYN-{i:06d}",
                title=f"{sample} · {meas}",
                kind=rng.choice(KINDS),
                status=rng.choice(STATUSES),
                score=round(rng.random() * 100, 3),
                date=f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                source=rng.choice(SOURCES),
            ))
        self._rows = rows
        self._by_id = {r.id: r for r in rows}
        self._hay = [f"{r.id} {r.title} {r.kind} {r.status} {r.source}".casefold() for r in rows]
        self._orders: dict[tuple[int, bool], list[int]] = {}
        self._filtered: dict[Query, list[int]] = {}
        self._lock = threading.Lock()
        self._notes: list[StoredNote] = []
        self.latency_ms = latency_ms

    def _ordered(self, col: int, desc: bool) -> list[int]:
        key = (col, desc)
        order = self._orders.get(key)
        if order is None:
            k = _sort_key(col)
            order = sorted(range(len(self._rows)), key=lambda i: k(self._rows[i]), reverse=desc)
            self._orders[key] = order
        return order

    def _selection(self, q: Query) -> list[int]:
        sel = self._filtered.get(q)
        if sel is None:
            base = self._ordered(q.sort_col, q.descending)
            needle = q.text.casefold().strip()
            sel = base if not needle else [i for i in base if needle in self._hay[i]]
            if len(self._filtered) > 16:
                self._filtered.pop(next(iter(self._filtered)))
            self._filtered[q] = sel
        return sel

    def page(self, query: Query, offset: int, limit: int) -> Page:
        if limit <= 0 or limit > 1000 or offset < 0:
            raise ValueError("bounded page: 0 < limit <= 1000, offset >= 0")
        t0 = time.perf_counter()
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000.0)
        with self._lock:
            sel = self._selection(query)
            rows = tuple(self._rows[i] for i in sel[offset:offset + limit])
            total = len(sel)
        return Page(query, offset, rows, total, (time.perf_counter() - t0) * 1000.0)

    def detail(self, row_id: str) -> Detail:
        r = self._by_id[row_id]
        body = (
            f"{r.title}\n\n"
            f"合成记录 / synthetic record {r.id}. 状态 {r.status}；来源 {r.source}.\n"
            "Symbols: µ λ Å Δ ± × ≈ → ⁻¹ ₂ ³ θ χ"
        )
        fields = (("ID", r.id), ("Kind", r.kind), ("Status", r.status),
                  ("Score", f"{r.score:.3f}"), ("Date", r.date), ("Source", r.source))
        return Detail(r.id, r.title, body, fields)

    def evidence(self, row_id: str) -> tuple[EvidenceItem, ...]:
        r = self._by_id[row_id]
        rng = random.Random(r.id)
        items = []
        for n in range(1, rng.randint(1, 4) + 1):
            src = rng.choice(SOURCES)
            digest = hashlib.sha256(f"{r.id}:{n}:{src}".encode()).hexdigest()
            items.append(EvidenceItem(f"E{n}", src, f"line {rng.randint(1, 900)}",
                                      f"合成片段 {n}: λ={rng.uniform(300, 800):.1f} nm, 误差 ±{rng.uniform(0.1, 2):.2f}%",
                                      digest))
        return tuple(items)

    def save_note(self, text: str) -> StoredNote:
        data = text.encode("utf-8")  # raises on lone surrogates: surfaced, never silently replaced
        note = StoredNote(text, hashlib.sha256(data).hexdigest(), len(data), len(text))
        with self._lock:
            self._notes.append(note)
        return note

    @property
    def notes(self) -> list[StoredNote]:
        with self._lock:
            return list(self._notes)
