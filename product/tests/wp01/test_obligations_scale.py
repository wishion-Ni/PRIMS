"""Stage F: WP01 obligation traceability, PT-T, ported B-F02 sweeps, M-01..M-03 baselines.

- ``OBLIGATIONS`` maps each WP01 test obligation (R1 packages §2; SC §18;
  EP §13.1 probes; DS-09 N-S cases; DC-01/02/04; B-F02) to the tests that
  exercise it on the real DDL and services. ``NOT_COVERED`` lists what WP01
  I-1 does not exercise, with the owner/checkpoint. The traceability test
  fails if a named test disappears.
- PT-T: pointer integrity after every service transaction.
- B-F02 port: a malformed-argument sweep over every implemented facade
  call (typed errors only, no writes) and diagnostics enum robustness.
- M-01..M-03 / V-05/V-06 harness: measurements only, no thresholds
  (EP §6: the owner sets targets after the baseline). The default run uses a
  small smoke scale; ``PRIMS_SCALE_RECORDS=<n>`` runs a larger baseline.
  Results go to the external lab root, never into the repository.
"""

from __future__ import annotations

import importlib
import json
import os
import statistics
import sqlite3
import time
import unittest
from pathlib import Path

from prims.core import diagnostics
from prims.core.errors import PrimsError
from prims.service.facade import PrimsFacade
from prims.store import integrity
from tests.support.storekit import session
from tests.support import load_fixture, owner_of
from tests.support.storekit import SYNTHETIC_TEXT, synthetic_store

CATALOG_VERSION = load_fixture("ds10/catalog.json")["version"]

OBLIGATIONS: dict[str, list[str]] = {
    # SC §18 named obligations
    "PT-T": ["test_schema_structure.RecordsAndPointers.test_pointer_rules",
             "test_records_query_cli.RevisionTests.test_pointer_cannot_be_moved_to_a_non_successor",
             "test_review_regressions.RawSchemaRegressions.test_rel09_policy_insert_advances_domain_pointer",
             "test_obligations_scale.PointerIntegrity.test_pt_t_after_every_service_transaction"],
    "EV-T": ["test_records_query_cli.ManualEvidenceTests.test_ev_t_holds_after_mixed_writes",
             "test_schema_structure.Evidence.test_evidence_from_other_domain_source",
             "test_schema_structure.Evidence.test_evidence_operation_must_match_target",
             "test_review_regressions.RawSchemaRegressions.test_rel07_identifier_claim_evidence_must_be_same_record"],
    "CK-1": ["test_capture_unicode.ClocksCK1.test_uncertain_clocks_are_stored_not_reordered_or_rejected",
             "test_schema_structure.Sources.test_clock_representation"],
    "CO-1": ["test_faults_co1.ProcessFaultsCO1.test_child_killed_after_commit_before_ack_replay_returns_same_receipt",
             "test_faults_co1.ProcessFaultsCO1.test_child_killed_inside_transaction_leaves_no_rows_and_replay_commits",
             "test_faults_co1.ProcessFaultsCO1.test_two_processes_racing_one_operation_id_create_one_source",
             "test_faults_co1.JournalStoreCO1.test_changed_payload_under_same_operation_id_conflicts_without_write",
             "test_faults_co1.JournalStoreCO1.test_torn_ack_line_then_replay_converges"],
    # Decisions / contract checks
    "DC-01": ["test_capture_unicode.ClocksCK1.test_uncertain_clocks_are_stored_not_reordered_or_rejected"],
    "DC-02": ["test_schema_dc02.DC02Positive.test_multi_revision_group_approval_and_admission",
              "test_schema_dc02.DC02PinNegatives.test_same_domain_foreign_request_pin_under_own_request",
              "test_schema_dc02.DC02PinNegatives.test_cross_domain_foreign_request_pin",
              "test_schema_dc02.DC02ApprovalNegatives.test_substituted_approval_pin",
              "test_schema_dc02.DC02ApprovalNegatives.test_admission_consumes_exactly_once"],
    "DC-04": ["test_schema_dc04.DC04.test_null_issuer_admission_refused",
              "test_schema_dc04.DC04.test_duplicate_null_issuer_attempts_refused_each_time",
              "test_schema_dc04.DC04.test_sqlite_null_distinctness_is_real_hazard",
              "test_authority_operations.OperationScope.test_capture_has_no_issuer_every_other_kind_is_cli"],
    # DS-10 vectors and fixtures
    "DS10-3.4/3.5": ["test_core_vectors.CanonicalVectorTests.test_four_canonical_vectors",
                     "test_core_vectors.FixtureDigestTests.test_eleven_ds10_digests",
                     "test_core_vectors.FixtureFidelityTests.test_fixture_files_match_design_documents"],
    "V1-P13/N29": ["test_core_vectors.FixtureDigestTests.test_v1_p13_base_derivation_and_expansion",
                   "test_core_vectors.NegativeVectorTests.test_v1_n29_all_seven_forms_refused_in_group_binding"],
    # DS-09 N-S cases in WP01 scope
    "N-S01": ["test_capture_unicode.DS09CaptureCases.test_ns01_capture_needs_no_model_and_is_searchable"],
    "N-S02": ["test_capture_unicode.DS09CaptureCases.test_ns02_ns03_ns04_idempotency_conflict_and_distinct_sources",
              "test_authority_operations.Idempotency.test_capture_replay_and_conflict"],
    "N-S03": ["test_capture_unicode.DS09CaptureCases.test_ns02_ns03_ns04_idempotency_conflict_and_distinct_sources"],
    "N-S04": ["test_capture_unicode.DS09CaptureCases.test_ns02_ns03_ns04_idempotency_conflict_and_distinct_sources",
              "test_faults_co1.JournalStoreCO1.test_identical_text_in_two_drafts_yields_two_sources"],
    "N-S05": ["test_capture_unicode.DS09CaptureCases.test_ns05_draft_after_forced_close_is_never_saved"],
    "N-S06": ["test_capture_unicode.DS09CaptureCases.test_ns06_hidden_domain_candidates_leak_nothing",
              "test_records_query_cli.CrossDomainTests.test_candidates_search_and_stream_never_cross_domains"],
    "N-S15": ["test_authority_operations.UniformDenial.test_unknown_domain",
              "test_authority_operations.UniformDenial.test_existing_domain_without_grant"],
    "N-S17(capture/manual part)": ["test_authority_operations.Idempotency.test_authority_is_rechecked_before_replay_or_conflict",
                                   "test_authority_operations.UniformDenial.test_revoked_grant"],
    # EP §13.1 P02 probes re-run on the real DDL
    "DP-1": ["test_schema_structure.Authority.test_policy_revision_sequence_and_pointer"],
    "PT-1": ["test_schema_structure.RecordsAndPointers.test_pointer_rules",
             "test_schema_structure.RecordsAndPointers.test_revision_rules",
             "test_schema_structure.Immutability.test_immutable_rows"],
    "DC-1": ["test_schema_structure.Evidence.test_evidence_from_other_domain_source",
             "test_schema_dc02.DC02PinNegatives.test_cross_domain_foreign_request_pin"],
    "CM-1": ["test_schema_structure.Authority.test_catalog_membership_sealed",
             "test_schema_structure.RecordsAndPointers.test_kind_must_match_type",
             "test_records_query_cli.CatalogEngineTests.test_identical_definitions_are_reused_and_new_type_versions_coexist"],
    "FE-3": ["test_schema_structure.Evidence.test_basis_predicates",
             "test_schema_structure.Evidence.test_manual_evidence_requires_manual_source"],
    "OR-1": ["test_schema_structure.Operations.test_operation_state_machine",
             "test_schema_structure.Operations.test_receipt_once_and_only_for_open_operation",
             "test_review_regressions.RawSchemaRegressions.test_rel10_no_receipt_for_unknown_or_held_operation"],
    "WD-1": ["test_schema_structure.WriterAdmission.test_retirement_is_terminal",
             "test_schema_structure.WriterAdmission.test_designation_transitions",
             "test_store_lifecycle.LineageRetirement.test_retired_lineage_has_no_reactivation_path"],
    "AK-1": ["test_schema_dc02.DC02ApprovalNegatives.test_ack_set_must_equal_review_codes"],
    # R1 packages §2 tests
    "immutability/FK/uniqueness": ["test_schema_structure.SchemaShape.test_all_tables_strict_and_guarded",
                                   "test_schema_structure.Immutability.test_lifecycle_rows_freeze_other_columns",
                                   "test_review_regressions.RawSchemaRegressions.test_rel01_insert_or_replace_cannot_resurrect_or_rewrite"],
    "second-process write refusal": ["test_store_lifecycle.SingleWriterLock.test_second_process_write_refused_then_admitted_after_close",
                                     "test_faults_co1.ProcessFaultsCO1.test_second_process_holding_store_gives_store_locked_until_killed"],
    "D-02 DEV/real separation": ["test_store_lifecycle.DevRootAndPlacement.test_real_store_refused",
                                 "test_store_lifecycle.DevRootAndPlacement.test_store_outside_dev_root_refused"],
    "exact text": ["test_capture_unicode.ExactText.test_every_case_round_trips_exactly_on_both_transports",
                   "test_capture_unicode.Limits.test_import_is_strict_utf8_and_byte_exact",
                   "test_faults_co1.JournalStoreCO1.test_exact_text_survives_journal_and_replay"],
    "transaction atomicity": ["test_authority_operations.Idempotency.test_failed_commit_leaves_nothing_and_retry_executes",
                              "test_records_query_cli.ManualCreateTests.test_create_is_atomic_under_simulated_disk_full",
                              "test_review_regressions.RawSchemaRegressions.test_rel03_rows_cannot_join_a_committed_transaction"],
    # Ported B-F02 regressions (capture and denial)
    "B-F02 generic denial": ["test_authority_operations.UniformDenial.test_other_domain_objects_indistinguishable_from_missing",
                             "test_records_query_cli.CrossDomainTests.test_reads_of_another_domain_are_indistinguishable_from_missing"],
    "B-F02 strict integers/arguments": ["test_review_regressions.ServiceRegressions.test_untyped_values_and_huge_integers_raise_typed_errors",
                                       "test_obligations_scale.MalformedArguments.test_every_facade_call_types_malformed_arguments"],
    "B-F02 manual validation": ["test_records_query_cli.ManualCreateTests.test_invalid_values_rejected_without_writes",
                                "test_records_query_cli.RevisionTests.test_revise_request_rejections"],
    "B-F02 diagnostics enums": ["test_obligations_scale.MalformedArguments.test_diagnostics_redact_malformed_values_without_raising",
                                "test_review_regressions.ServiceRegressions.test_diagnostic_and_detail_redaction"],
    "M-01..M-03 / V-05/V-06": ["test_obligations_scale.ScaleBaselines.test_m01_m02_m03_baseline",
                               "test_review_regressions.ScaleRegressions.test_hot_path_statements_never_scan_growing_tables",
                               "test_review_regressions.ScaleRegressions.test_deferred_fk_children_are_indexed",
                               "test_review_regressions.ScaleRegressions.test_reprojection_replaces_only_the_previous_rows_of_a_target",
                               "test_review_regressions.ServiceRegressions.test_candidates_beyond_the_scan_cap_are_found"],
}

#: Obligations WP01 I-1 does not exercise, with the reason / owner.
NOT_COVERED = {
    "N-S07..N-S14, N-S16, N-S19": "review, proposal and admission behaviour (WP02/WP03); WP01 provides DDL only",
    "N-S17 (admission part)": "no admission path before WP03 I-1",
    "N-S18": "restore (WP05 I-2)",
    "LN-1, IV-1, RA-1": "decision functions for migration (WP01 I-2), interval identity (WP03) and restore (WP05)",
    "B-F02 manual source binding": "WP01 manual entry creates its own manual source; no caller-supplied source link",
    "B-F02 restore confinement": "WP05",
    "M-01 relations, M-03 admissions": "relations are WP01 I-2; admissions are WP03 (captures/manual creates measured as proxy)",
    "M-01 500k scale": "not run in this checkpoint (see the evidence document for the scales executed)",
}


def _resolve(name: str):
    module, cls, meth = name.rsplit(".", 2)
    mod = importlib.import_module(f"tests.wp01.{module}")
    return getattr(getattr(mod, cls), meth)


class Traceability(unittest.TestCase):
    def test_every_traced_test_exists(self) -> None:
        missing = []
        for obligation, names in OBLIGATIONS.items():
            self.assertTrue(names, obligation)
            for name in names:
                try:
                    fn = _resolve(name)
                except (ImportError, AttributeError):
                    missing.append(f"{obligation}: {name}")
                    continue
                self.assertTrue(callable(fn) and fn.__name__.startswith("test_"), name)
        self.assertEqual(missing, [])

    def test_not_covered_items_are_disjoint_from_covered(self) -> None:
        self.assertFalse(set(NOT_COVERED) & set(OBLIGATIONS))


# ---------------------------------------------------------------------------
# PT-T


class PointerIntegrity(unittest.TestCase):
    def test_pt_t_after_every_service_transaction(self) -> None:
        with synthetic_store("ob-ptt", catalog=True) as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            A, D = kit.actor, kit.domain

            def check(step: str) -> None:
                self.assertEqual(integrity.pointer_mismatches(conn), {}, step)
                self.assertTrue(f.verify(actor=owner_of(f))["ok"], step)

            check("genesis+catalog")
            sid = f.capture_source(kit.capture_request("ob-ptt-c1"))["receipt"]["source_id"]
            check("capture")
            f.correct_capture({"operation_id": "ob-ptt-cc", "actor": A, "domain_id": D, "source_id": sid,
                               "base_revision": 1, "reason": "synthetic",
                               "original": {"encoding": "UTF-8", "language": "zh-Hans+en", "normalization": "none",
                                            "text": SYNTHETIC_TEXT + "（更正）"}})
            check("correction")
            rec = f.create_record({"operation_id": "ob-ptt-r1", "actor": A, "domain_id": D,
                                   "catalog_version": CATALOG_VERSION, "type": "specimen",
                                   "label": "Synthetic film", "attributes": {"material": "Ga2O3"}})["receipt"]
            check("create")
            for rev in (1, 2):
                f.revise_record({"operation_id": f"ob-ptt-v{rev}", "actor": A, "domain_id": D,
                                 "record_id": rec["record_id"], "base_revision": rev, "reason": "synthetic",
                                 "label": f"Synthetic film r{rev + 1}", "attributes": {"material": "Ga2O3"}})
                check(f"revise {rev}")
            f.revise_policy({"operation_id": "ob-ptt-p", "actor": A, "domain_id": D, "offline_rule": "durable_local"})
            check("policy")
            f.create_domain({"operation_id": "ob-ptt-d", "actor": A, "domain_id": D, "label": "Synthetic Second"})
            check("domain")
            f.refresh_projection(actor=owner_of(f))
            check("projection")
            kit.reopen()
            self.assertEqual((kit.facade.status(actor=owner_of(kit.facade))["mode"], integrity.pointer_mismatches(session(kit.facade.store).conn)),
                             ("writable", {}))


# ---------------------------------------------------------------------------
# B-F02 port: malformed arguments


BAD_VALUES = (None, True, 1.5, -1, 2 ** 70, [], {}, ["x"], {"a": "b"}, "", "\ud800", "x" * 5000, b"bytes")


class MalformedArguments(unittest.TestCase):
    def _assert_typed(self, call, label: str) -> None:
        try:
            call()
        except PrimsError:
            return
        except Exception as exc:  # noqa: BLE001 - the point is to catch untyped escapes
            self.fail(f"{label}: untyped {type(exc).__name__} escaped")
        # Accepting a value is not a failure by itself (e.g. limit=-1 is never accepted, but a long label may be);
        # only writes are checked by the caller.

    def test_every_facade_call_types_malformed_arguments(self) -> None:
        with synthetic_store("ob-bad", catalog=True) as kit:
            f, conn = kit.facade, session(kit.facade.store).conn
            A, D = kit.actor, kit.domain
            sid = f.capture_source(kit.capture_request("ob-bad-src"))["receipt"]["source_id"]
            rec = f.create_record({"operation_id": "ob-bad-rec", "actor": A, "domain_id": D,
                                   "catalog_version": CATALOG_VERSION, "type": "specimen", "label": "Synthetic",
                                   "attributes": {"material": "Ga2O3"}})["receipt"]["record_id"]
            reads = {
                "get_source": (f.get_source, dict(actor=A, domain_id=D, source_id=sid, revision=1)),
                "list_stream": (f.list_stream, dict(actor=A, domain_id=D, after_seq=0, limit=10)),
                "search_sources": (f.search_sources, dict(actor=A, domain_id=D, query="氧化镓", limit=10)),
                "get_record": (f.get_record, dict(actor=A, domain_id=D, record_id=rec, revision=1)),
                "list_revisions": (f.list_revisions, dict(actor=A, domain_id=D, record_id=rec)),
                "find_candidates": (f.find_candidates, dict(actor=A, domain_id=D, mention="Synthetic", limit=10)),
                "get_operation": (f.get_operation, dict(actor=A, domain_id=D, kind="capture", operation_id="ob-bad-src")),
                "get_catalog": (f.get_catalog, dict(actor=A, domain_id=D, catalog_version=CATALOG_VERSION)),
            }
            writes = {
                "capture_source": (f.capture_source, kit.capture_request("ob-bad-w-cap")),
                "correct_capture": (f.correct_capture, {
                    "operation_id": "ob-bad-w-cor", "actor": A, "domain_id": D, "source_id": sid, "base_revision": 1,
                    "reason": "synthetic", "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                                                        "text": "synthetic"}}),
                "create_record": (f.create_record, {"operation_id": "ob-bad-w-rec", "actor": A, "domain_id": D,
                                                    "catalog_version": CATALOG_VERSION, "type": "specimen",
                                                    "label": "Synthetic", "attributes": {"material": "Ga2O3"}}),
                "revise_record": (f.revise_record, {"operation_id": "ob-bad-w-rev", "actor": A, "domain_id": D,
                                                    "record_id": rec, "base_revision": 1, "reason": "synthetic",
                                                    "label": "Synthetic r2", "attributes": {"material": "Ga2O3"}}),
                "create_actor": (f.create_actor, {"operation_id": "ob-bad-w-act", "actor": A, "domain_id": D,
                                                  "actor_kind": "person", "display_label": "Synthetic"}),
                "create_domain": (f.create_domain, {"operation_id": "ob-bad-w-dom", "actor": A, "domain_id": D,
                                                    "label": "Synthetic Bad Sweep"}),
                "issue_grant": (f.issue_grant, {"operation_id": "ob-bad-w-gi", "actor": A, "domain_id": D,
                                                "grantee": A, "capability": "read"}),
                "revoke_grant": (f.revoke_grant, {"operation_id": "ob-bad-w-gr", "actor": A, "domain_id": D,
                                                  "grantee": A, "capability": "search"}),
                "revise_policy": (f.revise_policy, {"operation_id": "ob-bad-w-pol", "actor": A, "domain_id": D,
                                                    "offline_rule": "durable_local"}),
            }
            before = integrity_counts(conn)
            for name, (fn, kwargs) in reads.items():
                for key in kwargs:
                    for bad in BAD_VALUES:
                        with self.subTest(call=name, arg=key, value=repr(bad)[:24]):
                            self._assert_typed(lambda: fn(**dict(kwargs, **{key: bad})), f"{name}.{key}")
            for name, (fn, request) in writes.items():
                for bad in BAD_VALUES:
                    with self.subTest(call=name, arg="$request", value=repr(bad)[:24]):
                        self._assert_typed(lambda: fn(bad), f"{name}($)")
                for key in request:
                    for bad in BAD_VALUES:
                        with self.subTest(call=name, arg=key, value=repr(bad)[:24]):
                            self._assert_typed(lambda: fn(dict(request, **{key: bad})), f"{name}.{key}")
            for bad in BAD_VALUES:
                with self.subTest(call="capture_source_bytes", value=repr(bad)[:24]):
                    self._assert_typed(lambda: f.capture_source_bytes(bad), "capture_source_bytes")
                with self.subTest(call="import_source", value=repr(bad)[:24]):
                    self._assert_typed(lambda: f.import_source(bad, operation_id="ob-bad-imp", actor=A, domain_id=D,
                                                               captured_at="2026-12-11T09:30:00+09:00", language="en"),
                                       "import_source")
            # No malformed call left a transaction open, and the sweep wrote only what valid-looking values allow:
            # authoritative content tables never gained a row from a refused call.
            self.assertFalse(conn.in_transaction)
            after = integrity_counts(conn)
            self.assertEqual({k: v for k, v in after.items() if k in ("source_capture", "record")},
                             {k: v for k, v in before.items() if k in ("source_capture", "record")}
                             | _accepted_rows(after, before))
            self.assertEqual(integrity.pointer_mismatches(conn), {})

    def test_diagnostics_redact_malformed_values_without_raising(self) -> None:
        weird = {"outcome": ["committed"], "component": {"a": 1}, "elapsed_us": 2 ** 80, "count": True,
                 "replay": "yes", "txn": None, 5: "numeric key", "code": "src_" + "b" * 32, "stage": "C:\\x",
                 "command": "record-create", "event": "cli_command"}
        out = diagnostics.sanitize(weird)
        self.assertEqual((out["command"], out["event"]), ("record-create", "cli_command"))
        for key in ("outcome", "component", "elapsed_us", "count", "replay", "code", "stage"):
            self.assertEqual(out[key], diagnostics.REDACTED, key)
        self.assertEqual(out["dropped_fields"], 1)
        sink = []
        diag = diagnostics.Diagnostics()
        diag.configure(sink.append)
        diag.event("cli", "cli_command", **{k: v for k, v in weird.items()
                                             if isinstance(k, str) and k not in ("component", "event")})
        self.assertEqual(len(sink), 1)
        self.assertNotIn("src_", sink[0])


def integrity_counts(conn: sqlite3.Connection) -> dict:
    return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("source_capture", "record", "record_revision", "operation", "receipt", "commit_log")}


def _accepted_rows(after: dict, before: dict) -> dict:
    # A sweep value can be valid (e.g. a 5000-character label is accepted) and then legitimately writes; such
    # writes appear as receipts too. Only content written without a receipt would be a defect: compare by receipts.
    grown = after["receipt"] - before["receipt"]
    return {k: before[k] + min(after[k] - before[k], grown) for k in ("source_capture", "record")}


# ---------------------------------------------------------------------------
# M-01..M-03 baselines (V-05/V-06 harness)


def _timed(fn, repeat: int = 5) -> dict:
    samples = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1e3)
    return {"median_ms": round(statistics.median(samples), 3), "max_ms": round(max(samples), 3), "n": repeat}


def _file_sizes(store_dir: Path) -> dict:
    out = {}
    for suffix in ("", "-wal", "-shm"):
        p = store_dir / f"prims-store.sqlite3{suffix}"
        out["db" + (suffix or "")] = p.stat().st_size if p.exists() else 0
    return out


class ScaleBaselines(unittest.TestCase):
    """Measurements only. Default scale is a smoke run; set PRIMS_SCALE_RECORDS for a baseline."""

    def test_m01_m02_m03_baseline(self) -> None:
        n = int(os.environ.get("PRIMS_SCALE_RECORDS", "200"))
        report = {"scale_records": n, "scale_sources": n, "python": ".".join(map(str, os.sys.version_info[:3])),
                  "sqlite": sqlite3.sqlite_version, "method": "in-process facade calls, synthetic corpus, "
                  "synchronous=FULL WAL, one transaction per operation", "not_run": sorted(NOT_COVERED)}
        with synthetic_store("ob-scale", catalog=True) as kit:
            f = kit.facade
            A, D = kit.actor, kit.domain
            sizes0 = _file_sizes(kit.store_dir)
            # Seed: n captures with planted CJK/technical tokens (M-02 ground truth), n records (M-01).
            planted = {"氧化镓": set(), "β-Ga2O3": set(), "PL-325nm": set(), "退火": set()}
            t0 = time.perf_counter()
            for i in range(n):
                token = list(planted)[i % len(planted)] if i % 7 == 0 else None
                text = f"synthetic note {i} 样品{i % 97} measurement {i % 13}" + (f" {token} " if token else "")
                sid = f.capture_source(kit.capture_request(f"sc-c-{i}", text=text))["receipt"]["source_id"]
                if token:
                    planted[token].add(sid)
            t_cap = time.perf_counter() - t0
            sizes_cap = _file_sizes(kit.store_dir)
            t0 = time.perf_counter()
            for i in range(n):
                f.create_record({"operation_id": f"sc-r-{i}", "actor": A, "domain_id": D,
                                 "catalog_version": CATALOG_VERSION, "type": "specimen",
                                 "label": f"Synthetic specimen {i:06d}", "attributes": {"material": "Ga2O3"},
                                 "aliases": [f"SYN-{i:06d}"]})
            t_rec = time.perf_counter() - t0
            sizes_rec = _file_sizes(kit.store_dir)
            page_count_before = session(f.store).conn.execute("PRAGMA page_count").fetchone()[0]
            t0 = time.perf_counter()
            while f.refresh_projection(actor=owner_of(f))["indexed"]:
                pass
            t_proj = time.perf_counter() - t0
            page_size = session(f.store).conn.execute("PRAGMA page_size").fetchone()[0]
            fts_pages = session(f.store).conn.execute("PRAGMA page_count").fetchone()[0] - page_count_before
            report["seed"] = {
                "capture_ops_per_s": round(n / t_cap, 1), "record_ops_per_s": round(n / t_rec, 1),
                "projection_s": round(t_proj, 3)}
            # M-03 proxy: growth per 1k operations (admissions are WP03).
            per_k = 1000.0 / max(n, 1)
            report["m03_growth_per_1k_ops_bytes"] = {
                "captures_db_plus_wal": round((sizes_cap["db"] + sizes_cap["db-wal"]
                                               - sizes0["db"] - sizes0["db-wal"]) * per_k),
                "records_db_plus_wal": round((sizes_rec["db"] + sizes_rec["db-wal"]
                                              - sizes_cap["db"] - sizes_cap["db-wal"]) * per_k),
                "wal_bytes_after_seed": sizes_rec["db-wal"]}
            mid = f"Synthetic specimen {n // 2:06d}"

            def m01():
                return {
                    "candidate_exact_alias": _timed(lambda: f.find_candidates(actor=A, domain_id=D,
                                                                              mention=f"SYN-{n // 2:06d}")),
                    "candidate_substring": _timed(lambda: f.find_candidates(actor=A, domain_id=D, mention=mid[-9:])),
                    "candidate_unresolved": _timed(lambda: f.find_candidates(actor=A, domain_id=D,
                                                                             mention="no such synthetic thing")),
                    "stream_first_page": _timed(lambda: f.list_stream(actor=A, domain_id=D, limit=50)),
                    "stream_deep_page": _timed(lambda: f.list_stream(actor=A, domain_id=D,
                                                                     after_seq=max(1, n - 60), limit=50)),
                    "get_record": _timed(lambda: f.get_record(actor=A, domain_id=D,
                                                              record_id=f.find_candidates(
                                                                  actor=A, domain_id=D,
                                                                  mention=f"SYN-{n // 2:06d}")["items"][0]["object_id"]))}
            kit.reopen()
            f = kit.facade
            report["m01_cold"] = m01()   # first calls after reopen (OS cache may still be warm; noted)
            report["m01_warm"] = m01()
            # M-02: recall on planted tokens; FTS index size; sub-3-character fallback cost.
            recall = {}
            for token, expected in planted.items():
                got = set()
                after = None
                res = f.search_sources(actor=A, domain_id=D, query=token, limit=100)
                got |= {i["source_id"] for i in res["items"]}
                recall[token] = {"expected": len(expected), "found": len(got & expected), "mode": res["mode"],
                                 "truncated": res["truncated"]}
                del after
            report["m02"] = {
                "recall": recall, "fts_pages_added": fts_pages, "fts_bytes_added": fts_pages * page_size,
                "fts_query_3plus": _timed(lambda: f.search_sources(actor=A, domain_id=D, query="氧化镓")),
                "fallback_query_2": _timed(lambda: f.search_sources(actor=A, domain_id=D, query="退火")),
                "fallback_scan_capped": f.search_sources(actor=A, domain_id=D, query="退火").get("scan_capped")}
            # Checkpoint behaviour: WAL size before/after close.
            wal_open = _file_sizes(kit.store_dir)["db-wal"]
            f.close()
            report["m03_checkpoint"] = {"wal_bytes_open": wal_open,
                                        "wal_bytes_after_close": _file_sizes(kit.store_dir)["db-wal"],
                                        "db_bytes_after_close": _file_sizes(kit.store_dir)["db"]}
            kit.facade = PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
            for token, r in recall.items():  # correctness, not performance: planted tokens are all found
                if not r["truncated"]:
                    self.assertEqual(r["found"], r["expected"], token)
        out_dir = Path(os.environ["PRIMS_LAB_ROOT"]) / "measurements"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"m01-m03-n{n}.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
        if os.environ.get("PRIMS_SCALE_RECORDS"):
            print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
