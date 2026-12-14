"""PRIMS developer CLI (R1, DEV synthetic stores only).

Output is one JSON document on stdout, keys sorted, UTF-8:
``{"ok": true, "result": ...}`` or ``{"ok": false, "error": {...}}``.
Errors carry only the stable code/outcome/user action and allowlisted
detail — never paths, payload text, stack traces or exception messages.
Exit codes are stable:

=====  ==========================================================
0      success
2      usage error (argument parsing)
3      rejected / conflict
4      denied
5      held / locked / unavailable / unsupported / failed / in progress
6      unknown outcome (reconcile with ``operation show``)
7      not implemented (typed stub)
70     internal error (no details printed)
=====  ==========================================================

Write commands take ``--operation-id``; when omitted a fresh id is generated
and returned in the output (``generated_operation_id``, also on failure) —
keep it if you may retry. Retrying a capture/import with the same id and no
``--captured-at`` reuses the stored capture time, so the retry replays.
``--journal FILE`` stages captures in a CO-1 draft journal first.
``--diag-file FILE`` appends one sanitized JSONL event per command (outside
any repository; codes and counts only).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_operation_id, new_id
from prims.service import capture as capture_service
from prims.core.diagnostics import DIAG
from prims.service.facade import INTERFACE_REVISION, PrimsFacade
from prims.store import connection, lifecycle, schema

EXIT = {"rejected": 3, "conflict": 3, "denied": 4, "held": 5, "locked": 5, "unavailable": 5, "unsupported": 5,
        "failed": 5, "in_progress": 5, "unknown": 6, "not_implemented": 7}
MAX_INPUT_FILE = 2 * 1024 * 1024


class UsageError(Exception):
    pass


class InputUnavailable(Exception):
    """A named input file cannot be read (never reported with its path)."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # never echo argument values
        raise UsageError()


def _emit(stream, doc: dict) -> None:
    data = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
    buffer = getattr(stream, "buffer", None)
    if buffer is not None:  # always UTF-8, whatever the console code page (INT-04)
        stream.flush()
        buffer.write(data.encode("utf-8"))
        buffer.flush()
    else:
        stream.write(data)
        stream.flush()


def _read_file(path: str) -> bytes:
    p = Path(path)
    try:
        if p.stat().st_size > MAX_INPUT_FILE:
            raise PrimsError("CAP_PAYLOAD_TOO_LARGE", "input file too large", limit=MAX_INPUT_FILE)
        return p.read_bytes()
    except OSError:
        raise InputUnavailable() from None


def _json_file(path: str) -> Any:
    return canonical.strict_loads(_read_file(path), capture_service.CAPTURE_LIMITS)


def _local_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def _op(args, out: dict) -> str:
    if args.operation_id:
        return args.operation_id
    generated = "cli-" + new_id("op")[3:]
    out["generated_operation_id"] = generated
    return generated


def _text_arg(args) -> str:
    if args.text is not None:
        return args.text
    return capture_service.decode_utf8_exact(_read_file(args.text_file))


def _identity(f: PrimsFacade) -> dict:
    """Store identity for the draft-journal binding (kernel handle; not the Owner-only status output)."""
    ident = f.store.identity
    return {"store_id": ident.store_id, "store_instance_id": ident.store_instance_id, "lineage_id": ident.lineage_id}


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="prims", add_help=True)
    p.add_argument("--dev-root", help="prepared DEV root (or env PRIMS_DEV_ROOT)")
    p.add_argument("--diag-file", help="append one sanitized diagnostic event (outside any repository)")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=_Parser)

    def store_cmd(name, **kw):
        s = sub.add_parser(name, **kw)
        s.add_argument("--store", required=True)
        return s

    def scoped(s):
        s.add_argument("--actor", required=True)
        s.add_argument("--domain", required=True)
        return s

    def writer(s):
        scoped(s)
        s.add_argument("--operation-id")
        return s

    sub.add_parser("features")
    sub.add_parser("schema-digest")
    d = sub.add_parser("dev-root-init")
    d.add_argument("path")
    i = store_cmd("init")
    i.add_argument("--owner-label", required=True)
    i.add_argument("--domain-label", required=True)
    i.add_argument("--setup-id")
    store_cmd("status").add_argument("--actor", required=True)  # Owner-only (RP01 F-03)
    v = store_cmd("verify")
    v.add_argument("--actor", required=True)
    v.add_argument("--full", action="store_true")
    c = writer(store_cmd("capture"))
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--text-file")
    c.add_argument("--captured-at")
    c.add_argument("--language", default="und")
    c.add_argument("--journal")
    im = writer(store_cmd("import"))
    im.add_argument("--file", required=True)
    im.add_argument("--captured-at")
    im.add_argument("--language", default="und")
    co = writer(store_cmd("correct"))
    co.add_argument("--source-id", required=True)
    co.add_argument("--base-revision", type=int, required=True)
    co.add_argument("--reason", required=True)
    g = co.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--text-file")
    co.add_argument("--language", default="und")
    jr = writer(store_cmd("journal-replay"))
    jr.add_argument("--journal", required=True)
    jc = scoped(store_cmd("journal-reconcile"))
    jc.add_argument("--journal", required=True)
    jc.add_argument("--draft-id", required=True)
    so = scoped(store_cmd("source-show"))
    so.add_argument("--source-id", required=True)
    so.add_argument("--revision", type=int)
    st = scoped(store_cmd("stream"))
    st.add_argument("--after-seq", type=int, default=0)
    st.add_argument("--limit", type=int, default=50)
    se = scoped(store_cmd("search"))
    se.add_argument("--query", required=True)
    se.add_argument("--limit", type=int, default=20)
    store_cmd("projection-refresh").add_argument("--actor", required=True)  # Owner-only (RP01 F-03)
    ci = writer(store_cmd("catalog-install"))
    ci.add_argument("--file", required=True)
    rc = writer(store_cmd("record-create"))
    rc.add_argument("--request-file", required=True)
    rr = writer(store_cmd("record-revise"))
    rr.add_argument("--request-file", required=True)
    rs = scoped(store_cmd("record-show"))
    rs.add_argument("--record-id", required=True)
    rs.add_argument("--revision", type=int)
    rv = scoped(store_cmd("record-revisions"))
    rv.add_argument("--record-id", required=True)
    ca = scoped(store_cmd("candidates"))
    ca.add_argument("--mention", required=True)
    ca.add_argument("--limit", type=int, default=20)
    dc = writer(store_cmd("domain-create"))
    dc.add_argument("--label", required=True)
    ac = writer(store_cmd("actor-create"))
    ac.add_argument("--kind", required=True, choices=["person", "software", "external_unspecified"])
    ac.add_argument("--label", required=True)
    for name in ("grant-issue", "grant-revoke"):
        gi = writer(store_cmd(name))
        gi.add_argument("--grantee", required=True)
        gi.add_argument("--capability", required=True)
    os_ = scoped(store_cmd("operation-show"))
    os_.add_argument("--kind", required=True)
    os_.add_argument("--operation-id", required=True)
    return p


def _captured_at(f: PrimsFacade, args, op: str) -> str:
    """An explicit --captured-at, else the stored time of an earlier attempt with this id, else now (INT-02)."""
    if args.captured_at:
        return args.captured_at
    if args.operation_id:
        try:
            view = f.get_operation(actor=args.actor, domain_id=args.domain, kind="capture", operation_id=op)
            source_id = (view.get("receipt") or {}).get("source_id")
            if source_id:
                src = f.get_source(actor=args.actor, domain_id=args.domain, source_id=source_id, revision=1)
                stored = src.get("captured_at") or src.get("captured_literal")
                if stored:
                    return stored
        except PrimsError:
            pass  # the write itself reports any authority or state problem
    return _local_now()


def _capture_request(args, op: str, text: str, captured_at: str) -> dict:
    return {"capture_operation_id": op, "actor": args.actor, "domain_id": args.domain, "channel": "quick_note",
            "captured_at": captured_at,
            "original": {"encoding": "UTF-8", "language": args.language, "normalization": "none", "text": text}}


def _journal_error(out, result):
    out.update(operation_id=result["operation_id"], draft_id=result["draft_id"])
    error = PrimsError(result["code"], "the draft requires reconciliation", reconciliation_required=True)
    error.retryable, error.user_action = False, "reconcile"
    raise error


def _run(args, out: dict) -> Any:
    root = args.dev_root
    if args.cmd == "features":
        return dict(connection.sqlite_features(), interface_revision=INTERFACE_REVISION)
    if args.cmd == "schema-digest":
        return {"schema_version": schema.SCHEMA_VERSION, "schema_digest": schema.schema_digest()}
    if args.cmd == "dev-root-init":
        lifecycle.prepare_dev_root(args.path)
        return {"prepared": True}
    if args.cmd == "init":
        return PrimsFacade.create_store(args.store, owner_label=args.owner_label, domain_label=args.domain_label,
                                        dev_root=root, setup_id=args.setup_id)
    with PrimsFacade.open(args.store, dev_root=root, read_only=args.cmd in ("status", "verify"),
                          full_check=getattr(args, "full", False)) as f:
        cmd = args.cmd
        if cmd == "status":
            return f.status(actor=args.actor)
        if cmd == "verify":
            return f.verify(actor=args.actor)
        if cmd == "capture":
            op = _op(args, out)
            request = _capture_request(args, op, _text_arg(args), _captured_at(f, args, op))
            if args.journal:
                journal = capture_service.DraftJournal(args.journal)
                st = _identity(f)
                binding = {"store_id": st["store_id"], "store_instance_id": st["store_instance_id"],
                           "lineage_id": st["lineage_id"], "domain_id": args.domain, "actor": args.actor}
                if is_operation_id(op):
                    out["operation_id"] = op
                draft = journal.stage(request, binding)
                out["draft_id"] = draft
                res = journal.submit(draft, lambda r: f.capture_source(r)["receipt"], binding)
                if res["state"] == "reconciliation_required":
                    _journal_error(out, res)
                if res["state"] != "acknowledged":
                    raise PrimsError(res["code"], "the draft is kept in the journal")
                if res.get("reconciliation_required"):
                    out.update(journal_persisted=False, reconciliation_required=True, user_action="reconcile")
                return dict(out, receipt=res["ack"])
            return dict(out, **f.capture_source(request))
        if cmd in ("journal-replay", "journal-reconcile"):
            journal = capture_service.DraftJournal(args.journal)
            st = _identity(f)
            binding = {"store_id": st["store_id"], "store_instance_id": st["store_instance_id"],
                       "lineage_id": st["lineage_id"], "domain_id": args.domain, "actor": args.actor}
            if cmd == "journal-reconcile":
                res = journal.reconcile(args.draft_id, f, binding)
                if res["state"] == "reconciliation_required":
                    _journal_error(out, res)
                if res["state"] == "attention":
                    raise PrimsError(res["code"], "the operation committed with a different payload")
                return res
            results = journal.replay(lambda r: f.capture_source(r)["receipt"], binding)
            if results and results[-1]["state"] == "reconciliation_required":
                _journal_error(out, results[-1])
            if results and results[-1].get("submitted") is False:
                out.update(operation_id=results[-1]["operation_id"], draft_id=results[-1]["draft_id"])
                raise PrimsError("CAP_NOT_DURABLE", "intent failed before submission", durability="pending")
            return {"results": results}
        if cmd == "import":
            op = _op(args, out)
            return dict(out, **f.import_source(_read_file(args.file), operation_id=op, actor=args.actor,
                                               domain_id=args.domain, captured_at=_captured_at(f, args, op),
                                               language=args.language))
        if cmd == "correct":
            return dict(out, **f.correct_capture({
                "operation_id": _op(args, out), "actor": args.actor, "domain_id": args.domain,
                "source_id": args.source_id, "base_revision": args.base_revision, "reason": args.reason,
                "original": {"encoding": "UTF-8", "language": args.language, "normalization": "none",
                             "text": _text_arg(args)}}))
        if cmd == "source-show":
            return f.get_source(actor=args.actor, domain_id=args.domain, source_id=args.source_id,
                                revision=args.revision)
        if cmd == "stream":
            return f.list_stream(actor=args.actor, domain_id=args.domain, after_seq=args.after_seq, limit=args.limit)
        if cmd == "search":
            return f.search_sources(actor=args.actor, domain_id=args.domain, query=args.query, limit=args.limit)
        if cmd == "projection-refresh":
            return f.refresh_projection(actor=args.actor)
        if cmd == "catalog-install":
            return dict(out, **f.install_catalog({"operation_id": _op(args, out), "actor": args.actor,
                                                  "domain_id": args.domain, "catalog": _json_file(args.file)}))
        if cmd in ("record-create", "record-revise"):
            request = _json_file(args.request_file)
            if not isinstance(request, dict):
                raise PrimsError("MAN_INVALID", "request must be an object", path="$")
            request = dict(request, operation_id=_op(args, out), actor=args.actor, domain_id=args.domain)
            call = f.create_record if cmd == "record-create" else f.revise_record
            return dict(out, **call(request))
        if cmd == "record-show":
            return f.get_record(actor=args.actor, domain_id=args.domain, record_id=args.record_id,
                                revision=args.revision)
        if cmd == "record-revisions":
            return {"revisions": f.list_revisions(actor=args.actor, domain_id=args.domain, record_id=args.record_id)}
        if cmd == "candidates":
            return f.find_candidates(actor=args.actor, domain_id=args.domain, mention=args.mention, limit=args.limit)
        if cmd == "domain-create":
            return dict(out, **f.create_domain({"operation_id": _op(args, out), "actor": args.actor,
                                                "domain_id": args.domain, "label": args.label}))
        if cmd == "actor-create":
            return dict(out, **f.create_actor({"operation_id": _op(args, out), "actor": args.actor,
                                               "domain_id": args.domain, "actor_kind": args.kind,
                                               "display_label": args.label}))
        if cmd in ("grant-issue", "grant-revoke"):
            call = f.issue_grant if cmd == "grant-issue" else f.revoke_grant
            return dict(out, **call({"operation_id": _op(args, out), "actor": args.actor, "domain_id": args.domain,
                                     "grantee": args.grantee, "capability": args.capability}))
        if cmd == "operation-show":
            return f.get_operation(actor=args.actor, domain_id=args.domain, kind=args.kind,
                                   operation_id=args.operation_id)
    raise UsageError()  # pragma: no cover


def main(argv: list[str] | None = None, stdout=None) -> int:
    stdout = stdout or sys.stdout
    try:
        args = build_parser().parse_args(argv)
    except UsageError:
        _emit(stdout, {"ok": False, "error": {"code": "CLI_USAGE", "outcome": "rejected",
                                              "message": "invalid command line"}})
        return 2
    except SystemExit as exc:  # --help
        return int(exc.code or 0)
    out: dict = {}
    code, exit_code = None, 0
    try:
        result = _run(args, out)
        doc = {"ok": True, "result": result}
    except PrimsError as exc:
        doc, code, exit_code = {"ok": False, "error": exc.as_dict()}, exc.code, EXIT.get(exc.outcome, 70)
    except UsageError:
        doc, code, exit_code = {"ok": False, "error": {"code": "CLI_USAGE", "outcome": "rejected",
                                                          "message": "invalid command line"}}, "CLI_USAGE", 2
    except InputUnavailable:
        doc = {"ok": False, "error": {"code": "CLI_INPUT_UNAVAILABLE", "outcome": "unavailable",
                                        "message": "an input file is not available"}}
        code, exit_code = "CLI_INPUT_UNAVAILABLE", 5
    except Exception as exc:  # no message, path or traceback leaves the process
        doc = {"ok": False, "error": {"code": "CLI_INTERNAL", "outcome": "failed",
                                        "message": "internal error", "kind": type(exc).__name__}}
        code, exit_code = "CLI_INTERNAL", 70
    if not doc["ok"] and "generated_operation_id" in out:  # keep the id: the caller may retry with it (INT-03)
        doc["generated_operation_id"] = out["generated_operation_id"]
    if code == "OP_UNKNOWN_OUTCOME" or (not doc["ok"] and "operation_id" in out):
        doc["operation_id"] = out.get("operation_id") or out.get("generated_operation_id") or getattr(args, "operation_id", None)
        if "draft_id" in out:
            doc["draft_id"] = out["draft_id"]
    _emit(stdout, doc)
    _diagnose(args, code, exit_code)
    return exit_code


def _diagnose(args, code: str | None, exit_code: int) -> None:
    """One sanitized event per command when --diag-file is given; never affects the command (INT-06)."""
    if not args.diag_file:
        return
    try:
        if lifecycle._inside_repository(Path(args.diag_file).resolve().parent):
            return
        DIAG.configure_file(args.diag_file)
        DIAG.event("cli", "cli_command", command=args.cmd, exit=exit_code, code=code)
    except Exception:
        pass
    finally:
        DIAG.configure(None)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
