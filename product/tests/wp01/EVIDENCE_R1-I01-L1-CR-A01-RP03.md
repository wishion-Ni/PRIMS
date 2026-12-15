# Evidence — R1-I01-L1-CR-A01-RP03 (F-03 Micro-patch)

**Status:** implementation candidate, not accepted, not frozen, not re-pinned.
**Authority:** Owner-approved R1-I01-L1-CR-A01-RP03, 2026-12-15 JST, single
F-03 micro-patch with incremental independent acceptance.
**Branch:** `task/R1-I01-L1-CR01-05` (existing authorized publication branch).

## 1. Identities

| Item | Identity |
|---|---|
| Starting candidate | `3014cef1ab9d047fb85090722d63b02752397813` (tree `fc56c25fed4140472eb229e11803e50285180876`) |
| Prior RP02 implementation | `d16a046a7c637db13783a9b5a0f9868375599ebe` |
| Authoritative main merged (governance only) | `0fdc8185ee89c54d298ee1c36b7a8ca3628e1950` |
| Governance merge | `ad0db6e86c7c04aa3da2f87ee524d77937e45d82` (tree `b2e30a5beca1580bfe80121dda3189b7d32ac074`) |
| Claim blob verified at merge | `e1a4f4977145c33e5ed0cdc140b24c3e23268b1a` |
| RP03 implementation commit | `3627dc20996ab50cd708f26239a4d7fc1f6acea1` (tree `412086764d982c44cc6735d775f38062693311a9`) |
| Frozen interface preserved | `wp01-i1/5` (unchanged) |
| Candidate interface | `wp01-i1/6` (unfrozen) |

The governance merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
product bytes before the micro-patch were identical to the reviewed candidate.

## 2. Exact production delta

In `product/prims/store/schema.py`, inside the generated
`commit_seal_insert` trigger, the only production change is removal of the
transaction-kind precondition from the existing
`COMMIT_NOT_SENT_OUTCOME_MISSING` check:

Before:

```sql
... WHERE (SELECT txn_kind FROM commit_log WHERE seq = NEW.seq) = 'dispatch'
    AND EXISTS (SELECT 1 FROM request_attempt a ...);
```

After:

```sql
... WHERE EXISTS (SELECT 1 FROM request_attempt a ...);
```

The check now applies to every current-commit `not_sent` transition,
regardless of transaction kind. Retained unchanged:

- exact `attempt_id`/`request_id`/`created_seq = NEW.seq` outcome matching;
- the dispatch-only `not_sent` outcome restriction in the outcome trigger;
- the proposal/committed-outcome Commit Seal check;
- all other Commit Seal, lifecycle, authority, held, guard, and service rules.

No other production file was changed. No table, index, trigger, or column
was added or removed.

## 3. F-03 reproduction and focused controls

On the exact starting candidate, the F-03 gap was reproduced:

- a synthetic `ingest` (and `request`) transaction transitioning an attempt
  to `not_sent` without an outcome sealed successfully;
- the same transition through the supported kernel `ingest` system
  transaction sealed successfully.

After this micro-patch, those cases are refused with
`COMMIT_NOT_SENT_OUTCOME_MISSING`, including complete rollback of the
transition and no new `commit_log`/`commit_seal` row.

The focused RP03 tests confirm:

- non-dispatch transaction-kind `not_sent` transition without outcome refuses
  at the seal and rolls back completely;
- the same refusal occurs through the supported kernel `ingest` transaction;
- lawful dispatch `not_sent` settlement still succeeds after rollback;
- a forged `not_sent` outcome in an `ingest` transaction is still refused by
  the retained dispatch-only outcome restriction (`OUTCOME_TRANSACTION_KIND`).

New RP03 module `test_l1_commit_seal_kind`: **3 PASS**.
Focused RP03 plus adjacent RP02/L1 coverage set: **47 PASS**.

## 4. Schema identity

New candidate digest:
**`sha256:e6a9181c23eaa9b5dbc423f4bcc7006aeb768ed34c6d9a31db2d2343cbce5591`**

Shape remains 52 tables, 32 indexes, 249 triggers, 19 deferred FKs;
`SCHEMA_VERSION` remains `1`.

Historical identities retained:

- Frozen `/5`: `sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
- `/6` R01: `sha256:5d6b1e0f0e9d474731d85dea5ad4a0858ecd6cddb1940acd35f7a95c8fb2279c`
- RP01: `sha256:d6a2bfd072d7fae6c58501c8ed6673eabf0fa70fe17757df3da58e9c63985596`
- RP02: `sha256:9cc557646ca0d310ab80ea9d51f831f911df537a0b50c66a801d1fcf21781d3b`

Historical admission receipt digest remains
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`.
Older incompatible stores remain refused without mutation; no migration is
implemented.

## 5. Full regression and readiness

Executed on 2026-12-15 JST with fresh synthetic lab roots:

| Check | Result |
|---|---|
| Full WP01 suite | **550 PASS, 0 FAIL, 0 SKIP** |
| Full WP02 suite | **392 PASS** |
| Governance suite | **55 PASS** |
| Context validation | **OK: 30 requirements, 12 decisions, 19 tasks** |
| `context.py check R1-I01` | exit 0, no holds |
| `context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |
| Hard-link alias-refusal test | executed and **PASS** |

All 547 prior WP01 test IDs are preserved; 3 focused RP03 tests were added.
Only the schema digest oracle in `test_bd02` and the historical-identity list
in `test_l1_revision` were adjusted. Every previous independent pass, RP01
and RP02 evidence, the two deferred P3 items, and the deferred P4 HeldView
observation remain preserved. No other fixture or production redesign was
introduced.

## 6. Changed paths and limitations

Changed paths:

- `product/prims/store/schema.py`
- `product/tests/wp01/test_bd02.py`
- `product/tests/wp01/test_l1_commit_seal_kind.py`
- `product/tests/wp01/test_l1_revision.py`
- `product/tests/wp01/EVIDENCE_R1-I01-L1-CR-A01-RP03.md`

Limitations retained:

- WP02/WP03 service implementations remain absent; this is WP01 kernel
  enforcement only.
- The dispatch-only `not_sent` outcome restriction and all earlier terminal
  matrix and held/authority behavior are unchanged.
- No re-pin, integration merge, freeze, I-2 migration, real data, provider
  activation, new dependency, P3/P4 cleanup, or release is included.

## 7. Handoff

**Recommendation: READY FOR INCREMENTAL INDEPENDENT CR-R04.**
Claude should review only this exact single-predicate production delta,
recompute the schema digest, and confirm the focused F-03 controls; prior
independent passes remain historical evidence. Remote publication and
readback are verified in the task handoff.
