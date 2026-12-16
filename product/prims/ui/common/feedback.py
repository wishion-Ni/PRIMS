"""Session-only, clearly simulated human--AI collaborative review interaction.

This module performs no service calls and writes no scientific state.  The
responses are deterministic templates labelled as simulated; they must not be
presented as AI understanding or as an authoritative review record.
"""

from __future__ import annotations

from typing import Any

TARGET_KINDS = (
    "proposal",
    "group",
    "entity_or_operation",
    "attribute_or_field",
    "relation",
    "source_evidence",
)

_TARGET_LABELS = {
    "proposal": "entire proposal",
    "group": "proposal group",
    "entity_or_operation": "entity or operation",
    "attribute_or_field": "attribute or field",
    "relation": "relation",
    "source_evidence": "source evidence",
}

_DISCLOSURE = (
    "SIMULATED DEMO — deterministic template, not an AI model. "
    "Session-only; no authoritative feedback store; no scientific writes."
)


class FeedbackSession:
    """In-memory comments and synthetic batch responses for one workspace session."""

    def __init__(self) -> None:
        self._comments: list[dict] = []
        self._responses: list[dict] = []
        self._seq = 0

    def add_comment(self, target_kind: str, target_reference: str, text: str) -> dict:
        if target_kind not in TARGET_KINDS:
            raise ValueError("unknown feedback target kind")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("feedback comment must not be empty")
        if not isinstance(target_reference, str):
            target_reference = ""
        self._seq += 1
        comment = {
            "comment_id": f"comment-{self._seq}",
            "seq": self._seq,
            "target_kind": target_kind,
            "target_label": _TARGET_LABELS[target_kind],
            "target_reference": target_reference.strip(),
            "text": text,
        }
        self._comments.append(comment)
        return dict(comment)

    def snapshot(self) -> dict:
        return {"comments": [dict(c) for c in self._comments],
                "responses": [dict(r) for r in self._responses],
                "disclosure": _DISCLOSURE,
                "target_kinds": list(TARGET_KINDS)}

    def clear_comments(self) -> None:
        self._comments.clear()

    def simulate_batch(self) -> list[dict]:
        target = (self._comments[-1] if self._comments
                  else {"target_kind": "proposal", "target_label": _TARGET_LABELS["proposal"],
                        "target_reference": "", "text": ""})
        ref = target.get("target_reference") or "(not specified)"
        kind = target.get("target_label") or "proposal"
        target_kind = target.get("target_kind") or "proposal"
        count = len(self._comments)
        responses = [
            {
                "kind": "explanation",
                "title": "Simulated explanation",
                "title_key": "feedback.title.explanation",
                "text_key": "feedback.text.explanation",
                "context": {"target_kind": target_kind, "ref": ref, "count": count},
                "text": (f"Simulated explanation for the {kind} target ({ref}) with "
                         f"{count} session comment(s): this template would summarise the "
                         "selected structure and the owner's concern. It is not an AI interpretation."),
            },
            {
                "kind": "clarifying_question",
                "title": "Simulated clarifying question",
                "title_key": "feedback.title.clarifying_question",
                "text_key": "feedback.text.clarifying_question",
                "context": {"target_kind": target_kind, "ref": ref, "count": count},
                "text": ("Which exact operation, field path, relation or source anchor should "
                         "any correction be limited to, and should the rest of the group remain unchanged?"),
            },
            {
                "kind": "alternative_representations",
                "title": "Simulated alternative representations",
                "title_key": "feedback.title.alternative_representations",
                "text_key": "feedback.text.alternative_representations",
                "context": {"target_kind": target_kind, "ref": ref, "count": count},
                "text": ("Alternative A: keep the current structure and edit one field. "
                         "Alternative B: reject/reopen for a later revision. "
                         "Alternative C: request a new synthetic fixture proposal — no option is applied here."),
            },
            {
                "kind": "candidate_correction",
                "title": "Simulated candidate diff (illustrative only)",
                "title_key": "feedback.title.candidate_correction",
                "text_key": "feedback.text.candidate_correction",
                "context": {"target_kind": target_kind, "ref": ref, "count": count},
                "text": ("Illustrative candidate diff, NOT APPLIED: change only the discussed field "
                         "after inspecting its source anchor and evidence. The owner must perform any "
                         "actual edit explicitly through the Review edit action."),
            },
            {
                "kind": "continued_discussion",
                "title": "Simulated continued discussion",
                "title_key": "feedback.title.continued_discussion",
                "text_key": "feedback.text.continued_discussion",
                "context": {"target_kind": target_kind, "ref": ref, "count": count},
                "text": ("This session can add more free-form comments before any explicit review action. "
                         "Comments and these templates are not facts, approvals or persisted feedback."),
            },
        ]
        for response in responses:
            response.update({"simulated": True, "applied": False,
                             "disclosure": _DISCLOSURE})
            self._responses.append(dict(response))
        return [dict(r) for r in self._responses]
