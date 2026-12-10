# Development lessons & precautions

No implementation trials have occurred in PRIMS yet. Initial design precautions (not observed PRIMS failures):
- K-001: Do not sync a live SQLite database through a cloud folder; evaluate consistent backup snapshots and test restoration. Scope: storage, database, deployment.
- K-002: Treat deduplication of bytes separately from experimental identity and authorization. Never infer deletion permission from matching hashes. Scope: storage, data model.
- K-003: Context and evidence must be version-bound; do not recycle a long summary as authority. Scope: governance, handoff.
- K-004: Repeated small revisions can delay usable delivery. Apply P0/P1 blocking criteria and move nonblocking work to backlog. Scope: all development.

For new verified lessons use: ID; observation; evidence/commit; root cause; rule; applicability; enforcement/test; status. Do not label conjecture as proven. Add only reusable lessons, not repetitive task summaries.

## Verified environment experience
- K-005: Windows may resolve `python` to a Microsoft Store alias even when the repository is ready. Observation: owner-reported setup and validation at 7e3aec9d1a64ef1a16e293647310ec182624c388. Rule: if bare Python is unavailable, use installed uv-managed Python; `uv python install 3.12` (network required for initial download), then `uv run --offline --no-project --python 3.12 python scripts/context.py validate` and `uv run --offline --no-project --python 3.12 python -m unittest discover -s tests -v`. No global PATH change is required for these uv commands. Evidence: 9/9 tests passed on Windows, working tree clean. Scope: developer onboarding. Status: owner-reported verified; not a production runtime decision.

## Owner-reported prior-project experience
- K-006: Excessive self-imposed authorization layers can obstruct routine development. Observation: owner-reported experience in a prior software project, not independently verified PRIMS failure. Rule: preauthorize scoped routine development in isolated synthetic environments, separate real-data authority, keep simple owner-first policy, test and progressively tighten; provide diagnostic and recovery path. Scope: DS-11/12, developer workflow and adapter admission. Evidence: I09 and DS02_VERSION_AUTHORITY.md §10; implementation and negative tests pending. Status: owner-reported lesson / proposed enforcement.

- K-007: Round 1 audit found global dependency validation conflated historical acceptance with current readiness, and task source fingerprints/claim checks were incomplete. Rule: preserve historical acceptance, diagnose independently, gate affected work only, allow scoped repair; dynamic registry tests rather than fixed counts. Evidence: architecture/AUDIT_ROUND_01_INTERNAL.md; remediation and actual test evidence tracked separately. Scope: governance and helper, not a production permission claim.

  K-007 verification update: exact helper/test blobs at a3e56d3ac31176fdb0fd1e3913436f25eb8729dc ran 28/28 isolated Python regression tests; actual full-checkout smoke pending. See AUDIT_ROUND_01_REMEDIATION.md. Confirmed tool regression evidence, not production application verification.
