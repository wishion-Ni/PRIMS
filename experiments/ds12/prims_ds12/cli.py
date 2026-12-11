"""Command-line driver over the shared domain service (CLI first; no UI)."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import uuid
from pathlib import Path

from . import diagnostics, fixture_model, native, recovery, service
from .canonical import INT_LIMIT, MAX_INT_DIGITS, StrictJSONError, strict_loads
from .store import PrimsError, Store, ensure_fresh_owned_dir

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_scenario.json"


def _out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def _read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


_INT_LITERAL = re.compile(r"-?[0-9]{1,%d}" % MAX_INT_DIGITS, re.ASCII)


def typed_attributes(text_pairs=None, int_pairs=None, unknown_names=None) -> dict:
    """Explicit typed CLI attributes; nothing is inferred from the value's spelling.

    --text-attr NAME=TEXT   literal text, kept exactly (including "?", "3", "" or "=")
    --int-attr NAME=INT     ASCII decimal integer within the exact range (no 3.0/true/+3)
    --unknown-attr NAME     the explicit unknown marker {"unknown": true}
    A name given twice (in any form) is rejected, never last-wins. Catalog type rules
    are applied afterwards by the service, exactly as for AI admission."""
    out = {}

    def put(name, value):
        if not name:
            raise PrimsError("rejected", "invalid_attribute_argument", "attribute name is empty")
        if name in out:
            raise PrimsError("rejected", "duplicate_attribute", "attribute given more than once")
        out[name] = value

    for pair in text_pairs or []:
        name, sep, value = pair.partition("=")
        if not sep:
            raise PrimsError("rejected", "invalid_attribute_argument", "--text-attr needs NAME=TEXT")
        put(name, value)
    for pair in int_pairs or []:
        name, sep, value = pair.partition("=")
        if not sep or not _INT_LITERAL.fullmatch(value):
            raise PrimsError("rejected", "invalid_integer_literal",
                             f"--int-attr needs NAME=INT with at most {MAX_INT_DIGITS} ASCII digits")
        number = int(value)
        if abs(number) > INT_LIMIT:
            raise PrimsError("rejected", "invalid_integer_literal", "integer outside exact range")
        put(name, number)
    for name in unknown_names or []:
        put(name, {"unknown": True})
    return out


def _read_json_file(path: str, code: str):
    try:
        return strict_loads(Path(path).read_bytes())
    except StrictJSONError as exc:
        raise PrimsError("rejected", code, str(exc)) from None


def run(args) -> dict:
    cmd = args.cmd
    if cmd == "init":
        with Store.genesis(Path(args.store), args.owner, args.domain) as s:
            return {"outcome": "created", "identity": s.identity()}
    if cmd == "restore-inspect":
        return recovery.restore_inspect(Path(args.backup), Path(args.dest))
    if cmd == "demo":
        return demo(Path(args.runtime))
    if cmd == "ui":
        from . import ui_tk  # optional; imported only when requested
        return ui_tk.run(Path(args.store), args.actor, args.domain, args.close_after_ms)
    with Store.open(Path(args.store)) as s:
        dom = (lambda: service.domain_by_label(s, args.domain))
        if cmd == "status":  # diagnostics location is reported locally only, never logged
            return {"identity": s.identity(), "counts": service.counts(s),
                    "diagnostics": diagnostics.status()}
        if cmd == "capture":
            text = _read_text(args.text_file) if args.text_file else args.text
            return service.capture_source(s, args.actor, dom(), text, args.captured_at)
        if cmd == "add-object":
            attrs = typed_attributes(args.text_attr, args.int_attr, args.unknown_attr)
            return service.create_object_manual(s, args.actor, dom(), args.type, args.label,
                                                attrs, args.alias)
        if cmd == "candidates":
            return service.list_candidates(s, args.actor, dom(), args.term, args.type, args.limit)
        if cmd == "request":
            res = service.request_proposal(s, args.actor, args.source, args.term)
            res.pop("context")
            return res
        if cmd == "fixture-respond":
            raw = fixture_model.propose(service.build_context(s, args.actor, args.request))
            if raw is None:
                return {"outcome": "no_proposal", "request_id": args.request}
            return service.ingest_response(s, args.actor, args.request, raw)
        if cmd == "ingest":
            return service.ingest_response(s, args.actor, args.request, Path(args.file).read_bytes())
        if cmd == "review":
            return service.review(s, args.actor, args.proposal)
        if cmd == "approve":
            return service.approve_group(s, args.actor, args.proposal, args.revision, args.group, args.digest)
        if cmd == "edit-group":
            group = _read_json_file(args.file, "malformed_edit")
            return service.edit_group(s, args.actor, args.proposal, args.revision, args.group, group)
        if cmd == "admit":
            return service.admit_group(s, args.actor, args.op, args.proposal, args.revision, args.group,
                                       args.digest)
        if cmd == "query":
            return service.query(s, args.actor, dom(), args.term, args.type)
        if cmd == "source":
            return service.source_view(s, args.actor, args.source)
        if cmd == "search-notes":
            return service.search_sources(s, args.actor, dom(), args.term)
        if cmd == "bind-root":
            return native.bind_root(s, args.actor, dom(), args.path)
        if cmd == "ref-file":
            return native.reference_file(s, args.actor, args.root, args.rel, args.object)
        if cmd == "verify-ref":
            return native.verify_reference(s, args.actor, args.ref)
        if cmd == "backup":
            return recovery.backup(s, args.actor, Path(args.dest))
    raise SystemExit(f"unknown command {cmd}")


def demo(runtime: Path) -> dict:
    """End-to-end synthetic vertical slice in a fresh owned run directory."""
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if not runtime.is_dir():
        raise PrimsError("unavailable", "runtime_missing", "runtime root must already exist")
    run_dir = ensure_fresh_owned_dir(runtime / f"ds12-demo-{uuid.uuid4().hex[:12]}", "demo run")
    owner, steps = fx["owner"], {}
    store_dir = run_dir / "store"
    s = Store.genesis(store_dir, owner, fx["domain"])
    try:
        d = service.domain_by_label(s, fx["domain"])
        ids = {}
        for o in fx["objects"]:
            ids[o["key"]] = service.create_object_manual(s, owner, d, o["type"], o["label"], o["attributes"],
                                                         o["aliases"])["object_id"]
        c1 = service.capture_source(s, owner, d, fx["notes"]["main"], fx["captured_at"])
        c2 = service.capture_source(s, owner, d, fx["notes"]["main"], fx["captured_at"])
        steps["distinct_capture_ids"] = c1["source_id"] != c2["source_id"]
        steps["cjk_two_char_candidates"] = [i["object_id"] for i in
                                            service.list_candidates(s, owner, d, "硅片")["items"]]
        req = service.request_proposal(s, owner, c1["source_id"], ["光谱仪A", "氧化镓", "硅片"])
        ready = service.ingest_response(s, owner, req["request_id"], fixture_model.propose(req["context"]))
        g = ready["review"]["groups"][0]
        steps["review"] = {"proposal_id": ready["proposal_id"], "group": g["group_key"],
                           "digest": g["digest"], "unresolved": ready["review"]["unresolved"]}
        service.approve_group(s, owner, ready["proposal_id"], 1, g["group_key"], g["digest"])
        op = "op-demo-1"
        r1 = service.admit_group(s, owner, op, ready["proposal_id"], 1, g["group_key"], g["digest"])
        r2 = service.admit_group(s, owner, op, ready["proposal_id"], 1, g["group_key"], g["digest"])
        steps["receipt"] = r1
        steps["retry_returns_same_receipt"] = (r2["store"] == r1["store"] and r2["created"] == r1["created"])
        event_id = r1["created"][0]["object_id"]

        native_root = run_dir / "native"
        native_root.mkdir()
        for f in fx["native_files"]:
            p = native_root / Path(f["rel"])
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "x", encoding="utf-8", newline="") as fh:
                fh.write(f["text"])
        root = native.bind_root(s, owner, d, str(native_root))
        ref = native.reference_file(s, owner, root["root_id"], fx["native_files"][0]["rel"], event_id)
        steps["native_ref"] = ref
        steps["native_verify"] = native.verify_reference(s, owner, ref["ref_id"])
        steps["query"] = service.query(s, owner, d, term="measurement")

        pending = service.request_proposal(s, owner, c2["source_id"], ["光谱仪A"])
        late_raw = fixture_model.propose(pending["context"])
        before = service.counts(s)
    finally:
        s.close()

    with Store.open(store_dir) as s2:  # restart
        steps["restart_counts_equal"] = service.counts(s2) == before
        bk = recovery.backup(s2, owner, run_dir / "backup-1")
        steps["backup"] = {k: bk[k] for k in ("outcome", "generation_id", "cutoff")}
    restored = recovery.restore_inspect(run_dir / "backup-1", run_dir / "restore-1")
    steps["restore"] = {k: restored[k] for k in ("outcome", "promoted", "identity", "semantic_match",
                                                 "suspended", "limitations")}
    with Store.open(run_dir / "restore-1") as r:
        steps["late_response_after_restore"] = service.ingest_response(r, owner, pending["request_id"], late_raw)
        steps["restored_counts"] = service.counts(r)
    return {"outcome": "demo_complete", "run_dir_name": run_dir.name, "steps": steps}


def build_parser():
    p = argparse.ArgumentParser(prog="prims_ds12", description="DS-12-A01 synthetic vertical slice",
                                allow_abbrev=False)
    p.add_argument("--log-dir", help="existing parent + log directory outside Git for this run's "
                                     "diagnostic JSON Lines (default: $PRIMS_DS12_LOG_DIR; demo: "
                                     "<runtime>/logs; otherwise no file sink)")
    p.add_argument("--log-level", choices=sorted(diagnostics.LEVELS),
                   help="INFO (default, or $PRIMS_DS12_LOG_LEVEL) or DEBUG")
    p.add_argument("--log-stderr", action="store_true",
                   help="also mirror sanitized WARNING+ diagnostic events to stderr")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name, store=True, actor=True, domain=False):
        sp = sub.add_parser(name, allow_abbrev=False)
        if store:
            sp.add_argument("store")
        if actor:
            sp.add_argument("--actor", required=True)
        if domain:
            sp.add_argument("--domain", required=True)
        return sp

    sp = cmd("init", actor=False)
    sp.add_argument("--owner", required=True)
    sp.add_argument("--domain", required=True)
    cmd("status", actor=False)
    sp = cmd("capture", domain=True)
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--text-file")
    sp.add_argument("--captured-at")
    sp = cmd("add-object", domain=True)
    sp.add_argument("--type", required=True)
    sp.add_argument("--label", required=True)
    sp.add_argument("--alias", action="append")
    sp.add_argument("--text-attr", action="append", metavar="NAME=TEXT",
                    help="text attribute, kept literally (\"?\" is text, not unknown)")
    sp.add_argument("--int-attr", action="append", metavar="NAME=INT",
                    help="integer attribute: ASCII decimal digits, optional leading '-'")
    sp.add_argument("--unknown-attr", action="append", metavar="NAME",
                    help="attribute explicitly unknown ({\"unknown\": true})")
    sp = cmd("candidates", domain=True)
    sp.add_argument("--term", required=True)
    sp.add_argument("--type", action="append")
    sp.add_argument("--limit", type=int, default=20)
    sp = cmd("request")
    sp.add_argument("--source", required=True)
    sp.add_argument("--term", action="append", default=[])
    sp = cmd("fixture-respond")
    sp.add_argument("--request", required=True)
    sp = cmd("ingest")
    sp.add_argument("--request", required=True)
    sp.add_argument("--file", required=True)
    sp = cmd("review")
    sp.add_argument("--proposal", required=True)
    for name in ("approve", "admit", "edit-group"):
        sp = cmd(name)
        sp.add_argument("--proposal", required=True)
        sp.add_argument("--revision", type=int, required=True)
        sp.add_argument("--group", required=True)
        if name != "edit-group":
            sp.add_argument("--digest", required=True)
        else:
            sp.add_argument("--file", required=True)
        if name == "admit":
            sp.add_argument("--op", required=True)
    sp = cmd("query", domain=True)
    sp.add_argument("--term")
    sp.add_argument("--type")
    sp = cmd("source")
    sp.add_argument("--source", required=True)
    sp = cmd("search-notes", domain=True)
    sp.add_argument("--term", required=True)
    sp = cmd("bind-root", domain=True)
    sp.add_argument("--path", required=True)
    sp = cmd("ref-file")
    sp.add_argument("--root", required=True)
    sp.add_argument("--rel", required=True)
    sp.add_argument("--object")
    sp = cmd("verify-ref")
    sp.add_argument("--ref", required=True)
    sp = cmd("backup")
    sp.add_argument("--dest", required=True)
    sp = cmd("restore-inspect", store=False, actor=False)
    sp.add_argument("--backup", required=True)
    sp.add_argument("--dest", required=True)
    sp = cmd("ui", domain=True)
    sp.add_argument("--close-after-ms", type=int, help="smoke test: close the window automatically")
    sp = cmd("demo", store=False, actor=False)
    sp.add_argument("--runtime", required=True, help="existing external synthetic runtime root")
    return p


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    args = build_parser().parse_args(argv)
    log_dir = args.log_dir or os.environ.get("PRIMS_DS12_LOG_DIR") or (
        str(Path(args.runtime) / "logs") if args.cmd == "demo" else None)
    level = args.log_level or os.environ.get("PRIMS_DS12_LOG_LEVEL", "INFO").upper()
    diagnostics.configure("cli", log_dir, level if level in diagnostics.LEVELS else "INFO",
                          stderr=args.log_stderr)
    code = 0
    try:
        with diagnostics.operation("cli", "cli_command", command=args.cmd):
            result = run(args)
        _out(result)
    except PrimsError as exc:
        _out(exc.as_dict())
        code = 3
    except Exception as exc:  # noqa: BLE001 - sanitized; no traceback, message or arguments
        _out({"outcome": "unknown", "code": "unexpected_exception", "exc_class": type(exc).__name__,
              "diagnostic_corr": getattr(exc, "_prims_diag_corr", None),
              "message": "unexpected failure; the operation may or may not have taken effect. "
                         "Reconcile with 'status' and receipts before retrying."})
        code = 4
    finally:
        diagnostics.event(logging.INFO, "cli", "cli.exit", exit_code=code)
        diagnostics.shutdown()
    return code
