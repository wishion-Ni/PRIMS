"""Deterministic, inert structured-proposal fixture. NOT an AI model or provider.

Pure function of the bounded context produced by `service.build_context`; no
store handle, network, file or clock access. It exists only to exercise the
deterministic validate/review/admit pipeline. Fixture output is not RV-04 or
actual-AI evidence.
"""

from __future__ import annotations

import json
import re

TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}|昨天|今天|前天|yesterday|today", re.IGNORECASE)
COUNT_RE = re.compile(r"(\d+)\s*(?:次|times)")
EVENT_RE = re.compile(r"测量|测试|measured|measurement", re.IGNORECASE)


def _anchor(text: str, start: int, end: int) -> dict:
    return {"start": start, "end": end, "quote": text[start:end]}


def propose(context: dict) -> str | None:
    text = context["source"]["text"]
    m_event = EVENT_RE.search(text)
    if m_event is None:
        return None  # fixture declines; capture stays raw-only

    # Find candidate mentions by exact surface string (label or alias).
    surfaces: dict[str, list[str]] = {}
    for oid, cand in sorted(context["candidates"].items()):
        for surface in {cand["label"], *cand.get("aliases", [])}:
            if surface and surface in text:
                surfaces.setdefault(surface, []).append(oid)

    attrs: dict = {}
    m_time = TIME_RE.search(text)
    attrs["occurred_literal"] = m_time.group(0) if m_time else {"unknown": True}
    m_count = COUNT_RE.search(text)
    attrs["attempt_count"] = int(m_count.group(1)) if m_count else {"unknown": True}

    ops = [{
        "op": "create_object", "temp_id": "t_event", "type": "measurement_event",
        "label": "measurement (fixture proposal)", "attributes": attrs,
        "anchor": _anchor(text, m_event.start(), m_event.end()),
    }]
    unresolved = []
    for surface in sorted(surfaces):
        ids = sorted(set(surfaces[surface]))
        pos = text.index(surface)
        anchor = _anchor(text, pos, pos + len(surface))
        if len(ids) != 1:
            unresolved.append({"mention": surface, "anchor": anchor,
                               "reason": "ambiguous: several records share this name",
                               "candidate_ids": ids})
            continue
        cand = context["candidates"][ids[0]]
        rel = {"specimen": "measured_specimen", "instrument": "used_instrument"}.get(cand["type"])
        if rel is None:
            continue
        ops.append({"op": "add_relation", "rel_type": rel, "subject": {"temp_id": "t_event"},
                    "object": {"existing_id": ids[0], "expected_revision": cand["revision"]},
                    "anchor": anchor})

    payload = {
        "schema": context["schema"],
        "request_id": context["request_id"],
        "source": {k: context["source"][k] for k in ("source_id", "revision", "text_sha256")},
        "catalog_version": context["catalog_version"],
        "domain_id": context["domain_id"],
        "groups": [{"group_key": "g1", "summary": "reported measurement and resolved links",
                    "operations": ops}],
        "unresolved": unresolved,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)
