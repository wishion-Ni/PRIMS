# DS-03.2 — File identity, revision, location and compound manifest
Candidate A01, 2026-12-10, follows owner-supported DS-03.1/1A. Input 6360f6e143f851ae016c34ad929ec9d2700f6db9; logical contract for review, not physical tables or ADR acceptance. Apply accepted DS-02 logical scope and existing gates. No actual data access or software implementation.

## 1. Orthogonal objects and relations
| Concept | Minimum logical information | Invariant |
|---|---|---|
| Artifact | opaque stable ID, domain, kind (single/compound/opaque), creation/admission provenance | independent of name/path/bytes; identity continuity evidence required |
| ArtifactRevision | ID, artifact ID, predecessor(s) if known, provenance, byte/manifest evidence, native format if known, time precision, verification status | admitted pinned revision immutable as a claim; correction supersedes, not retargets; may be unavailable |
| ContentEvidence | algorithm/version, digest, byte count, subject (single bytes or canonical manifest), observation time/method, coverage | equality evidence is not scientific identity, authorship, permission or independent custody |
| StorageRoot | stable root ID, domain, root type, authorized scope/policy reference | abstract root distinct from local path, provider and device |
| RootBinding | root ID, node/volume/provider evidence, actual path, validity/verification, allowed operation context | root can rebind on new device; no blind substitution; bindings may be stale |
| FileLocation | locator ID, root ID, native relative path or supported opaque provider locator, original observed name/path, namespace semantics, observation history | path can host different versions/assets over time; preserve original spelling, normalized keys only for scoped lookup/collision detection |
| ReplicaAssertion | artifact revision, location, observed version evidence, custody role, time/source/status | only a confirmed version match is a replica; historical observation not live guarantee; hardlink aliases not independent copies |
| WorkingBinding | artifact or workspace, chosen mutable location, context, last observed state, optional base revision | navigation preference, not authoritative latest version; competing working branches possible |
| DatasetRevision/member | DS-02 dataset ID/revision, member role, exact artifact revision or explicit unresolved/live locator, selection, coverage | frozen members immutable; no dynamic query disguised as pinned cohort |
| CompoundManifest | versioned member entries/roles/native relative names, per-member expected or verified evidence, external dependencies, completeness and observation interval | directory name or listing digest is not payload verification; no invented missing files |
| Observation / resolution | observed path/OS facts/digest scope, time, scan coverage, candidates, decision/source/uncertainty | observation does not itself admit identity; automatic resolution only for explicit conservative rule |
These are logical concepts, not table mandates; compact physical projection and indexes in DS-12. Relations: artifact 1:n revisions; revision n:m observed locations via qualified replica assertions; root 1:n bindings and locators; dataset revisions n:m artifact revisions with roles/selections. Compound manifest may describe children without creating standalone scientific identities for every chunk; promote member when needed with stable reference and evidence. Domain filters apply before discovery/lookup/dedup. Backup obligation and independent recovery evidence not inferred from replica count.

## 2. State axes and epistemic boundaries
Separate identity resolution (unresolved/candidate/confirmed/conflict), access (permitted/denied/unknown), availability observation (present/missing-at-scan/offline/unknown/placeholder), content evidence (unobserved/metadata-only/verified/mismatch/unstable), lifecycle (live/closed/checkpointed/superseded as appropriate), retention/custody (external/working/managed/cache/backup obligation) and scientific coverage (unknown/partial/complete relative to stated manifest). Do not persist a single combined state or infer deletion from denied/offline/partial scan. 'Complete' means stated expected scope and evidence, not scientific correctness. Present does not mean correct version; closed does not mean immutable; digest does not mean retained. Distinguish exact recorded expected revision vs confirmed retained snapshot. If evidence cannot establish an exact version, a logical reference may remain useful but cannot masquerade as a pinned exact member; later exact capture is a new admitted revision/evidence, not retroactive fabrication.

## 3. Identity and resolution rules
| Observation | Safe default |
|---|---|
| same path, same metadata | candidate unchanged for ordinary navigation; not proof of bytes or identity |
| same path, new bytes or OS object replaced | flag change; working revision candidate or unknown replacement; never overwrite historical pinned links |
| controlled non-overwriting move, verified source and destination | retain artifact identity and revision, append location and operation evidence |
| external rename with reliable continuous scoped OS object evidence | propose or apply narrowly validated location reconciliation; confirm actual version separately; ambiguous gaps require review |
| external copy with matched digest | content equality candidate; replica only with known origin/authorized identity continuity, otherwise independent artifact possible |
| same OS object via two names | alias candidate; not two failure domains, not dedup authorization |
| file missing or partial enumeration | mark observed absence or coverage gap, no auto-deletion or retarget |
| two known working copies independently edited | distinct revision candidates/branches with common base if proven; no mtime winner or forced merge |
| independently acquired identical bytes | distinct scientific observations/identity; optional scoped storage optimization only |
Evidence ladder: scoped path/name and stat hints -> OS identity with binding/volume and time -> verified content/manifest -> controlled copy/move or explicit source-backed identity decision. No ladder step alone establishes all dimensions. OS identity is platform-scoped and may be reused or unavailable; file size/mtime may be preserved or coarse. Verify actual target/root and rights at use, including aliases/reparse/placeholder; do not infer permission from hash or location. Current navigation can use lightweight evidence when risk permits and show uncertainty; pinned evidence, managed finalization, migration and restore need stronger version evidence. Do not silently open wrong historical version: resolve requested revision to verified authorized replica or report unavailable. External native app behavior after handoff not controlled.
Windows references (consulted 2026-12-10): [FILE_ID_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info) (volume serial plus file identifier scoped to computer); [ReadDirectoryChangesW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-readdirectorychangesw) (finite notification buffer; overflow requires enumeration); [Reparse points](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-points). These establish mechanism constraints, not selected APIs or verified target implementation.

## 4. Manifest and granularity
Separate observed inventory (root/subtree, filters, scan time/interval, coverage, skipped/error/unstable entries) from frozen compound manifest (definition/version, deterministic member ordering/serialization, native relative names, expected entries, verified digest/size per relevant member, external dependencies, roles, explicit unknowns). Manifest digest authenticates the serialized manifest only; actual byte checks separately required. Canonical serialization and digest algorithm selection DS-12; preserve exact original names, encoding and filesystem namespace; detect collisions and unsafe paths, no automatic extraction. A compound snapshot must either use a stable verified snapshot mechanism or record explicit limitations; sequential file reads alone cannot establish common-time consistency of mutable sources. Freeze membership only as stated; late addition creates new manifest/dataset revision. Unknown proprietary container can remain opaque, with whole-file evidence; optional native subobject locator and parser/version when known. Missing external link not assumed embedded. For 10k files permit one user-level grouped registration with paged or external manifest storage, selective member promotion, exact member pins where needed. Index coverage and membership completeness remain distinct. No full numerical payload in metadata store.

## 5. Reconciliation and independent access
R1 minimal authorized enumeration/targeted refresh plus pre-use validation, bounded batching and explicit observation coverage. Optional watcher/journal as hint producer (deduplicate/coalesce, detect overflow, gaps or changed root binding, trigger scoped enumeration; no claim of full history). Reconcile events against current state and evidence, not replay as authoritative mutations. Admission is separate from observation; high-confidence controlled operations update locations by receipt, uncertain external changes go to grouped review. No mandatory startup full scan/hash, cloud hydration, broad filesystem watch or software process monitoring. Root rebinding previews old/new mapping, scope and mismatches, checks real target and sample/required manifest coverage; do not label all bytes verified from sample. Preferred location is contextual and revocable, not a global winner. App-independent index exports permitted stable IDs, native root/relative locators, observed time/coverage, human labels, stale/missing markers, no access credentials or automatic remote fetch. DS-03.3/4 design effect receipts, retention, template and UX; DS-11 owns actual rights, store and recovery.

## 6. Desk cases and unresolved implementation choices
FI01 rename with unchanged verified bytes; identity retained, old locator historical.
FI02 atomic replacement at same path; old pinned content not silently substituted.
FI03 same digest independent acquisition; distinct identities.
FI04 copied project plus divergent edits; two branches, not latest wins.
FI05 drive letter reused by different volume; root verification before lookup.
FI06 hardlink aliases; shared writable bytes, no independent backup.
FI07 journal overflow/PRIMS closed, partial enumeration; scoped rescan, unknown gaps.
FI08 missing external dependency in compound dataset; explicit incomplete, no self-contained claim.
FI09 live directory late members; freeze cohort, new revision, no retrospective changes.
FI10 file changes mid-hash/copy; no stable verified claim absent adequate evidence.
FI11 10k images grouped; no forced manual per-file identity, exact promoted member reference.
FI12 unknown file format; opaque reference and later optional interpretation, not mandatory parser.
FI13 revoked root plus offline catalog; no discovery/export outside current rights; stale index warning and authorized retention/purge.
FI14 migrated/rebound root with partial evidence; verified subset distinguished from unresolved remainder.
FI15 native editor modifies managed history attempt; use explicit working copy, no intentional writable sole retained version; residual external OS risks.
FI16 same name with case/Unicode collisions or redirected path; fail closed for affected use; preserve other permitted workflow.
These are design cases, not executed tests. Map to ST01–12, FL-T01–14, DS02 Q01–90 relevant cases, A4-01/03/05/09/11 and existing gates 1–5. DS-12 must test actual FS/API capabilities, native save patterns, collision and loss cases, metadata scale and hashing I/O separately; thresholds, schema, digest algorithms, observation dedup rules and auto-reconciliation eligibility remain open. No new dependencies or acceptance changes.
