"""Synchronous, toolkit-neutral workspace service over the public PrimsFacade.

This module owns no database connection of its own and executes no SQL.  It
uses the public facade for capture, review, admission, candidate/record/source
reads and owner-only projection refresh.  Synthetic fixture route/grant/fixture
mechanics are delegated to an injected test-only scenario driver.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Sequence

from prims.core.errors import PrimsError

from .errors import WorkspaceError
from .feedback import TARGET_KINDS, FeedbackSession
from .scenarios import ScenarioDescriptor

_APPROVAL_RELOAD_CODES = {"REV_STALE_GROUP", "GROUP_IDENTITY_MISMATCH"}

_LIMITATIONS = (
    "Synthetic DEV workspace only: no real research data, provider, network or AI model.",
    "Only explicitly supported synthetic fixture scenarios can create proposals; "
    "arbitrary natural-language interpretation is not available.",
    "ReviewBatch does not expose every persisted blocking diagnostic or approval ID; "
    "blocked states are shown honestly and admission needs an in-session approval ID.",
    "No durable pending-review discovery queue or historical proposal revision browser "
    "is exposed by the public facade.",
    "Feedback comments and simulated responses are session-only; no authoritative "
    "feedback persistence or real AI disclosure is implemented.",
    "Unsaved editor text is session-only; capture retries use a stable operation "
    "identity and authorized operation lookup, but no durable editor-draft journal is "
    "exposed through the public facade.",
    "A new proposal revision invalidates every unconsumed approval for the proposal, "
    "including unchanged sibling groups.",
)


class WorkspaceService:
    def __init__(self, facade: Any, owner: str, domain: str, *,
                 scenario_driver: Any = None,
                 workspace_label: str = "PRIMS Synthetic Workspace") -> None:
        self._facade = facade
        self._owner = owner
        self._domain = domain
        self._driver = scenario_driver
        self._workspace_label = workspace_label
        self._feedback = FeedbackSession()
        self._approvals: dict[str, dict] = {}
        self._scenarios: tuple[ScenarioDescriptor, ...] = ()
        if scenario_driver is not None:
            raw_scenarios = scenario_driver.scenarios()
            self._scenarios = tuple(raw_scenarios)
        status = facade.status(actor=owner)
        self._identity = {
            "store_id": status.get("store_id"),
            "store_instance_id": status.get("store_instance_id"),
            "lineage_id": status.get("lineage_id"),
            "schema_digest": status.get("schema_digest"),
            "interface_revision": status.get("interface_revision"),
        }
        self._state: dict[str, Any] = {
            "workspace_label": workspace_label,
            "owner": owner,
            "domain": domain,
            "store": dict(self._identity),
            "scenarios": [s.as_dict() for s in self._scenarios],
            "limitations": list(_LIMITATIONS),
            "sources": [],
            "source_next_after_seq": None,
            "source_search": None,
            "current_source": None,
            "last_capture": None,
            "last_operation_view": None,
            "fixture": None,
            "review": None,
            "selected_group_id": None,
            "approval_ids": {},
            "last_action": None,
            "last_admission": None,
            "known_records": [],
            "known_relations": [],
            "resolved_objects": {},
            "candidate_search": None,
            "selected_record": None,
            "record_revisions": [],
            "selected_relation": None,
            "feedback": self._feedback.snapshot(),
        }
        self.refresh_sources()

    # -- snapshot -----------------------------------------------------------------
    def snapshot(self) -> dict:
        self._state["approval_ids"] = {
            gid: rec["approval_id"] for gid, rec in self._approvals.items()}
        self._state["feedback"] = self._feedback.snapshot()
        return copy.deepcopy(self._state)

    def close(self) -> None:
        facade = self._facade
        if facade is not None:
            self._facade = None
            close = getattr(facade, "close", None)
            if callable(close):
                close()

    # -- helpers ------------------------------------------------------------------
    def _scenario(self, scenario_id: str) -> ScenarioDescriptor:
        for scenario in self._scenarios:
            if scenario.scenario_id == scenario_id:
                return scenario
        raise WorkspaceError("Choose a supported synthetic scenario.", code="UI_INPUT")

    def _refresh_stream(self, after_seq: int = 0, *, append: bool = False) -> None:
        result = self._facade.list_stream(actor=self._owner, domain_id=self._domain,
                                          after_seq=after_seq, limit=50)
        items = list(result.get("items", []))
        if append:
            self._state["sources"].extend(items)
        else:
            self._state["sources"] = items
        self._state["source_next_after_seq"] = result.get("next_after_seq")
        self._state["source_search"] = None

    def _try_refresh_projection(self) -> None:
        try:
            self._facade.refresh_projection(actor=self._owner)
        except PrimsError:
            pass

    def _approval_map_for_current(self) -> dict:
        review = self._state.get("review")
        if not isinstance(review, dict):
            return {}
        batch = review.get("batch") or {}
        gids = {g.get("group_id") for g in batch.get("groups", []) if isinstance(g, dict)}
        return {gid: rec for gid, rec in self._approvals.items()
                if rec.get("proposal_id") == batch.get("proposal_id") and gid in gids}

    def _selected_group_id(self) -> str:
        return self._state.get("selected_group_id") or ""

    def _batch_and_group(self, group_id: str | None) -> tuple[dict, dict]:
        review = self._state.get("review")
        if not isinstance(review, dict) or not isinstance(review.get("batch"), dict):
            raise WorkspaceError("Open a review batch first.", code="UI_INPUT")
        batch = review["batch"]
        gid = group_id or self._selected_group_id()
        group = next((g for g in batch.get("groups", [])
                      if isinstance(g, dict) and g.get("group_id") == gid), None)
        if group is None:
            raise WorkspaceError("Select a group in the current review batch.", code="UI_INPUT")
        return batch, group

    def _maybe_reload_after_review_error(self, exc: PrimsError) -> None:
        stale = exc.code in _APPROVAL_RELOAD_CODES
        if exc.code == "APPR_DIGEST_MISMATCH":
            stale = exc.detail.get("field") in {"group_digest", "proposal_revision",
                                                "review_generation", "context_digest"}
        if stale:
            request_id = self._state.get("current_request_id")
            if isinstance(request_id, str) and request_id:
                try:
                    self.open_review(request_id)
                    review = self._state.get("review") or {}
                    batch = review.get("batch") or {}
                    proposal_id = batch.get("proposal_id")
                    self._approvals = {gid: rec for gid, rec in self._approvals.items()
                                       if rec.get("proposal_id") != proposal_id}
                except PrimsError:
                    pass

    # -- Stream -------------------------------------------------------------------
    def refresh_sources(self) -> dict:
        self._refresh_stream()
        return self.snapshot()

    def load_more_sources(self) -> dict:
        after = self._state.get("source_next_after_seq")
        if after is not None:
            self._refresh_stream(after_seq=after, append=True)
        return self.snapshot()

    def search_sources(self, query: str, *, limit: int = 20) -> dict:
        self._try_refresh_projection()
        result = self._facade.search_sources(actor=self._owner, domain_id=self._domain,
                                             query=query, limit=limit)
        self._state["source_search"] = result
        return self.snapshot()

    def open_source(self, source_id: str, revision: int | None = None) -> dict:
        view = self._facade.get_source(actor=self._owner, domain_id=self._domain,
                                      source_id=source_id, revision=revision)
        self._state["current_source"] = view
        return self.snapshot()

    def capture_note(self, text: str, *, operation_id: str,
                     language: str = "zh-Hans+en", captured_at: str | None = None,
                     retry_existing: bool = False) -> dict:
        if not isinstance(operation_id, str) or not operation_id:
            raise WorkspaceError("A capture operation identity is required.", code="UI_INPUT")
        if retry_existing:
            view = self._facade.get_operation(
                actor=self._owner, domain_id=self._domain, kind="capture",
                operation_id=operation_id)
            self._state["last_operation_view"] = view
            if view.get("state") == "completed":
                receipt = view.get("receipt")
                if not isinstance(receipt, dict):
                    raise WorkspaceError("The completed capture receipt is unavailable.",
                                         code="UI_OPERATION_UNSETTLED")
                source_view = self._facade.get_source(
                    actor=self._owner, domain_id=self._domain,
                    source_id=receipt.get("source_id"), revision=receipt.get("revision"))
                if source_view.get("text") != text:
                    raise WorkspaceError(
                        "This capture operation identity is already bound to different text.",
                        code="UI_OPERATION_CONFLICT")
                self._state["last_capture"] = {
                    "receipt": receipt, "replayed": True, "recovered": True}
                self._state["current_source"] = source_view
                try:
                    self._refresh_stream()
                except PrimsError:
                    pass
                return self.snapshot()
            if view.get("state") != "not_found":
                raise WorkspaceError(
                    "The capture outcome is not settled; check the operation again. "
                    "No new capture was submitted.",
                    code="UI_OPERATION_UNSETTLED", user_action="reconcile")
        timestamp = captured_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        request = {
            "capture_operation_id": operation_id,
            "actor": self._owner,
            "domain_id": self._domain,
            "channel": "quick_note",
            "captured_at": timestamp,
            "original": {"encoding": "UTF-8", "language": language,
                         "normalization": "none", "text": text},
        }
        result = self._facade.capture_source(request)
        receipt = result["receipt"]
        self._state["last_capture"] = result
        self._try_refresh_projection()
        try:
            self._refresh_stream()
        except PrimsError:
            pass
        try:
            source_view = self._facade.get_source(
                actor=self._owner, domain_id=self._domain,
                source_id=receipt["source_id"], revision=receipt["revision"])
            self._state["current_source"] = source_view
        except PrimsError:
            pass
        return self.snapshot()

    # -- synthetic proposal -------------------------------------------------------
    def request_fixture_proposal(self, scenario_id: str, *,
                                 source_id: str | None = None,
                                 source_revision: int | None = None) -> dict:
        if self._driver is None:
            raise WorkspaceError("No synthetic scenario driver is available in this workspace.",
                                 code="UI_UNAVAILABLE")
        scenario = self._scenario(scenario_id)
        source = self._state.get("current_source")
        if source_id is None:
            if not isinstance(source, dict) or not source.get("source_id"):
                raise WorkspaceError(
                    "Capture or open the supported synthetic scenario note before requesting "
                    "its fixture proposal.", code="UI_UNSUPPORTED_SCENARIO")
            source_id = source["source_id"]
            if source_revision is None:
                source_revision = source.get("revision")
        if source_revision is None:
            raise WorkspaceError("A source revision is required for the fixture proposal.",
                                 code="UI_INPUT")
        source_view = self._facade.get_source(
            actor=self._owner, domain_id=self._domain,
            source_id=source_id, revision=source_revision)
        if source_view.get("text") != scenario.note_text:
            raise WorkspaceError(
                "The fixture proposal requires the exact supported synthetic scenario note. "
                "Arbitrary natural-language interpretation is not available; save your note "
                "normally or capture the supported scenario note first.",
                code="UI_UNSUPPORTED_SCENARIO")
        enrichment = self._driver.prepare_enrichment(
            facade=self._facade, actor=self._owner, domain_id=self._domain,
            source_id=source_id, source_revision=source_revision,
            scenario_id=scenario_id)
        prepared = self._facade.request_enrichment(dict(enrichment))
        self._facade.request_proposal({
            "actor": self._owner, "domain_id": self._domain,
            "request_id": prepared["request_id"], "attempt_id": prepared["attempt_id"]})
        raw = self._driver.take_response(
            facade=self._facade, actor=self._owner, domain_id=self._domain,
            attempt_id=prepared["attempt_id"])
        if raw is None:
            raise WorkspaceError("The synthetic fixture produced no response.", code="UI_FIXTURE")
        if not isinstance(raw, (bytes, bytearray)):
            raise WorkspaceError("The synthetic fixture response is not bytes.", code="UI_FIXTURE")
        self._facade.store_raw_response({
            "actor": self._owner, "domain_id": self._domain,
            "request_id": prepared["request_id"], "attempt_id": prepared["attempt_id"],
            "raw": bytes(raw)})
        result = self._facade.validate_proposal({
            "actor": self._owner, "domain_id": self._domain,
            "request_id": prepared["request_id"], "attempt_id": prepared["attempt_id"]})
        self._state["fixture"] = {
            "scenario_id": scenario_id, "synthetic_fixture": True,
            "request_id": prepared["request_id"], "attempt_id": prepared["attempt_id"],
            "validation": result,
        }
        self._state["current_source"] = source_view
        if result.get("proposal_id"):
            try:
                self.open_review(prepared["request_id"])
            except PrimsError as exc:
                self._state["fixture"]["review_error"] = exc.code
        return self.snapshot()

    # -- Review -------------------------------------------------------------------
    def open_review(self, request_id: str) -> dict:
        batch = self._facade.open_review(actor=self._owner, domain_id=self._domain,
                                        request_id=request_id)
        source_ref = batch.get("source") or {}
        source_view = self._facade.get_source(
            actor=self._owner, domain_id=self._domain,
            source_id=source_ref.get("source_id"), revision=source_ref.get("revision"))
        self._state["review"] = {
            "batch": batch,
            "source": source_view,
            "synthetic_fixture": True,
            "label": "SYNTHETIC FIXTURE PROPOSAL — DEV ONLY",
            "blocking_diagnostics_exposed": False,
        }
        try:
            context = self._facade.build_context({
                "actor": self._owner, "domain_id": self._domain, "request_id": request_id})
            self._state["review"]["catalog"] = context.get("catalog")
            self._state["review"]["catalog_version"] = context.get("catalog_version")
            self._state["review"]["candidates"] = list(context.get("candidates", []))
            for candidate in context.get("candidates", []):
                if isinstance(candidate, dict):
                    self._remember_object(
                        candidate.get("object_id"), candidate.get("label"),
                        candidate.get("type"), candidate.get("revision"))
        except PrimsError:
            self._state["review"]["catalog"] = None
            self._state["review"]["catalog_version"] = None
            self._state["review"]["candidates"] = []
        self._state["current_request_id"] = request_id
        self._state["current_proposal_id"] = batch.get("proposal_id")
        self._state["current_source"] = source_view
        groups = batch.get("groups", [])
        gids = [g.get("group_id") for g in groups if isinstance(g, dict)]
        if self._state.get("selected_group_id") not in gids:
            self._state["selected_group_id"] = gids[0] if gids else None
        self._approvals = self._approval_map_for_current()
        return self.snapshot()

    def refresh_review(self) -> dict:
        request_id = self._state.get("current_request_id")
        if not isinstance(request_id, str) or not request_id:
            raise WorkspaceError("Open a review request first.", code="UI_INPUT")
        return self.open_review(request_id)

    def select_group(self, group_id: str) -> dict:
        review = self._state.get("review") or {}
        batch = review.get("batch") or {}
        if not any(g.get("group_id") == group_id for g in batch.get("groups", [])):
            raise WorkspaceError("The selected group is not in the current batch.", code="UI_INPUT")
        self._state["selected_group_id"] = group_id
        return self.snapshot()

    def approve_group(self, group_id: str | None = None, acknowledged: Sequence | None = None,
                      *, operation_id: str | None = None) -> dict:
        if not operation_id:
            raise WorkspaceError("A review operation identity is required.", code="UI_INPUT")
        batch, group = self._batch_and_group(group_id)
        decision = {
            "operation_id": operation_id, "actor": self._owner, "domain_id": self._domain,
            "proposal_id": batch["proposal_id"], "proposal_revision": batch["proposal_revision"],
            "review_generation": group["review_generation"], "group_id": group["group_id"],
            "group_digest": group["group_digest"], "decision": "approve",
            "acknowledged": list(acknowledged or []),
        }
        try:
            result = self._facade.decide_group(decision)
        except PrimsError as exc:
            self._maybe_reload_after_review_error(exc)
            raise
        self._state["last_action"] = {"kind": "approve", "group_id": group["group_id"],
                                      "result": result}
        approval = result.get("approval")
        if isinstance(approval, dict) and approval.get("approval_id"):
            self._approvals[group["group_id"]] = {
                "approval_id": approval["approval_id"],
                "proposal_id": batch["proposal_id"],
                "proposal_revision": batch["proposal_revision"],
            }
        self.open_review(self._state.get("current_request_id"))
        return self.snapshot()

    def defer_group(self, group_id: str | None = None, acknowledged: Sequence | None = None,
                    *, operation_id: str | None = None) -> dict:
        if not operation_id:
            raise WorkspaceError("A review operation identity is required.", code="UI_INPUT")
        batch, group = self._batch_and_group(group_id)
        decision = {
            "operation_id": operation_id, "actor": self._owner, "domain_id": self._domain,
            "proposal_id": batch["proposal_id"], "proposal_revision": batch["proposal_revision"],
            "review_generation": group["review_generation"], "group_id": group["group_id"],
            "group_digest": group["group_digest"], "decision": "defer",
            "acknowledged": list(acknowledged or []),
        }
        try:
            result = self._facade.decide_group(decision)
        except PrimsError as exc:
            self._maybe_reload_after_review_error(exc)
            raise
        self._state["last_action"] = {"kind": "defer", "group_id": group["group_id"],
                                      "result": result}
        self.open_review(self._state.get("current_request_id"))
        return self.snapshot()

    def reject_group(self, group_id: str | None = None, reason: str = "",
                     *, operation_id: str | None = None) -> dict:
        if not operation_id:
            raise WorkspaceError("A review operation identity is required.", code="UI_INPUT")
        if not isinstance(reason, str) or not reason.strip():
            raise WorkspaceError("A rejection reason is required.", code="UI_INPUT")
        batch, group = self._batch_and_group(group_id)
        try:
            result = self._facade.reject_group({
                "operation_id": operation_id, "actor": self._owner, "domain_id": self._domain,
                "group_id": group["group_id"], "proposal_revision": batch["proposal_revision"],
                "reason": reason})
        except PrimsError as exc:
            self._maybe_reload_after_review_error(exc)
            raise
        self._state["last_action"] = {"kind": "reject", "group_id": group["group_id"],
                                      "result": result}
        self._approvals.pop(group["group_id"], None)
        self.open_review(self._state.get("current_request_id"))
        return self.snapshot()

    def reopen_group(self, group_id: str | None = None, reason: str = "",
                     *, operation_id: str | None = None) -> dict:
        if not operation_id:
            raise WorkspaceError("A review operation identity is required.", code="UI_INPUT")
        if not isinstance(reason, str) or not reason.strip():
            raise WorkspaceError("A reopen reason is required.", code="UI_INPUT")
        batch, group = self._batch_and_group(group_id)
        try:
            result = self._facade.reopen_group({
                "operation_id": operation_id, "actor": self._owner, "domain_id": self._domain,
                "group_id": group["group_id"], "reason": reason})
        except PrimsError as exc:
            self._maybe_reload_after_review_error(exc)
            raise
        self._state["last_action"] = {"kind": "reopen", "group_id": group["group_id"],
                                      "result": result}
        self.open_review(self._state.get("current_request_id"))
        return self.snapshot()

    def edit_group(self, group_id: str | None = None, new_group: dict | None = None,
                   *, operation_id: str | None = None) -> dict:
        if not operation_id:
            raise WorkspaceError("A review operation identity is required.", code="UI_INPUT")
        if not isinstance(new_group, dict):
            raise WorkspaceError("The edited group must be a JSON object.", code="UI_INPUT")
        batch, group = self._batch_and_group(group_id)
        try:
            result = self._facade.edit_group({
                "operation_id": operation_id, "actor": self._owner, "domain_id": self._domain,
                "proposal_id": batch["proposal_id"],
                "proposal_revision": batch["proposal_revision"],
                "group_id": group["group_id"], "new_group": new_group})
        except PrimsError as exc:
            self._maybe_reload_after_review_error(exc)
            raise
        self._state["last_action"] = {"kind": "edit", "group_id": group["group_id"],
                                      "result": result}
        proposal_id = batch["proposal_id"]
        self._approvals = {gid: rec for gid, rec in self._approvals.items()
                           if rec.get("proposal_id") != proposal_id}
        self.open_review(self._state.get("current_request_id"))
        return self.snapshot()

    def admit_group(self, group_id: str | None = None, *,
                    operation_id: str | None = None) -> dict:
        if not operation_id:
            raise WorkspaceError("An admission operation identity is required.", code="UI_INPUT")
        batch, group = self._batch_and_group(group_id)
        approval = self._approvals.get(group["group_id"])
        if not approval or approval.get("proposal_id") != batch["proposal_id"]:
            raise WorkspaceError(
                "No in-session approval ID is available for this group. Approve it in this "
                "session first; open_review does not expose durable approval ID rediscovery.",
                code="UI_INPUT")
        identity = self._identity
        request = {
            "operation": {
                "operation_id": operation_id,
                "scope": {
                    "issuer": "cli", "actor": self._owner, "domain_id": self._domain,
                    "store_instance_id": identity.get("store_instance_id"),
                    "lineage_id": identity.get("lineage_id"),
                    "operation_kind": "admission",
                },
                "proposal_id": batch["proposal_id"],
                "proposal_revision": batch["proposal_revision"],
                "group_id": group["group_id"], "group_digest": group["group_digest"],
            },
            "approval_id": approval["approval_id"],
        }
        try:
            result = self._facade.admit_group(request)
        except PrimsError as exc:
            self._maybe_reload_after_review_error(exc)
            raise
        self._state["last_admission"] = result
        self._state["last_action"] = {"kind": "admit", "group_id": group["group_id"],
                                      "result": result}
        receipt = result.get("receipt") if isinstance(result, dict) else None
        if isinstance(receipt, dict):
            self._record_receipt_identities(receipt)
        self.open_review(self._state.get("current_request_id"))
        return self.snapshot()

    def _record_receipt_identities(self, receipt: dict) -> None:
        for item in receipt.get("records", []):
            if not isinstance(item, dict):
                continue
            rid = item.get("record_id")
            if isinstance(rid, str) and not any(
                    r.get("record_id") == rid for r in self._state["known_records"]):
                record_view = self._try_get_record(rid)
                self._state["known_records"].append(
                    {"record_id": rid, "temp_id": item.get("temp_id"),
                     "revision": item.get("revision"),
                     "label": record_view.get("label") if record_view else None,
                     "type": record_view.get("type") if record_view else None})
        for item in receipt.get("relations", []):
            if not isinstance(item, dict):
                continue
            rel_id = item.get("relation_id")
            if isinstance(rel_id, str) and not any(
                    r.get("relation_id") == rel_id for r in self._state["known_relations"]):
                relation_view = self._try_get_relation(rel_id)
                subject = (relation_view or {}).get("subject") or {}
                obj = (relation_view or {}).get("object") or {}
                subject_label = self._object_label(subject.get("record_id"))
                object_label = self._object_label(obj.get("record_id"))
                self._state["known_relations"].append(
                    {"relation_id": rel_id, "rel_type": item.get("rel_type"),
                     "subject_record_id": subject.get("record_id"),
                     "subject_label": subject_label,
                     "object_record_id": obj.get("record_id"),
                     "object_label": object_label})

    def _try_get_record(self, record_id: str | None) -> dict | None:
        if not isinstance(record_id, str) or not record_id:
            return None
        try:
            view = self._facade.get_record(
                actor=self._owner, domain_id=self._domain, record_id=record_id)
        except PrimsError:
            return None
        self._remember_object(record_id, view.get("label"), view.get("type"),
                              view.get("revision"))
        return view

    def _try_get_relation(self, relation_id: str | None) -> dict | None:
        if not isinstance(relation_id, str) or not relation_id:
            return None
        try:
            return self._facade.get_relation(
                actor=self._owner, domain_id=self._domain, relation_id=relation_id)
        except PrimsError:
            return None

    def _remember_object(self, record_id: str | None, label: Any, type_key: Any,
                         revision: Any = None) -> None:
        if isinstance(record_id, str) and record_id:
            self._state["resolved_objects"][record_id] = {
                "label": label, "type": type_key, "revision": revision}

    def _object_label(self, record_id: str | None) -> str | None:
        if not isinstance(record_id, str) or not record_id:
            return None
        resolved = self._state["resolved_objects"].get(record_id)
        if resolved and isinstance(resolved.get("label"), str):
            return resolved["label"]
        view = self._try_get_record(record_id)
        return view.get("label") if isinstance(view, dict) else None

    # -- Explore ------------------------------------------------------------------
    def find_candidates(self, mention: str, *, limit: int = 20,
                        type_keys: list | None = None) -> dict:
        self._try_refresh_projection()
        result = self._facade.find_candidates(
            actor=self._owner, domain_id=self._domain, mention=mention, limit=limit,
            type_keys=type_keys)
        self._state["candidate_search"] = result
        for item in result.get("items", []):
            if isinstance(item, dict):
                self._remember_object(item.get("object_id"), item.get("label"),
                                      item.get("type"), item.get("revision"))
        return self.snapshot()

    def open_record(self, record_id: str, revision: int | None = None) -> dict:
        view = self._facade.get_record(actor=self._owner, domain_id=self._domain,
                                      record_id=record_id, revision=revision)
        revisions = self._facade.list_revisions(
            actor=self._owner, domain_id=self._domain, record_id=record_id)
        self._state["selected_record"] = view
        self._state["record_revisions"] = revisions
        self._remember_object(view.get("record_id"), view.get("label"),
                              view.get("type"), view.get("revision"))
        return self.snapshot()

    def open_relation(self, relation_id: str, revision: int | None = None) -> dict:
        view = self._facade.get_relation(actor=self._owner, domain_id=self._domain,
                                        relation_id=relation_id, revision=revision)
        self._state["selected_relation"] = view
        for end in ("subject", "object"):
            endpoint = view.get(end) or {}
            record_id = endpoint.get("record_id")
            if isinstance(record_id, str):
                self._try_get_record(record_id)
        rel_type = view.get("rel_type")
        if not any(r.get("relation_id") == relation_id
                   for r in self._state["known_relations"]):
            self._state["known_relations"].append(
                {"relation_id": relation_id, "rel_type": rel_type})
        return self.snapshot()

    # -- session-only feedback ----------------------------------------------------
    def add_feedback_comment(self, target_kind: str, target_reference: str, text: str) -> dict:
        try:
            self._feedback.add_comment(target_kind, target_reference, text)
        except ValueError as exc:
            raise WorkspaceError(
                "Choose a supported feedback target and enter a non-empty comment.",
                code="UI_INPUT") from exc
        self._state["feedback"] = self._feedback.snapshot()
        return self.snapshot()

    def clear_feedback(self) -> dict:
        self._feedback.clear_comments()
        self._state["feedback"] = self._feedback.snapshot()
        return self.snapshot()

    def simulate_feedback(self) -> dict:
        if not self._state["feedback"].get("comments"):
            raise WorkspaceError("Add at least one feedback comment before simulating a batch reply.",
                                 code="UI_INPUT")
        self._feedback.simulate_batch()
        self._state["feedback"] = self._feedback.snapshot()
        return self.snapshot()
