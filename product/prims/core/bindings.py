"""Exact DS-10 binding preimages (pure functions, no store access).

These build the *exact* objects whose domain-separated digests bind review,
approval and admission (DS-10 §3.2, §3.5, §5.2, §5.5, §5.6). WP01 provides
them as shared typed-core building blocks; the review/approval/admission
*procedures* that decide when to compute or compare them belong to WP03.

Every constructor validates its inputs and refuses (never repairs) a
noncanonical ``base`` with ``APPR_DIGEST_MISMATCH`` (V1-N29).
"""

from __future__ import annotations

from typing import Any, Mapping

from .canonical import CANONICAL_PROFILE, digest, is_digest_string
from .errors import PrimsError
from .ids import is_catalog_version, is_id, is_key
from .pins import validate_base

AUTHORITY_PREIMAGE_KEYS = ("request_id", "store_instance_id", "lineage_id", "domain_id", "route_id",
                           "recipient", "policy_revision", "prompt_template_version", "disclosure_scope")

GROUP_BINDING_KEYS = ("group_id", "group_key", "proposal_id", "proposal_revision", "context_digest", "source",
                      "catalog_version", "domain_id", "base", "group")

#: Approval fields covered by the binding digest; ``status`` and the local
#: ``approved_at`` are mutable/local and excluded (DS-10 §3.5).
APPROVAL_BINDING_KEYS = ("approval_id", "proposal_id", "proposal_revision", "review_generation", "group_id",
                         "group_key", "group_digest", "context_digest", "authority_binding_digest", "source_id",
                         "source_revision", "text_sha256", "catalog_version", "catalog_digest", "base",
                         "approved_by", "domain_id", "store_instance_id", "lineage_id", "digest_profile")
APPROVAL_EXCLUDED_KEYS = ("status", "approved_at")

ADMISSION_SCOPE_KEYS = ("issuer", "actor", "domain_id", "store_instance_id", "lineage_id", "operation_kind")
ADMISSION_OPERATION_KEYS = ("operation_id", "scope", "proposal_id", "proposal_revision", "group_id", "group_digest")

_ERR = "APPR_DIGEST_MISMATCH"


def _exact_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 2 ** 53


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise PrimsError(_ERR, message)


def authority_preimage(metadata: Mapping[str, Any]) -> dict:
    """``AuthorityPreimage`` over exactly the nine §3.2 fields.

    ``metadata`` may carry the two excluded fields
    (``authority_binding_digest``, ``disclosure_context_digest``); any other
    extra field is refused so a widened preimage cannot be hashed silently.
    """
    allowed = set(AUTHORITY_PREIMAGE_KEYS) | {"authority_binding_digest", "disclosure_context_digest"}
    _require(isinstance(metadata, Mapping) and set(AUTHORITY_PREIMAGE_KEYS) <= set(metadata) <= allowed,
             "authority preimage fields are not exact")
    out = {k: metadata[k] for k in AUTHORITY_PREIMAGE_KEYS}
    _require(out["recipient"] is None or isinstance(out["recipient"], str), "recipient must be string or null")
    for key in ("request_id", "store_instance_id", "lineage_id", "domain_id", "route_id", "policy_revision",
                "prompt_template_version"):
        _require(isinstance(out[key], str) and out[key] != "", "authority field must be a non-empty string")
    scope = out["disclosure_scope"]
    _require(isinstance(scope, list) and all(isinstance(p, str) and p for p in scope),
             "disclosure_scope must be a list of field paths")
    _require(len(set(scope)) == len(scope), "disclosure_scope has duplicate paths")
    return out


def authority_digest(metadata: Mapping[str, Any]) -> str:
    return digest("prims.request.authority/1", authority_preimage(metadata))


def group_binding(*, group_id: str, group_key: str, proposal_id: str, proposal_revision: int,
                  context_digest: str, source: Mapping[str, Any], catalog_version: str, domain_id: str,
                  base: Mapping[str, Any], group: Mapping[str, Any]) -> dict:
    """The exact §3.5 group binding object."""
    _require(is_id(group_id) and is_key(group_key) and is_id(proposal_id), "invalid group identity")
    _require(_exact_int(proposal_revision), "invalid proposal revision")
    _require(is_digest_string(context_digest), "invalid context digest")
    _require(isinstance(source, Mapping), "source must be an object")
    _require(is_catalog_version(catalog_version) and is_id(domain_id), "invalid catalog/domain")
    validate_base(base)
    _require(isinstance(group, Mapping) and group.get("group_key") == group_key, "group payload key mismatch")
    return {"group_id": group_id, "group_key": group_key, "proposal_id": proposal_id,
            "proposal_revision": proposal_revision, "context_digest": context_digest, "source": dict(source),
            "catalog_version": catalog_version, "domain_id": domain_id, "base": dict(base), "group": dict(group)}


def group_digest(**kwargs: Any) -> str:
    return digest("prims.review.group/1", group_binding(**kwargs))


def approval_binding(approval: Mapping[str, Any]) -> dict:
    """The approval binding preimage: the approval minus ``status``/``approved_at``."""
    _require(isinstance(approval, Mapping), "approval must be an object")
    keys = set(approval)
    _require(set(APPROVAL_BINDING_KEYS) <= keys <= set(APPROVAL_BINDING_KEYS) | set(APPROVAL_EXCLUDED_KEYS),
             "approval fields are not exact")
    out = {k: approval[k] for k in APPROVAL_BINDING_KEYS}
    for key in ("group_digest", "context_digest", "authority_binding_digest", "text_sha256", "catalog_digest"):
        _require(is_digest_string(out[key]), "approval digest field malformed")
    for key in ("proposal_revision", "review_generation", "source_revision"):
        _require(_exact_int(out[key]), "approval revision field invalid")
    for key in ("approval_id", "proposal_id", "group_id", "source_id", "approved_by", "domain_id",
                "store_instance_id", "lineage_id"):
        _require(is_id(out[key]), "approval identifier invalid")
    _require(is_key(out["group_key"]) and is_catalog_version(out["catalog_version"]), "approval key invalid")
    _require(out["digest_profile"] == CANONICAL_PROFILE, "unsupported digest profile")
    validate_base(out["base"])
    return out


def approval_digest(approval: Mapping[str, Any]) -> str:
    return digest("prims.approval/1", approval_binding(approval))


def admission_operation(operation: Mapping[str, Any]) -> dict:
    """The exact admission operation preimage (DS-10 §5.5), shape-checked."""
    _require(isinstance(operation, Mapping) and set(operation) == set(ADMISSION_OPERATION_KEYS),
             "admission operation fields are not exact")
    scope = operation["scope"]
    _require(isinstance(scope, Mapping) and set(scope) == set(ADMISSION_SCOPE_KEYS), "scope fields are not exact")
    _require(scope["operation_kind"] == "admission", "operation kind must be the wire value 'admission'")
    _require(isinstance(scope["issuer"], str) and scope["issuer"] != "", "admission requires an issuer")
    _require(is_digest_string(operation["group_digest"]), "group digest malformed")
    _require(_exact_int(operation["proposal_revision"]), "proposal revision invalid")
    return {k: (dict(operation[k]) if k == "scope" else operation[k]) for k in ADMISSION_OPERATION_KEYS}


def admission_operation_digest(operation: Mapping[str, Any]) -> str:
    return digest("prims.admission.operation/1", admission_operation(operation))
