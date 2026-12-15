# Evidence - R1-I02-A02 early AI proposal parsing and validation

> **Superseded in part by RP01.** This file records the reviewed candidate `a9693b6` (240 tests). The bounded repair R1-I02-A02-RP01 changed behavior and counts; see `EVIDENCE_R1-I02-A02-RP01.md`. Statements below about group/envelope classification, evidence coverage, `pending`, clock trust and context shape describe the reviewed candidate, not the repaired code.

Implementer claims and implementer-run checks only. Nothing here is independent verification, acceptance,
a frozen-interface claim, or full WP02 acceptance. Review verdict: **not yet reviewed**.

## 1. Identity

| Item | Value |
|---|---|
| Claim / task | R1-I02-A02 (replaces R1-I02-A01), task R1-I02, owner Claude Intelligence, `reserved_authorized` |
| Branch | `task/R1-I02-A02-early-intelligence` |
| Baseline (ancestor) | `9430790fd8232ded9b7a2646d14ba6e99d6b9c51` |
| Authoritative main at start | `1138c8f581680ff02bd8cbdce5b67c0d799f3cb1` (not merged; baseline is its ancestor, main..baseline differs only in the claim file) |
| Exact result commit | The commit that adds this file; its hash cannot be embedded in itself and is reported with the push (`git rev-parse` of the branch tip). |
| Not merged / not used | current main; the unfrozen Foundation candidate `95827164` (BD02 redesign); WP04 early definitions candidate `3c5b07c` |
| Accepted plan SHA note | The task text wrote `402cc5b933bae3e9b18356e88a51f3c4ee0e0f94e8`, which is not a valid git object name. The accepted plan commit is `402cc5b933bae3e9b18356e88a51f3c4ee0f94e8` (confirmed by `git rev-parse`, `development/R1_ENGINEERING_ACCEPTANCE.md` and DS-10 section 14). |
| Spec pinned | `architecture/DS10_R1_MINIMUM_CONTRACT.md`, blob `e6ccc80f78eef1e3078f402d4efaf1d2a6980d01` (recorded in `product/fixtures/ai/ds10/MANIFEST.json`) |

## 2. Scope delivered

Changed paths are only `product/prims/ai/**`, `product/tests/wp02/**`, `product/fixtures/ai/**` (43 new files; nothing
modified or deleted; no `prims/core`, `catalog/engine.py`, `store`, `service/request.py`, other WP, architecture,
governance, registry or claim file touched).

- Strict V1 response parsing with distinct raw / parsed / validated stages (`wire.py`, `pipeline.py`).
- Envelope and grouped-proposal validation (`envelope.py`, `groups.py`).
- PIN-01 base revision-set encoding, V1-P13 / V1-N29 (`revision_set.py`).
- Pure context construction with DC-01/CK-2 clock trust (`context.py`).
- Pure diagnostic classification over the existing namespaces only (`codes.py`).
- DI ports to the shared digest and catalog validator (`ports.py`).
- Standard-library tests, synthetic fixtures, vector matrix, integration contract.

No second canonical serializer or digest profile exists. The only local hashes are raw SHA-256 of source text and of
transport bytes (DS-10 section 3.2: not canonical object digests).

## 3. Commands and results (implementer-run)

Environment: Windows 11, uv-managed CPython 3.12.16, standard library only, `PYTHONUTF8=1`. No installs, no network
use by tests, no provider calls, no real data, no spend.

| Command | Result |
|---|---|
| `uv run --no-project --python 3.12 python product/tests/wp02/run_tests.py` | **Ran 240 tests, OK** (about 0.6 s) |
| `uv run --no-project --python 3.12 python -m unittest discover -s tests` (governance) | **Ran 55 tests, OK** (baseline was 55) |
| `uv run --no-project --python 3.12 python scripts/context.py validate` | OK: 30 requirements, 12 decisions, 19 tasks (structural only) |
| `uv run --no-project --python 3.12 python scripts/context.py check R1-I02` | no holds (authorization "not assessed" - the tool grants nothing) |

WP02 tests by module: spec_fixtures 15, response_parse 28, envelope 38, groups 75, context_builder 24,
revision_set 21, classification 24, purity 8, vector_matrix 7 = 240. No test is skipped in the full checkout; three
live spec-sync tests read the DS-10 spec and skip only if it is absent.

**Mutation probe (implementer-run, not independent evidence):** 10 targeted mutations across `wire`, `groups`,
`envelope`, `revision_set`, `context` and `pipeline` were applied to a scratch copy; the suite failed on all 10 (10/10
killed). The probe is a sanity check on test sensitivity, not a coverage proof.

## 4. Vector coverage

44 DS-10 section 10 vectors (P01-P13, N01-N29 incl. N03a/N03b/N23b), classified in
`product/tests/wp02/VECTOR_TRACEABILITY.md` (generated from `product/fixtures/ai/vector_matrix.json`; a test checks
completeness against the spec table, existence of every cited test, and sync of the markdown):

- **executed_pure: 9** - P13, N01, N02, N10, N22, N23, N23b, N26, N29.
- **partial: 19** - P03, P04, P08, P09, P11, P12, N03a, N03b, N06, N07, N08, N09, N12, N15, N20, N24, N25, N27, N28.
- **deferred: 16** - P01, P02, P05, P06, P07, P10, N04, N05, N11, N13, N14, N16, N17, N18, N19, N21.

"executed_pure" means the part of the vector that is a WP02 pure-validation obligation was executed; it does not
mean the whole end-to-end vector was exercised (see not_covered per entry).

Digest recomputation: with the labeled double every accepted DS-10 value for the objects WP02 touches matched -
section 3.4 vectors, section 3.5 source/catalog/context/authority/payload/g1/g2 values (7 of 11 rows), the V1-P13
catalog/context/authority/payload/group/approval/admission digests and both V1-N29 reference digests.
Capture-request, approval, admission-operation and receipt rows of section 3.5 are not WP02 objects.

## 5. Limitations (read before relying on any result)

1. **Test doubles.** `DoubleDigest` and `DoubleCatalogValidator` (`wp02_support/doubles.py`, labeled "TEST DOUBLE -
   NOT THE WP01 ENGINE") stand in for WP01. Their agreement with DS-10 shows the spec vectors are reproducible; it
   says nothing about the real engine.
2. **Test-profile catalog.** `fixtures/ai/test_profiles/cf02_reconstructed_catalog.json` is reconstructed from the
   DS-10 section 2.7 tables for the CF-02 checks. It is a labeled test profile, not an accepted catalog; slot rules
   in the double come from it.
3. **Spec-extracted fixtures.** `fixtures/ai/ds10/*.json` are verbatim blocks from the DS-10 spec (line ranges and
   blob recorded in `MANIFEST.json`), so they inherit any spec defect.
4. **Interpretations I-01..I-12** (INTEGRATION_CONTRACT.md section 3) are WP02 readings where DS-10 is silent,
   notably response-fault ranking, count-limit classification, and omission of `captured_at` for untrusted clocks.
5. **Not decided in the pure layer:** actual-use overlap/conflict (P08, P10, N16-N19), `GROUP_SCOPE`, authority,
   cross-request duplicates, authoritative group identity mapping.
6. `retryable` / `user_action` classification values are WP02 interpretations; the DS-12 section 4.4 object shape is
   not implemented.
7. Mutation probe and all counts above are implementer-run on one environment (Windows, CPython 3.12.16).

## 6. Deferred obligations and interface dependencies

Deferred (explicitly out of scope): T-REQ / T-DISPATCH / T-INGEST persistence, request and attempt service methods,
held-response storage, route registry/secrets, HTTPS or any provider transport, manual bridge file effects, DPAPI,
actual authority decisions, WP03 review/admission, RV-04, I-2, GUI.

Dependencies and requests: `INTEGRATION_CONTRACT.md` sections 2, 4 (CR-01..CR-10) and 5. Key ones: shared
`DigestPort`, catalog reference-slot / logical-navigation declarations, capture-clock profile mapping, shared error
aliasing, `captured_at` omission-vs-null decision, actual-use semantics, authoritative group identity.

## 7. Publication boundary

Scanned the 43 new files for local paths, user names, e-mail addresses, credential-like strings and quota
telemetry: none present (the words "secret"/"password"/"bearer" occur only in the purity test's forbidden-word list,
in a canary string `CANARY_SECRET_a9f3` used to prove non-disclosure, and in "deferred" prose). All fixtures are
synthetic or verbatim public spec examples. No `__pycache__` or generated binaries are included. No real research
data, provider call, credential or expenditure was involved.

## 8. Separation of claims

| Implementer claim | Independently verified |
|---|---|
| 240 WP02 + 55 governance tests pass; matrix and contract as described | **No** - awaiting independent WP02 early-logic review |
| Pure modules obey the DS-10 text as interpreted (I-01..I-12) | **No** |
| Digest values reproduced | **No**, double only; not against WP01 |
