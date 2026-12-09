# DS-01 — Project scope and staged delivery (proposal A01)

Status: proposed, for owner review. DS-00 governance accepted; this document does not accept product ADRs or authorize production code. Baseline: 0e3c50a6c60a5db9ec27775f2957c3285698d744.

## Mission and boundaries
PRIMS is a personal, local-first research information and provenance workspace, not a new instrument controller, scientific computation engine, institutional archive, or general-purpose cloud drive. Its long-term asset is the durable connection between scientific objects, events, evidence and file locations. A user may change devices, institutions, clients and AI providers without losing authorized records. Use existing specialist applications (Zotero, plotting/image tools, office/LaTeX, simulation/HPC, Git and approved storage/sync) for their native functions. Integrate by reference, import/export and narrowly scoped adapters. No requirement for new hardware or paid services to start.

Three logical layers (not three services): Core = object identity, relations, provenance, storage locations, permissions, search, export and recovery; Workspace = rapid capture, domain views and templates; Intelligence = optional permission-checked retrieval, context export and proposals. Desktop/web technology and physical schema remain DS-02/09/12 decisions.

## Staged product scope — targets, not commitments
R0 capture bridge (before coding, optional): authorized ordinary notes and attachments with date/source, provisional record ID, sample/instrument/project links, original filename/path. Import later; no requirement to move originals or wait for PRIMS. Not a production software release.
R1 first usable release: local single primary writer; quick inbox and structured records; project/material/sample and sample history; experiment and instrument sessions, adjustment/configuration snapshots, calibration evidence; external file references, normalized display names, dataset grouping, raw/processed lineage, search by project/material/sample/method; basic paper/figure/evidence record and lookup; detect exact duplicate bytes where readable without automatic deletion; explicit unavailable remote-file state; consistent backup of authorized records and managed attachments, verified restore and open export. Basic generic record types may support calculations/literature before specialized workflows. All R1 core record creation/edit/search, paper organization and restore must work disconnected. No dedicated remote service or AI. Capture workflow should not require full metadata at entry; unresolved fields visible for later curation.
R2 daily research coverage: extend analysis and publication evidence/versions, computational run provenance, collaborator/contribution and output records, Zotero reference links, file inventory and incremental legacy triage, per-node cache/pinning and independent backup operations; controlled multi-device access and authorized manual export. Add read-only AI retrieval/context package with explicit disclosure review when ready. Use R1 feedback to order increments. No forced migration, no automatic cross-domain copy or online publication.
R3 extended platform: selectively add automated adapters (storage/HPC/Zotero), multi-device sync with conflict handling, portable authorized migration, local/remote AI interfaces, richer knowledge relations, website/profile update assistance. Advanced optical topology editing, native mobile client, virtual filesystem, multi-writer offline merge and graph reasoning only if demonstrated value; not initial release blockers. All deferred user requirements remain tracked.

## Requirement coverage (earliest usable increment; safety and governance apply throughout)
- R1: REQ-CORE-001/002/003/004 (basic authorized portability and restore), REQ-DATA-001/002/003/004/005, REQ-ELN-001/002, REQ-INS-001, REQ-PUB-001 (basic paper/evidence organization).
- R2: REQ-DATA-006, REQ-COMP-001, REQ-PUB-002 (basic contribution/output/version record; publication updates later), REQ-LIT-001, REQ-AI-001 (authorized read-only first).
- R3: REQ-KB-001; remaining advanced features of earlier requirements.
- REQ-DEV-001..007: delivery, owner attention, continuity, bounded iteration, protected resources, progressive context, authorized design-first process apply to every phase. Allocation is not a change to underlying requirements or a claim of satisfaction.

## R1 release gates (design criteria; not executed)
1. On synthetic data register project/material/sample, sample event, instrument configuration and adjustment, experiment and raw dataset, derived analysis and figure/evidence record; retrieve same asset by multiple views without adding a physical copy.
2. Preserve original name/path; show external source unavailable after disconnection; allow local new/edit/search and paper organization; no internet or institution dependency. Verify with actual disconnected test on installed runtime.
3. Test independent authorized domain isolation, path traversal denial, missing files, exact duplicate detection without automatic delete, and no unapproved export/upload. A public code checkout has no real data.
4. Generate consistent backup of metadata and managed attachments, including relationships and location manifests; restore into clean separate directory, compare records, relations and file hashes. Explicitly distinguish externally referenced uncached bytes (not backed up) and unavailable originals.
5. Export open structured records and associated permitted files; recover without original institution/AI service; verify IDs/relationships survive. Test software upgrade on fixture and preserve rollback/recovery path.
6. Complete real-use approval for relevant data domain before storing actual scientific information. User validates basic capture and retrieval usability. Any P0/P1 blocker prevents affected release; P2/P3 recorded and deferred.

## Execution and scope limits
Release by vertical workflow, not completion of every domain module. No calendar commitment until architecture/old-code assessment and thin-slice test. Prefer a small safe R1 over an elaborate platform; avoid spending scarce coding capacity on design polish. The existing design tasks DS-02 (identity, events, relationships), DS-03 (locations, references, storage), DS-04/05 (sample/experiment/instrument), DS-06/07/08 (compute/papers/literature), DS-09 (interaction incl. rapid mobile capture), DS-10 (AI), DS-11 (governance/backup/sync), DS-12 (technical choices and execution) refine contracts and tests without silently expanding release scope. DS-02 proceeds only after DS-01 acceptance.

## Owner decisions requested
- Accept mission and non-goals; keep existing research tools rather than replacing them.
- Accept R1 as the first real-use scope including minimal paper/evidence organization; R2/R3 features remain obligations or candidates per requirements, not dropped.
- Accept single-primary-writer initial operation, external sources referenced by default, no mandatory NAS/server/cloud AI. These deployment choices are proposed; detailed storage/sync rules remain subject to DS-03/11.
- Confirm that rapid capture, including field photos/notes when authorized, is a first-class workflow; desktop vs mobile/browser implementation remains open.

## Unresolved (not blockers for discussion)
Actual data sizes, old code reuse, institutional permissions, personal backup targets, hardware, device availability, client platform, schema and exact time-to-release remain to be verified. No private infrastructure details in public repository. ADR-0001–0011 remain candidates pending their own review; ADR-0012 accepted. No production software built or tests executed for this document.
