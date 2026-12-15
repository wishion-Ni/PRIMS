"""Typed scientific values (DS-10 §2.3.1 authoritative encoding).

One encoding only. These validators check *shape and declared semantics*;
they never coerce, default, normalize or fill a value:

- ``integer`` is an exact JSON integer with ``|n| <= 2**53``; ``bool`` and
  ``float`` are rejected (never ``True -> 1``).
- ``quantity`` (``Qty``) keeps the decimal *string*, the unit, the original
  literal, the reported precision and the uncertainty *kind* exactly as
  supplied; no default unit/definition/precision is applied and reported
  uncertainty is never upgraded. Unit-dimension compatibility against the
  quantity definition is **not** checked in WP01 (documented limitation).
- ``time`` (``TimeExpr``) never guesses a timezone, never converts a relative
  literal to an instant and never widens/narrows precision. Interval endpoints
  are both explicit (possibly unknown); "ongoing"/open-ended semantics are not
  defined in V1 and are therefore not representable here.
- ``Unknown`` always carries a non-empty reason.
- ``ActorRef`` attribute values are *rows* (``actor_slot``), never stored in
  the attributes JSON; this module only validates their shape.
- References between records are relation rows, never attribute values; the
  catalog engine refuses a ``ref`` attribute kind.

All validators raise :class:`~prims.core.errors.ValueValidationError`
(``VAL_INVALID``) with a safe dotted ``path`` built only from catalog keys.
Trusted-context resolution failures raise ``GROUP_TRUSTED_CONTEXT`` without
echoing the reference.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from .canonical import INT_LIMIT, CanonicalError, V1_LIMITS, canonical_bytes, is_scalar_text
from .errors import PrimsError, ValueValidationError
from .ids import is_id, is_key
from .text import STRING_FIELD_LIMIT, parse_anchor
from .timeutil import is_offset

# --- closed vocabularies ----------------------------------------------------

TIME_KINDS = frozenset({"instant", "interval", "relative", "unknown"})
#: WP01-closed precision vocabulary (DS-10 lists "day"|"hour"|"minute"|...).
TIME_PRECISIONS = ("year", "month", "week", "day", "hour", "minute", "second",
                   "millisecond", "microsecond")
TIME_STATUSES = frozenset({"reported", "measured", "unknown"})
QTY_STATUSES = frozenset({"known", "unknown"})
UNCERTAINTY_KINDS = frozenset({"reported", "standard", "expanded", "unknown"})
EVIDENCE_STATUSES = frozenset({"stated", "inferred", "pending"})
EVIDENCE_BASES = frozenset({"source_anchor", "trusted_context", "derived", "unknown"})
CERTAINTIES = frozenset({"explicit_statement", "deterministic_normalization", "contextual_resolution",
                         "inferred_interpretation", "generated_suggestion", "unknown", "conflict"})
EPISTEMIC_STATUSES = frozenset({"reported", "measured", "derived", "estimated", "assumed", "inferred",
                                "unknown"})

#: Attribute kinds a catalog may declare. ``enum`` is declared as
#: ``{"enum": [...]}``; ``actor`` holds an ``ActorRef`` (stored in actor_slot).
SCALAR_ATTRIBUTE_KINDS = frozenset({"text", "integer", "time", "quantity", "actor"})

MANUAL_CERTAINTY_DEFAULT = "explicit_statement"
MANUAL_EPISTEMIC_DEFAULT = "reported"

_DECIMAL_RE = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?")
_DECIMAL_MAX = 64
_TYPEREF_ID_RE = re.compile(r"[a-z][a-z0-9_\-]*(\.[a-z0-9_\-]+)+(@[0-9]{1,9})?")
_CONTEXT_REF_MAX = 200
_TIME_VALUE_MAX = 200
_MAX_TIME_NESTING = 2  # interval -> endpoint; endpoints are never intervals


def _fail(path: str, message: str) -> ValueValidationError:
    return ValueValidationError(path, message)


def _require_keys(value: Any, path: str, required: Iterable[str], optional: Iterable[str] = ()) -> dict:
    if not isinstance(value, dict):
        raise _fail(path, "expected an object")
    req = set(required)
    allowed = req | set(optional)
    keys = set(value)
    if not req <= keys:
        raise _fail(path, "missing required field")
    if not keys <= allowed:
        raise _fail(path, "unknown field")
    return value


def _text(value: Any, path: str, *, max_len: int = STRING_FIELD_LIMIT, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise _fail(path, "expected a string")
    if not is_scalar_text(value):
        raise _fail(path, "string contains an unpaired surrogate")
    if "\x00" in value:
        raise _fail(path, "string contains NUL")
    if not allow_empty and value == "":
        raise _fail(path, "empty string; use an explicit unknown")
    if len(value) > max_len:
        raise _fail(path, "string too long")
    return value


def _bounded_object(value: Any, path: str) -> dict:
    if not isinstance(value, dict):
        raise _fail(path, "expected an object")
    try:
        canonical_bytes(value, V1_LIMITS)
    except CanonicalError:
        raise _fail(path, "object is not a bounded canonical value") from None
    return value


# --- Unknown ----------------------------------------------------------------

def is_unknown(value: Any) -> bool:
    """True for a structurally valid ``{"unknown": true, "reason": <non-empty>}``."""
    return (isinstance(value, dict) and set(value) == {"unknown", "reason"} and value["unknown"] is True
            and isinstance(value["reason"], str) and value["reason"] != ""
            and is_scalar_text(value["reason"]) and "\x00" not in value["reason"]
            and len(value["reason"]) <= STRING_FIELD_LIMIT)


def looks_like_unknown(value: Any) -> bool:
    return isinstance(value, dict) and "unknown" in value


def validate_unknown(value: Any, path: str) -> dict:
    _require_keys(value, path, ("unknown", "reason"))
    if value["unknown"] is not True:
        raise _fail(path, "unknown must be literal true")
    _text(value["reason"], path + ".reason")
    return value


def validate_unknowns_list(value: Any, path: str = "unknowns") -> list:
    """``Unknowns = list<{"slot", "reason"}>``: never carries an id/revision."""
    if not isinstance(value, list):
        raise _fail(path, "expected a list")
    seen = set()
    for i, item in enumerate(value):
        p = f"{path}[{i}]"
        _require_keys(item, p, ("slot", "reason"))
        if not is_key(item["slot"]):
            raise _fail(p + ".slot", "invalid slot key")
        _text(item["reason"], p + ".reason")
        if item["slot"] in seen:
            raise _fail(p + ".slot", "duplicate unknowns slot")
        seen.add(item["slot"])
    return value


# --- scalars ----------------------------------------------------------------

def validate_integer(value: Any, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(path, "expected an exact integer")
    if abs(value) > INT_LIMIT:
        raise _fail(path, "integer outside |n| <= 2^53")
    return value


def validate_text(value: Any, path: str) -> str:
    return _text(value, path)


def validate_enum(value: Any, allowed: Iterable[str], path: str) -> str:
    if not isinstance(value, str) or value not in set(allowed):
        raise _fail(path, "value not in the declared enum")
    return value


def is_decimal_string(value: Any) -> bool:
    return (isinstance(value, str) and len(value) <= _DECIMAL_MAX
            and _DECIMAL_RE.fullmatch(value) is not None)


def validate_decimal(value: Any, path: str) -> str:
    if not is_decimal_string(value):
        raise _fail(path, "expected a decimal string")
    return value


# --- references -------------------------------------------------------------

def validate_type_ref(value: Any, path: str) -> dict:
    _require_keys(value, path, ("id", "version"))
    if not isinstance(value["id"], str) or len(value["id"]) > 128 or not _TYPEREF_ID_RE.fullmatch(value["id"]):
        raise _fail(path + ".id", "invalid namespaced type id")
    v = value["version"]
    if isinstance(v, bool) or not isinstance(v, int) or v < 1 or v > INT_LIMIT:
        raise _fail(path + ".version", "invalid type version")
    return value


def validate_actor_ref(value: Any, path: str) -> dict:
    """``{"actor_id": id}``; arbitrary actor-identity text is rejected."""
    _require_keys(value, path, ("actor_id",))
    if not is_id(value["actor_id"]):
        raise _fail(path + ".actor_id", "invalid actor id")
    return value


REF_MODES = frozenset({"pinned", "logical", "temp"})


def classify_ref(value: Any, path: str) -> str:
    """Return ``pinned`` / ``logical`` / ``temp`` for a structurally valid Ref."""
    if not isinstance(value, dict):
        raise _fail(path, "expected a reference object")
    keys = set(value)
    if keys == {"existing_id", "expected_revision"}:
        if not is_id(value["existing_id"]):
            raise _fail(path + ".existing_id", "invalid id")
        r = value["expected_revision"]
        if isinstance(r, bool) or not isinstance(r, int) or r < 1 or r > INT_LIMIT:
            raise _fail(path + ".expected_revision", "invalid revision")
        return "pinned"
    if keys == {"existing_id"}:
        if not is_id(value["existing_id"]):
            raise _fail(path + ".existing_id", "invalid id")
        return "logical"
    if keys == {"temp_id"}:
        if not isinstance(value["temp_id"], str) or not is_key(value["temp_id"]):
            raise _fail(path + ".temp_id", "invalid temp id")
        return "temp"
    raise _fail(path, "invalid reference shape")


def validate_trusted_context_ref(value: Any, path: str) -> dict:
    _require_keys(value, path, ("context_ref", "value"))
    _text(value["context_ref"], path + ".context_ref", max_len=_CONTEXT_REF_MAX)
    v = value["value"]
    if v is None or isinstance(v, bool):
        return value
    if isinstance(v, int):
        if abs(v) > INT_LIMIT:
            raise _fail(path + ".value", "integer outside |n| <= 2^53")
        return value
    if isinstance(v, str):
        _text(v, path + ".value", allow_empty=True)
        return value
    raise _fail(path + ".value", "trusted context value must be null/boolean/string/integer")


def _same_json_scalar(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def resolve_trusted_context_ref(ref: Mapping[str, Any], trusted_context: Mapping[str, Any]) -> None:
    """Exact-match a TrustedContextRef against the disclosed map (DS-10 §2.3.1).

    A disclosed entry is ``{"type": ..., "value": ...}`` (DS-10 §6.2); the
    reference's ``value`` must equal the entry's ``value`` exactly (type
    included: ``true`` never equals ``1``). Missing entry, malformed entry and
    value mismatch are indistinguishable outward (``GROUP_TRUSTED_CONTEXT``);
    nothing falls back to local state.
    """
    name = ref.get("context_ref") if isinstance(ref, Mapping) else None
    if not isinstance(name, str) or name not in trusted_context:
        raise PrimsError("GROUP_TRUSTED_CONTEXT", "trusted context reference unresolved")
    entry = trusted_context[name]
    if not isinstance(entry, Mapping) or "value" not in entry or "value" not in ref:
        raise PrimsError("GROUP_TRUSTED_CONTEXT", "trusted context reference unresolved")
    if not _same_json_scalar(entry["value"], ref["value"]):
        raise PrimsError("GROUP_TRUSTED_CONTEXT", "trusted context reference unresolved")


# --- TimeExpr ---------------------------------------------------------------

_TIME_KEYS = ("kind", "value", "start", "end", "timezone", "precision", "literal", "anchor",
              "reference_time", "relative_anchor", "uncertainty", "status")


def validate_time_expr(value: Any, path: str, _depth: int = 0) -> dict:
    if _depth > _MAX_TIME_NESTING:
        raise _fail(path, "time expression nested too deeply")
    _require_keys(value, path, ("kind",), _TIME_KEYS)
    kind = value["kind"]
    if kind not in TIME_KINDS:
        raise _fail(path + ".kind", "invalid time kind")
    if "value" in value:
        _text(value["value"], path + ".value", max_len=_TIME_VALUE_MAX)
    if "literal" in value:
        _text(value["literal"], path + ".literal")
    if "timezone" in value:
        tz = value["timezone"]
        if not (tz == "unknown" or is_offset(tz)):
            raise _fail(path + ".timezone", "timezone must be an explicit offset or \"unknown\"")
    if "precision" in value and value["precision"] not in TIME_PRECISIONS:
        raise _fail(path + ".precision", "precision not in the closed vocabulary")
    if "status" in value and value["status"] not in TIME_STATUSES:
        raise _fail(path + ".status", "invalid time status")
    for key in ("anchor", "relative_anchor"):
        if key in value:
            try:
                parse_anchor(value[key])
            except PrimsError:
                raise _fail(path + "." + key, "invalid anchor") from None
    if "reference_time" in value:
        validate_trusted_context_ref(value["reference_time"], path + ".reference_time")
    if "uncertainty" in value:
        _bounded_object(value["uncertainty"], path + ".uncertainty")

    has_bounds = "start" in value or "end" in value
    if kind == "interval":
        if "start" not in value or "end" not in value:
            raise _fail(path, "interval requires explicit start and end (either may be unknown)")
        if "value" in value or "reference_time" in value:
            raise _fail(path, "interval carries no direct value or reference time")
        for key in ("start", "end"):
            endpoint = value[key]
            if looks_like_unknown(endpoint):
                validate_unknown(endpoint, path + "." + key)
            else:
                validate_time_expr(endpoint, path + "." + key, _depth + 1)
                if endpoint["kind"] == "interval":
                    raise _fail(path + "." + key, "interval endpoint cannot be an interval")
    elif has_bounds:
        raise _fail(path, "only an interval has start/end")
    if kind == "instant" and "value" not in value and "literal" not in value:
        raise _fail(path, "instant requires a value or the original literal")
    if kind == "relative":
        if "literal" not in value:
            raise _fail(path, "relative time requires the original literal")
        if "value" in value and "reference_time" not in value:
            raise _fail(path, "a resolved relative value requires its trusted reference time")
    if kind == "unknown":
        for key in ("value", "reference_time", "precision"):
            if key in value:
                raise _fail(path + "." + key, "unknown time carries no resolved value")
    return value


# --- Qty --------------------------------------------------------------------

def validate_quantity(value: Any, path: str) -> dict:
    _require_keys(value, path, ("definition", "value", "unit", "original_literal", "uncertainty",
                                "reported_precision", "status"), ("qualifiers",))
    status = value["status"]
    if status not in QTY_STATUSES:
        raise _fail(path + ".status", "invalid quantity status")
    definition = value["definition"]
    if looks_like_unknown(definition):
        validate_unknown(definition, path + ".definition")
    else:
        validate_type_ref(definition, path + ".definition")
    unit = value["unit"]
    if looks_like_unknown(unit):
        validate_unknown(unit, path + ".unit")
    else:
        _text(unit, path + ".unit", max_len=200)
    number = value["value"]
    if looks_like_unknown(number):
        validate_unknown(number, path + ".value")
        if status == "known":
            raise _fail(path + ".value", "a known quantity requires a decimal value")
    else:
        validate_decimal(number, path + ".value")
    _text(value["original_literal"], path + ".original_literal")
    unc = _require_keys(value["uncertainty"], path + ".uncertainty", ("kind",), ("value", "literal", "coverage"))
    if unc["kind"] not in UNCERTAINTY_KINDS:
        raise _fail(path + ".uncertainty.kind", "invalid uncertainty kind")
    if "value" in unc:
        validate_decimal(unc["value"], path + ".uncertainty.value")
    if "literal" in unc:
        _text(unc["literal"], path + ".uncertainty.literal")
    if "coverage" in unc:
        _text(unc["coverage"], path + ".uncertainty.coverage", max_len=200)
    precision = value["reported_precision"]
    if looks_like_unknown(precision):
        validate_unknown(precision, path + ".reported_precision")
    else:
        _text(precision, path + ".reported_precision", max_len=200)
    if "qualifiers" in value:
        _bounded_object(value["qualifiers"], path + ".qualifiers")
    return value


# --- attribute dispatch -----------------------------------------------------

def attribute_kind(spec: Any) -> str:
    """Normalize a catalog attribute spec to its kind name (no repair)."""
    if isinstance(spec, str) and spec in SCALAR_ATTRIBUTE_KINDS:
        return spec
    if isinstance(spec, dict) and set(spec) == {"enum"} and isinstance(spec["enum"], list):
        return "enum"
    raise _fail("catalog", "unsupported attribute kind")


def validate_attribute(spec: Any, value: Any, path: str) -> dict | str | int:
    """Validate one attribute value against its catalog spec.

    Any attribute may instead be an explicit :func:`validate_unknown` value.
    """
    if looks_like_unknown(value):
        return validate_unknown(value, path)
    kind = attribute_kind(spec)
    if kind == "text":
        return validate_text(value, path)
    if kind == "integer":
        return validate_integer(value, path)
    if kind == "time":
        return validate_time_expr(value, path)
    if kind == "quantity":
        return validate_quantity(value, path)
    if kind == "actor":
        return validate_actor_ref(value, path)
    return validate_enum(value, spec["enum"], path)


# --- FieldEvidence ----------------------------------------------------------

_FE_KEYS = ("basis", "anchor", "context_ref", "derivation", "reason", "certainty", "epistemic_status")


def validate_field_evidence(value: Any, path: str) -> dict:
    """Wire ``FieldEvidence`` (proposal origin) with SC §5.3 predicates."""
    _require_keys(value, path, ("basis", "certainty", "epistemic_status"), _FE_KEYS)
    basis = value["basis"]
    if basis not in EVIDENCE_BASES:
        raise _fail(path + ".basis", "invalid evidence basis")
    if value["certainty"] not in CERTAINTIES:
        raise _fail(path + ".certainty", "invalid certainty")
    if value["epistemic_status"] not in EPISTEMIC_STATUSES:
        raise _fail(path + ".epistemic_status", "invalid epistemic status")
    if "anchor" in value:
        try:
            parse_anchor(value["anchor"])
        except PrimsError:
            raise _fail(path + ".anchor", "invalid anchor") from None
    if "context_ref" in value:
        validate_trusted_context_ref(value["context_ref"], path + ".context_ref")
    if "derivation" in value:
        _text(value["derivation"], path + ".derivation")
    if "reason" in value:
        _text(value["reason"], path + ".reason")
    if basis == "source_anchor" and "anchor" not in value:
        raise _fail(path, "source_anchor evidence requires an anchor")
    if basis == "trusted_context" and "context_ref" not in value:
        raise _fail(path, "trusted_context evidence requires a context reference")
    if basis == "derived" and "derivation" not in value:
        raise _fail(path, "derived evidence requires a derivation")
    if basis == "unknown" and "reason" not in value:
        raise _fail(path, "unknown evidence requires a reason")
    if value["certainty"] == "inferred_interpretation" and "derivation" not in value:
        raise _fail(path, "inferred interpretation must state its derivation")
    return value


def validate_manual_evidence(value: Any, path: str) -> dict:
    """Manual-entry evidence (SC §5.3 mapping): no wire basis, no anchor.

    Returns a new dict with the documented defaults applied *only* for the two
    declared-by-user fields (``certainty`` → ``explicit_statement``,
    ``epistemic_status`` → ``reported``); nothing else is filled.
    """
    if value is None:
        value = {}
    _require_keys(value, path, (), ("certainty", "epistemic_status", "derivation", "reason"))
    out = dict(value)
    out.setdefault("certainty", MANUAL_CERTAINTY_DEFAULT)
    out.setdefault("epistemic_status", MANUAL_EPISTEMIC_DEFAULT)
    if out["certainty"] not in CERTAINTIES:
        raise _fail(path + ".certainty", "invalid certainty")
    if out["epistemic_status"] not in EPISTEMIC_STATUSES:
        raise _fail(path + ".epistemic_status", "invalid epistemic status")
    for key in ("derivation", "reason"):
        if key in out:
            _text(out[key], path + "." + key)
    if out["certainty"] == "inferred_interpretation" and "derivation" not in out:
        raise _fail(path, "inferred interpretation must state its derivation")
    return out


def evidence_status_consistent(evidence_status: str, assertion_evidence: Mapping[str, Any]) -> bool:
    """DS-10 §2.3.1 evidence-status consistency predicate (pure; used by WP03).

    ``stated`` needs explicit/deterministic anchored support or a trusted
    context; ``inferred`` needs ``derived`` + ``inferred_interpretation``;
    ``pending`` is a declared unresolved participant (no evidence predicate).
    """
    if evidence_status not in EVIDENCE_STATUSES:
        return False
    basis = assertion_evidence.get("basis")
    certainty = assertion_evidence.get("certainty")
    if evidence_status == "stated":
        return ((basis == "source_anchor" and certainty in ("explicit_statement", "deterministic_normalization"))
                or basis == "trusted_context")
    if evidence_status == "inferred":
        return basis == "derived" and certainty == "inferred_interpretation"
    return True
