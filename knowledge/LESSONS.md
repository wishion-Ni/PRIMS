# Development lessons & precautions

No implementation trials have occurred in PRIMS yet. Initial design precautions (not observed PRIMS failures):
- K-001: Do not sync a live SQLite database through a cloud folder; evaluate consistent backup snapshots and test restoration. Scope: storage, database, deployment.
- K-002: Treat deduplication of bytes separately from experimental identity and authorization. Never infer deletion permission from matching hashes. Scope: storage, data model.
- K-003: Context and evidence must be version-bound; do not recycle a long summary as authority. Scope: governance, handoff.
- K-004: Repeated small revisions can delay usable delivery. Apply P0/P1 blocking criteria and move nonblocking work to backlog. Scope: all development.

For new verified lessons use: ID; observation; evidence/commit; root cause; rule; applicability; enforcement/test; status. Do not label conjecture as proven. Add only reusable lessons, not repetitive task summaries.
