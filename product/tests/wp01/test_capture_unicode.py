"""Stage F: exact capture text, Unicode, limits, clocks and DS-09 capture cases.

Covers (traceability in test_obligations_scale):
- exact preservation of source text through every capture path (dict, JSON
  bytes, byte import, CLI text file) for line breaks, separators, spaces,
  joiners, combining marks, compatibility look-alikes, astral scalars,
  bidi controls and BOM; text digests and stored SQLite bytes;
- the 20,000-scalar limit on both transports; strict UTF-8 on import;
- anchors counted in code points (never UTF-16 units or bytes);
- CK-1 uncertain capture clocks and DC-01 trusted capture time;
- source corrections (new revision, old revision immutable);
- N-S01..N-S06.

Synthetic text only; every store lives under the external lab root.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unittest

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.text import CAPTURE_TEXT_LIMIT
from prims.service import capture as capture_mod
from prims.service.capture import DraftJournal
from tests.support.storekit import session
from tests.support import load_fixture, owner_of
from tests.support.storekit import SYNTHETIC_TEXT, synthetic_store

#: Exact-text cases: each must come back code point for code point, byte for byte.
EXACT_CASES = {
    "lf_cr_crlf": "line one\nline two\rline three\r\nline four\n",
    "unicode_separators": "para next line\u0085nel\u000bvt\u000cff",
    "spaces": " nbsp thin　ideographic​zwsp  trailing \t",
    "zwj_sequences": "\U0001F469‍\U0001F52C synthetic \U0001F9D1\U0001F3FD‍\U0001F52C",
    "combining_vs_precomposed": "é vs é; Å vs Å vs Å",
    "micro_vs_mu": "µm (micro sign) vs μm (Greek mu); Ω vs Ω",
    "astral_math_emoji": "\U0001D400\U0001D401 signal \U0001F9EA x\U00020000y",
    "bidi_controls": "abc‮FED‬ ⁦iso⁩ ‏",
    "bom_inside": "﻿leading BOM and inner ﻿ BOM",
    "fullwidth_cjk": "ＡＢＣ ABC 氧化镓 Ga₂O₃ ①",
    "variation_selectors": "辻\U000E0100 ❤️ ❤︎",
}


def blob(conn: sqlite3.Connection, source_id: str, revision: int = 1) -> bytes:
    return conn.execute("SELECT CAST(original_text AS BLOB) FROM source_capture WHERE source_id = ? AND revision = ?",
                        (source_id, revision)).fetchone()[0]


def source_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM source_capture").fetchone()[0]


class ExactText(unittest.TestCase):
    def test_every_case_round_trips_exactly_on_both_transports(self) -> None:
        with synthetic_store("cu-exact") as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            seen = {}
            for n, (name, text) in enumerate(sorted(EXACT_CASES.items())):
                for transport in ("dict", "bytes"):
                    with self.subTest(case=name, transport=transport):
                        req = kit.capture_request(f"cu-{n}-{transport}", text=text)
                        if transport == "dict":
                            ack = f.capture_source(req)["receipt"]
                        else:
                            raw = json.dumps(req, ensure_ascii=True).encode("ascii")  # \\u-escaped wire form
                            ack = f.capture_source_bytes(raw)["receipt"]
                        view = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=ack["source_id"])
                        self.assertEqual(view["text"], text)
                        self.assertEqual(blob(conn, ack["source_id"]), text.encode("utf-8"))
                        self.assertEqual(view["text_sha256"],
                                         "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest())
                        self.assertEqual(ack["payload_digest"], canonical.digest(capture_mod.CAPTURE_DOMAIN, req))
                        seen.setdefault(text, set()).add(ack["source_id"])
            # Identical text under different operation ids: distinct sources (never deduplicated).
            self.assertTrue(all(len(ids) == 2 for ids in seen.values()))

    def test_look_alikes_stay_distinct_sources_and_scan_exactly(self) -> None:
        with synthetic_store("cu-lookalike") as kit:
            f = kit.facade
            micro = f.capture_source(kit.capture_request("cu-micro", text="µm"))["receipt"]["source_id"]
            mu = f.capture_source(kit.capture_request("cu-mu", text="μm"))["receipt"]["source_id"]
            self.assertNotEqual(micro, mu)
            f.refresh_projection(actor=owner_of(f))
            # Short (< 3 code point) queries use the escaped bounded scan: exact code points.
            got = f.search_sources(actor=kit.actor, domain_id=kit.domain, query="µm")
            self.assertEqual((got["mode"], [i["source_id"] for i in got["items"]]), ("bounded_scan", [micro]))

    def test_trigram_search_folds_only_in_the_derived_index(self) -> None:
        # SC §1.10: text is stored exactly; normalized forms exist only in derived search columns. The FTS5
        # trigram tokenizer case-folds, so a >= 3 code point query matches folded look-alikes. Characterized
        # here (review item); every hit still carries its exact stored text.
        with synthetic_store("cu-fold") as kit:
            f = kit.facade
            texts = {"micro": "µm band synthetic", "mu": "μm band synthetic", "upper": "SYNTHETIC CAPS"}
            ids = {k: f.capture_source(kit.capture_request(f"cu-fold-{k}", text=t))["receipt"]["source_id"]
                   for k, t in texts.items()}
            f.refresh_projection(actor=owner_of(f))
            got = f.search_sources(actor=kit.actor, domain_id=kit.domain, query="µm band")
            self.assertEqual(got["mode"], "fts_trigram")
            self.assertEqual({i["source_id"] for i in got["items"]}, {ids["micro"], ids["mu"]})
            for item in got["items"]:
                full = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=item["source_id"])
                self.assertIn(full["text"], texts.values())
            caps = f.search_sources(actor=kit.actor, domain_id=kit.domain, query="synthetic caps")
            self.assertEqual([i["source_id"] for i in caps["items"]], [ids["upper"]])

    def test_preview_truncates_by_code_point_never_splitting_a_scalar(self) -> None:
        with synthetic_store("cu-preview") as kit:
            text = "\U0001F9EA" * 250
            ack = kit.facade.capture_source(kit.capture_request("cu-preview", text=text))["receipt"]
            item = kit.facade.list_stream(actor=kit.actor, domain_id=kit.domain)["items"][0]
            self.assertEqual(item["source_id"], ack["source_id"])
            self.assertEqual((item["preview"], item["preview_truncated"]), ("\U0001F9EA" * 200, True))

    def test_text_that_cannot_be_stored_is_refused_without_writing(self) -> None:
        with synthetic_store("cu-bad") as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            before = source_count(conn)
            for name, text in (("lone_high", "a\ud800b"), ("lone_low", "\udc00"), ("nul", "a\x00b"),
                               ("not_text", 42), ("none", None)):
                with self.subTest(case=name):
                    with self.assertRaises(PrimsError) as cm:
                        f.capture_source(kit.capture_request(f"cu-bad-{name}", text=text))
                    self.assertIn(cm.exception.code, ("VAL_INVALID", "CANON_SURROGATE"))
            self.assertEqual(source_count(conn), before)


class Limits(unittest.TestCase):
    def test_capture_limit_counts_scalar_values_on_both_transports(self) -> None:
        with synthetic_store("cu-limit") as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            for unit in ("x", "氧", "\U0001D400"):
                at, over = unit * CAPTURE_TEXT_LIMIT, unit * (CAPTURE_TEXT_LIMIT + 1)
                with self.subTest(unit=repr(unit)):
                    ok = f.capture_source(kit.capture_request(f"cu-at-{ord(unit)}", text=at))["receipt"]
                    self.assertEqual(blob(conn, ok["source_id"]), at.encode("utf-8"))
                    raw_ok = canonical.canonical_bytes(kit.capture_request(f"cu-atb-{ord(unit)}", text=at))
                    self.assertFalse(f.capture_source_bytes(raw_ok)["replayed"])
                    before = source_count(conn)
                    with self.assertRaises(PrimsError) as cm:
                        f.capture_source(kit.capture_request(f"cu-over-{ord(unit)}", text=over))
                    self.assertEqual(cm.exception.code, "CAP_PAYLOAD_TOO_LARGE")
                    raw_over = json.dumps(kit.capture_request(f"cu-overb-{ord(unit)}", text=over),
                                          ensure_ascii=False).encode("utf-8")
                    with self.assertRaises(PrimsError) as cm:
                        f.capture_source_bytes(raw_over)
                    self.assertEqual(cm.exception.code, "CAP_PAYLOAD_TOO_LARGE")
                    self.assertEqual(source_count(conn), before)

    def test_import_is_strict_utf8_and_byte_exact(self) -> None:
        with synthetic_store("cu-import") as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            good = "﻿BOM first\r\nCRLF line\rCR only\nµ μ \U0001F9EA".encode("utf-8")
            ack = f.import_source(good, operation_id="cu-imp-ok", actor=kit.actor, domain_id=kit.domain,
                                  captured_at="2026-12-11T09:30:00+09:00", language="en")["receipt"]
            self.assertEqual(blob(conn, ack["source_id"]), good)
            view = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=ack["source_id"])
            self.assertEqual((view["channel"], view["submission_mode"]), ("import", "byte_import"))
            before = source_count(conn)
            for name, data in (("invalid_byte", b"ok \xff"), ("overlong", b"\xc0\xaf"),
                               ("encoded_surrogate", b"\xed\xa0\x80"), ("truncated", b"\xe6\xb0"),
                               ("utf16_bom", "x".encode("utf-16"))):
                with self.subTest(case=name):
                    with self.assertRaises(PrimsError) as cm:
                        f.import_source(data, operation_id=f"cu-imp-{name}", actor=kit.actor, domain_id=kit.domain,
                                        captured_at="2026-12-11T09:30:00+09:00", language="en")
                    self.assertEqual(cm.exception.code, "CAP_UNSUPPORTED_ENCODING")
            self.assertEqual(source_count(conn), before)

    def test_cli_text_file_is_byte_exact(self) -> None:
        with synthetic_store("cu-cli", keep_open=False) as kit:
            text = EXACT_CASES["lf_cr_crlf"] + EXACT_CASES["bidi_controls"] + EXACT_CASES["astral_math_emoji"]
            path = kit.case / "note.txt"
            path.write_bytes(text.encode("utf-8"))
            res = kit.run_cli("capture", "--store", str(kit.store_dir), "--actor", kit.actor, "--domain", kit.domain,
                              "--operation-id", "cu-cli-1", "--captured-at", "2026-12-11T09:30:00+09:00",
                              "--text-file", str(path))
            self.assertEqual(res.returncode, 0, res.stdout)
            doc = json.loads(res.stdout.decode("utf-8"))
            sid = doc["result"]["receipt"]["source_id"]
            shown = kit.run_cli("source-show", "--store", str(kit.store_dir), "--actor", kit.actor, "--domain",
                                kit.domain, "--source-id", sid)
            self.assertEqual(json.loads(shown.stdout.decode("utf-8"))["result"]["text"], text)


class Anchors(unittest.TestCase):
    def _expr(self, start: int, end: int, quote: str) -> dict:
        return {"kind": "relative", "literal": quote, "relative_anchor": {"start": start, "end": end, "quote": quote},
                "timezone": "+09:00", "precision": "day"}

    def test_anchor_offsets_are_code_points(self) -> None:
        with synthetic_store("cu-anchor") as kit:
            f = kit.facade
            text = "\U0001F9EA" + SYNTHETIC_TEXT  # one astral scalar before 昨天
            ok = f.capture_source(kit.capture_request("cu-anc-ok", text=text,
                                                      event_time_expression=self._expr(1, 3, "昨天")))["receipt"]
            view = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=ok["source_id"])
            self.assertEqual(view["event_time_expression"]["relative_anchor"], {"start": 1, "end": 3, "quote": "昨天"})
            for name, (s, e) in (("utf16_units", (2, 4)), ("utf8_bytes", (4, 10)), ("past_end", (len(text), len(text) + 2))):
                with self.subTest(case=name):
                    with self.assertRaises(PrimsError) as cm:
                        f.capture_source(kit.capture_request(f"cu-anc-{name}", text=text,
                                                             event_time_expression=self._expr(s, e, "昨天")))
                    self.assertEqual(cm.exception.code, "VAL_INVALID")


class ClocksCK1(unittest.TestCase):
    def test_uncertain_clocks_are_stored_not_reordered_or_rejected(self) -> None:
        with synthetic_store("cu-ck1") as kit:
            f = kit.facade
            ids = []
            cases = [
                ("first", {"captured_at": "2026-12-11T09:00:00+09:00"}, "device_clock"),
                ("backwards", {"captured_at": "2026-12-11T08:00:00+09:00"}, "suspect"),
                ("future", {"captured_at": "2027-01-01T00:00:00Z"}, "suspect"),
                ("user_stated", {"captured_at": "2026-12-10T21:00:00+09:00", "captured_at_status": "user_stated"},
                 "user_stated"),
                ("unknown_offset", {"captured_at": "2026-12-11 09:30 local", "captured_at_status": "unknown_offset"},
                 "unknown_offset"),
                ("later", {"captured_at": "2026-12-11T09:20:00+09:00"}, "device_clock"),
            ]
            for name, over, status in cases:
                with self.subTest(case=name):
                    ack = f.capture_source(kit.capture_request(f"cu-ck-{name}", text=f"synthetic {name}", **over))
                    view = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=ack["receipt"]["source_id"])
                    self.assertEqual(view["clock_status"], status)
                    if status == "unknown_offset":
                        self.assertNotIn("captured_at", view)
                        self.assertEqual(view["captured_literal"], over["captured_at"])  # no invented offset
                    else:
                        self.assertEqual(view["captured_at"], over["captured_at"])     # stored as asserted
                    # DC-01: only a device-clock capture time is trusted context.
                    self.assertEqual(f.trusted_capture_time(view),
                                     over["captured_at"] if status == "device_clock" else None)
                    self.assertEqual(view["trusted_capture_time"], f.trusted_capture_time(view))
                    ids.append(ack["receipt"]["source_id"])
            stream = f.list_stream(actor=kit.actor, domain_id=kit.domain)["items"]
            self.assertEqual([i["source_id"] for i in stream], ids)  # recorded order, never capture-time order
            seqs = [i["recorded_seq"] for i in stream]
            self.assertEqual(seqs, sorted(seqs))


class Corrections(unittest.TestCase):
    def _correct(self, kit, op, sid, base, text, **extra):
        req = {"operation_id": op, "actor": kit.actor, "domain_id": kit.domain, "source_id": sid,
               "base_revision": base, "reason": "synthetic correction",
               "original": {"encoding": "UTF-8", "language": "zh-Hans+en", "normalization": "none", "text": text}}
        req.update(extra)
        return kit.facade.correct_capture(req)

    def test_correction_is_a_new_revision_and_the_original_is_immutable(self) -> None:
        with synthetic_store("cu-corr") as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            ack = f.capture_source(kit.capture_request("cu-corr-src", captured_at="2026-12-11T08:00:00+09:00",
                                                       captured_at_status="user_stated"))["receipt"]
            sid = ack["source_id"]
            fixed = SYNTHETIC_TEXT.replace("3次", "4次")
            rec = self._correct(kit, "cu-corr-1", sid, 1, fixed)["receipt"]
            self.assertEqual((rec["revision"], rec["base_revision"], rec["source_id"]), (2, 1, sid))
            self.assertEqual(rec["operation_id"], "cu-corr-1")
            op = f.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture_correction",
                                 operation_id="cu-corr-1")
            self.assertEqual((op["state"], op["receipt"]), ("completed", rec))
            old = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=sid, revision=1)
            new = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=sid)
            self.assertEqual((old["text"], new["text"], new["revision"]), (SYNTHETIC_TEXT, fixed, 2))
            # Capture time and its status are facts of the capture, carried unchanged.
            self.assertEqual((new["captured_at"], new["clock_status"]), (old["captured_at"], "user_stated"))
            self.assertEqual(blob(conn, sid, 1), SYNTHETIC_TEXT.encode("utf-8"))
            with self.assertRaises(PrimsError) as cm:
                self._correct(kit, "cu-corr-stale", sid, 1, "synthetic stale base")
            self.assertEqual(cm.exception.code, "OP_CONFLICT")
            conn.execute("BEGIN IMMEDIATE")
            try:
                with self.assertRaises(sqlite3.IntegrityError) as raw:
                    conn.execute("UPDATE source_capture SET original_text = 'tampered' WHERE source_id = ?", (sid,))
                self.assertIn("PRIMS:", str(raw.exception))
            finally:
                conn.execute("ROLLBACK")
            self.assertEqual(blob(conn, sid, 1), SYNTHETIC_TEXT.encode("utf-8"))

    def test_event_time_anchors_follow_the_corrected_text(self) -> None:
        with synthetic_store("cu-corr-anchor") as kit:
            f = kit.facade
            expr = {"kind": "relative", "literal": "昨天", "relative_anchor": {"start": 0, "end": 2, "quote": "昨天"},
                    "timezone": "+09:00", "precision": "day"}
            sid = f.capture_source(kit.capture_request("cu-ca-src", event_time_expression=expr))["receipt"]["source_id"]
            keeps = "昨天" + SYNTHETIC_TEXT[2:].replace("3次", "三次")
            self.assertEqual(self._correct(kit, "cu-ca-1", sid, 1, keeps)["receipt"]["revision"], 2)
            moved = "备注：" + keeps
            with self.assertRaises(PrimsError) as cm:  # carried anchor no longer quotes the text
                self._correct(kit, "cu-ca-2", sid, 2, moved)
            self.assertEqual((cm.exception.code, cm.exception.detail.get("field")), ("VAL_INVALID", "event_time_expression"))
            restated = dict(expr, relative_anchor={"start": 3, "end": 5, "quote": "昨天"})
            self.assertEqual(self._correct(kit, "cu-ca-3", sid, 2, moved, event_time_expression=restated
                                           )["receipt"]["revision"], 3)
            cleared = self._correct(kit, "cu-ca-4", sid, 3, "synthetic, no time", event_time_expression=None)
            view = f.get_source(actor=kit.actor, domain_id=kit.domain, source_id=sid)
            self.assertEqual((cleared["receipt"]["revision"], "event_time_expression" in view), (4, False))


class DS09CaptureCases(unittest.TestCase):
    def test_fixture_request_shape_and_digest(self) -> None:
        fixture = load_fixture("ds10/capture_request.json")
        ack_shape = set(load_fixture("ds10/capture_ack.json"))
        with synthetic_store("cu-fixture") as kit:
            req = dict(fixture, capture_operation_id="cu-fixture-1", actor=kit.actor, domain_id=kit.domain)
            ack = kit.facade.capture_source(req)["receipt"]
            self.assertTrue(ack_shape <= set(ack), sorted(ack_shape - set(ack)))
            self.assertEqual(ack["payload_digest"], canonical.digest("prims.capture.request/1", req))
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain, source_id=ack["source_id"])
            self.assertEqual(view["text"], fixture["original"]["text"])

    def test_ns01_capture_needs_no_model_and_is_searchable(self) -> None:
        with synthetic_store("cu-ns01") as kit:
            f = kit.facade
            ack = f.capture_source(kit.capture_request("cu-ns01"))["receipt"]
            self.assertEqual((ack["outcome"], ack["durability"]), ("committed", "committed"))
            with self.assertRaises(PrimsError) as cm:  # enrichment is WP02: a route that was never registered is refused, never queued
                f.request_enrichment({"actor": kit.actor, "domain_id": kit.domain, "source_id": ack["source_id"],
                                      "source_revision": 1, "route_id": "route_synthetic", "recipient": None,
                                      "prompt_template_version": "pt_syn", "disclosure_scope": []})
            self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
            f.refresh_projection(actor=owner_of(f))
            got = f.search_sources(actor=kit.actor, domain_id=kit.domain, query="氧化镓薄膜")
            self.assertEqual([i["source_id"] for i in got["items"]], [ack["source_id"]])

    def test_ns02_ns03_ns04_idempotency_conflict_and_distinct_sources(self) -> None:
        with synthetic_store("cu-ns02") as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            first = f.capture_source(kit.capture_request("cu-ns02"))
            again = f.capture_source(kit.capture_request("cu-ns02"))
            self.assertEqual((first["replayed"], again["replayed"], again["receipt"]),
                             (False, True, first["receipt"]))
            kit.reopen()
            f = kit.facade
            self.assertEqual(f.capture_source(kit.capture_request("cu-ns02"))["receipt"], first["receipt"])
            before = source_count(session(kit.facade.store).conn)
            with self.assertRaises(PrimsError) as cm:
                f.capture_source(kit.capture_request("cu-ns02", text=SYNTHETIC_TEXT + " "))
            self.assertEqual(cm.exception.code, "CAP_OPERATION_CONFLICT")
            other = f.capture_source(kit.capture_request("cu-ns04"))["receipt"]
            self.assertNotEqual(other["source_id"], first["receipt"]["source_id"])
            self.assertEqual(source_count(session(kit.facade.store).conn), before + 1)

    def test_ns05_draft_after_forced_close_is_never_saved(self) -> None:
        with synthetic_store("cu-ns05") as kit:
            path = kit.case / "drafts.jsonl"
            st = kit.facade.status(actor=owner_of(kit.facade))
            binding = {"store_id": st["store_id"], "store_instance_id": st["store_instance_id"],
                       "lineage_id": st["lineage_id"], "domain_id": kit.domain, "actor": kit.actor}
            draft = DraftJournal(path).stage(kit.capture_request("cu-ns05"), binding)
            kit.reopen()  # forced close before submission
            self.assertEqual(source_count(session(kit.facade.store).conn), 0)
            self.assertEqual(DraftJournal(path).state()[draft]["state"], "pending")  # never "saved"
            view = kit.facade.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture",
                                            operation_id="cu-ns05")
            self.assertEqual(view["state"], "not_found")
            [res] = DraftJournal(path).replay(lambda r: kit.facade.capture_source(r)["receipt"], binding)
            self.assertEqual((res["state"], source_count(session(kit.facade.store).conn)), ("acknowledged", 1))

    def test_ns06_hidden_domain_candidates_leak_nothing(self) -> None:
        with synthetic_store("cu-ns06", catalog=True) as kit:
            f = kit.facade
            hidden = f.create_domain({"operation_id": "cu-ns06-dom", "actor": kit.actor, "domain_id": kit.domain,
                                      "label": "Synthetic Hidden"})["receipt"]["created_domain_id"]
            colleague = f.create_actor({"operation_id": "cu-ns06-act", "actor": kit.actor, "domain_id": kit.domain,
                                        "actor_kind": "person", "display_label": "Synthetic Colleague"}
                                       )["receipt"]["actor_id"]
            errors = []
            for domain in (hidden, "dom_" + "0" * 32):
                with self.assertRaises(PrimsError) as cm:
                    f.find_candidates(actor=colleague, domain_id=domain, mention="Ga2O3")
                errors.append(cm.exception.as_dict())
            self.assertEqual(errors[0], errors[1])
            self.assertEqual(set(errors[0]), {"outcome", "code", "retryable", "user_action", "message"})


if __name__ == "__main__":
    unittest.main()
