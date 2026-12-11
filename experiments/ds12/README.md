# DS-12-A01 — core vertical prototype (synthetic exploration)

Bounded research prototype for claim DS-12-A01, branch `task/DS-12-A01-exploration`. It is **not**
production code, not an accepted R1 interface or physical schema, and not an ADR-0007 decision. It
uses only invented synthetic data. The fixture "model" is a deterministic local function, **not AI**.
It provides no RV-04, provider, Windows-installer or independent-recovery evidence.

Stack under test: Python 3.12 standard library, bundled SQLite and the native filesystem. It has no
dependencies and makes no network calls. A CLI driver sits over a UI-independent service, and an optional
minimal Tk screen (`ui`) calls that same service.

## Layout
| Path | Role |
|---|---|
| `prims_ds12/store.py` | Store genesis/open, OS writer lock, descriptor/identity (StoreID, StoreInstanceID, lineage, role) |
| `prims_ds12/schema.py` | Exploration DDL (STRICT tables) and the versioned synthetic type/relation catalog |
| `prims_ds12/canonical.py` | Canonical JSON digest; strict, bounded parser for untrusted JSON |
| `prims_ds12/service.py` | Capture, manual entry/correction, candidate lookup, request/ingest, review, admission, query |
| `prims_ds12/proposal.py` | Strict proposal validator (rejected vs held) and the object field rules shared with manual entry |
| `prims_ds12/fixture_model.py` | Deterministic inert proposal fixture (pure function of the bounded context) |
| `prims_ds12/native.py` | Non-copying native file reference inside a narrow path envelope |
| `prims_ds12/recovery.py` | Consistent SQLite backup, verification, isolated restore inspection |
| `prims_ds12/cli.py` | CLI driver and `demo` scenario |
| `prims_ds12/ui_tk.py` | Optional minimal Tk screen (Stream, Review, Records, System tabs); service calls only |
| `fixtures/synthetic_scenario.json` | Invented scenario data |
| `tests/` | unittest suites; all generated files go outside the repository |
| `EVIDENCE.md` | Checkpoint evidence (first slice, hardening, diagnostics, B-F02 defect closure), limitations, open items |

## Run
Locate the managed interpreter: `uv python find 3.12 --managed-python --no-cache`. Then run these
commands from `experiments/ds12/`:

```
<python> -X utf8 -B -m unittest discover -s tests -t tests -v
<python> -X utf8 -B -m prims_ds12 demo --runtime <existing external synthetic directory>
<python> -X utf8 -B -m prims_ds12 --help
<python> -X utf8 -B -m prims_ds12 ui <existing store> --actor <actor> --domain <domain label>
```

Manual attributes on `add-object` are typed explicitly; nothing is inferred from how a value is
spelled. `--text-attr NAME=TEXT` keeps the text literally (`?`, `3` and the empty string stay text),
`--int-attr NAME=INT` takes ASCII decimal digits with an optional leading `-` (at most 16 digits,
within ±2^53), and `--unknown-attr NAME` records the explicit unknown marker. A name given twice is
rejected. The old `--attr name=value` form, which turned `?` into "unknown", was removed.

Diagnostics (optional, exploration): add global options before the command, for example
`<python> -X utf8 -B -m prims_ds12 --log-dir <existing external dir>/logs --log-level DEBUG status <store>`.
`PRIMS_DS12_LOG_DIR` and `PRIMS_DS12_LOG_LEVEL` are environment equivalents, and `demo` defaults to
`<runtime>/logs`. Each process writes its own rotating JSON Lines file (5 MiB × 3). A directory inside
a Git checkout is refused. stdout remains one JSON document. Generated logs never belong in the
repository.

Tests create a fresh directory per test under `$PRIMS_DS12_RUNTIME`, or under the system temp directory
when that variable is unset. Store, backup and restore targets must not already exist. Targets inside
any Git checkout are refused. The prototype never deletes generated directories, so remove synthetic
runs manually when they are no longer needed.

## Mechanisms (exploration choices, not frozen)
- **Capture first.** The raw note is committed with its own `source_id` before any lookup or proposal.
  Identical text always gets a new identity. Capture time keeps the original literal and its offset.
  A literal without an offset is recorded as `unknown`, with no guessed UTC. A correction adds a new
  source revision.
- **Candidate lookup.** A bounded, domain-scoped, escaped `LIKE` substring search over labels and
  aliases. It handles two-character CJK terms such as `硅片` and reports explicit truncation and
  coverage. Matching names never merge identities: same-name specimens both appear, and the fixture
  leaves the mention unresolved.
- **Proposal binding.** A request row records the source revision, catalog version, bounded candidate
  set and base revisions, and the issuing store instance and lineage. Responses match only by exact
  request ID, never by content. Unmatched, duplicate, late or foreign-instance responses are held inert
  (digest and size only).
- **Validation.** The parser enforces a size limit and rejects duplicate keys, NaN/Infinity, unpaired
  surrogates (`\ud800`) and anything that does not re-serialize canonically, as well as excess
  depth or width. Values are typed exactly: bool or float never passes for an integer, the unknown
  marker is exactly `{"unknown": true}`, and identifiers are type-checked before any set or dict use.
  Integer literals longer than 16 digits are rejected before conversion, so a huge number is a typed
  `malformed_response`, never Python's own digit-limit error; the global limit is untouched.
  It also rejects unknown fields, operations, types and attributes, IDs outside the candidate set, a
  wrong expected revision, anchors that do not quote the pinned source text, and cross-group temp
  references. Manual create and revise use the same object field rules (`object_field_problems`:
  catalog type, exact integer and text kinds, exact unknown marker, label ≤ 200 chars, ≤ 32 distinct
  aliases) and require an exact integer expected revision. A stale source, stale base, catalog mismatch, request mismatch or other-instance request
  is **held**. Anchor indices are Unicode code points of the stored text, with no normalization.
- **Authority at each boundary.** Every service entry point takes the acting actor and checks a
  current grant: `build_context`, `ingest_response`, `review`, query and every write path. Context
  is built only for the requester, while the request is pending in the issuing store instance and
  lineage. A response is accepted only from the requester with a current `propose` grant; a response
  delivered by anyone else is held inert without being attributed to that request. Lookups of
  sources, objects, proposals, native roots and references answer `denied/not_found_or_denied` for
  both unknown and unauthorized IDs, with no revision disclosed; `domain_by_label` is the known
  exception (it reveals whether a label exists). Identifiers, text, limits, offsets and revisions are
  checked for exact type before any lookup. A manually created record may link only a source of its
  own domain that the actor can currently read, re-checked inside the write transaction. The actor is
  asserted, not authenticated (see EVIDENCE.md).
- **Review.** Each group digest binds the proposal ID and revision, the request, source, catalog,
  domain, base revisions and the group payload. Approval must quote the current digest. An edit creates
  a new proposal revision, so earlier approvals no longer match. Group identity is immutable in this
  exploration: an edit keeps the group key, the set of keys never changes, and an admitted or rejected
  group can be neither edited nor approved again. Repeating a reject is an idempotent `replayed`
  result; rejecting an admitted group is a `conflict`.
- **Admission.** One `BEGIN IMMEDIATE` transaction rechecks current authority, the exact approval in
  this instance and lineage, the disposition and a full revalidation. It then creates the objects,
  revisions, relations, group disposition and receipt together. The receipt is keyed by
  (issuer, domain, operation_id) plus the canonical payload digest. Retrying the same payload returns
  the stored receipt after a fresh grant check. A different payload under the same operation ID
  conflicts. A second operation on an already-disposed group also conflicts, under any later proposal
  revision or new operation ID, because the disposition is keyed by the immutable (proposal, group key).
- **Native reference.** The file is read only (size and SHA-256) and never copied, moved or written.
  The following are held as `unsupported`: UNC, device and extended paths; reparse points and
  junctions; ADS; reserved names; traversal; trailing dots or spaces; and paths over 259 characters.
  A missing file is `unavailable`, and changed bytes report `mismatch`.
- **Backup and restore.** The SQLite backup API copies the store into a new owned directory. The copy
  then goes through `integrity_check`, `foreign_key_check` and semantic and referential checks. The
  member SHA-256 and a semantic fingerprint go into the manifest, and an exclusive completion marker is
  written last. Before any member byte is read, restore checks the backup layout (exactly the manifest,
  the marker and `payload/store.sqlite`), parses marker and manifest strictly with exact structure, and
  accepts only the literal member path `payload/store.sqlite`. Absolute, traversing, duplicate,
  unexpected or escaping member paths, extra entries, links, junctions and hard-linked members are
  refused with a typed `rejected` or `held` outcome, and the member is read from the fixed location,
  never from a path taken from the manifest. The manifest is not authenticated, and a writer who can
  change the backup directory during the checks (TOCTOU) is out of scope. It then copies the store into
  a new directory and assigns a new StoreInstanceID and a distinct lineage whose parent is the original
  lineage, cutoff included. The copy is set to role `restore_inspection`, which refuses ordinary writes
  and admission (no promotion). Pending requests and historical approvals are suspended.
- **Diagnostics (not authority).** `diagnostics.py` emits allowlisted, shape-checked JSON Lines
  events: codes, counts, opaque per-run correlation IDs, outcome, transaction state and elapsed time.
  Events come from CLI, Tk, service, store, native and recovery operations. They never carry notes,
  terms, responses, paths, identifiers or exception messages. A diagnostic sink failure degrades
  with one stderr notice and never changes a business outcome. The `commit_log` and receipts remain
  the record of what happened.
- **Tk screen (optional).** It shows only service results and runs no SQL itself. A note shows as
  saved only after the commit, and a failed save keeps the draft. Approval sends exactly the digest
  on screen. Each shown group keeps one operation ID, so retrying returns the stored receipt. A
  source's request and proposal state survives restart. On an inspection store the write buttons are
  disabled, and the service refuses writes anyway. Work runs on the Tk thread, which is only
  acceptable at fixture scale.
