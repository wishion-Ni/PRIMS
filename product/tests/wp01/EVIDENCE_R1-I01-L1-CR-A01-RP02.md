# Evidence — R1-I01-L1-CR-A01-RP02 (Minimal Commit Seal Repair)

**Status:** implementation candidate, not accepted, not frozen, not re-pinned.
**Authority:** Owner-approved R1-I01-L1-CR-A01-RP02, 2026-12-15 JST, within
the bounded F-02 / RO-I04 reciprocal atomicity scope only.
**Branch:** `task/R1-I01-L1-CR01-05` (authorized publication branch).

## 1. Identities and authority

| Item | Identity |
|---|---|
| Starting candidate | `f9bee484fcea4cc9531906d91d998604035fd111` (tree `610dd51860663becf3b060c0446a2420856586f8`) |
| RP01 implementation commit | `30b70661cb059bf6e5ab8757d999df21ee1ceb0e` |
| Authoritative main merged (governance only) | `31739ba57e2d65318bcd5ba11c49ff7f61a22437` |
| Governance merge | `5efdb3f28cc3b3ea221db9af6aa66f9aea89847f` (tree `ecb26e7b3622b911566aa2097c59c6f7ee4a6821`) |
| Claim blob verified at merge | `6868adcaba14d18ef74337804253dc00d6d333d9` |
| RP02 implementation commit | `d16a046a7c637db13783a9b5a0f9868375599ebe` (tree `c5b4feb9025e2714ecb8a5df3321d5b7a51746cc`) |
| Frozen interface preserved | `wp01-i1/5` (unchanged) |
| Candidate interface | `wp01-i1/6` (unfrozen) |

The governance merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
product bytes before repair were identical to the reviewed candidate.

## 2. Original F-02 reproduction (exact starting candidate)

Before repair, both failures were reproduced through the synthetic DDL
control and through supported kernel-owned system transactions:

| Probe on starting candidate | Observed before repair |
|---|---|
| Initial proposal + revision in an ingest commit with no committed outcome (RawDB seal) | SEALED (defect) |
| Same proposal/revision ingest through `run_system_transaction` | SEALED (defect) |
| Prepared -> `not_sent` transition in a dispatch commit with no `not_sent` outcome (RawDB seal) | SEALED (defect) |
| Same transition through `run_system_transaction` | SEALED (defect) |

After the repair, the same probes are refused at the existing
`commit_seal_insert` boundary with `COMMIT_COMMITTED_OUTCOME_MISSING` and
`COMMIT_NOT_SENT_OUTCOME_MISSING`, respectively.

## 3. Reciprocal consistency at the Commit Seal

The existing `commit_seal_insert` checks remain unchanged. Two reciprocal,
per-row checks were added at the end of that trigger:

1. In an **ingest** commit, every `proposal` row created in that commit
   (`proposal.created_seq = NEW.seq`) must have a matching
   `request_outcome` row with:
   - the same `request_id`;
   - `outcome = 'committed'`;
   - `created_seq = NEW.seq`.

   An outcome for another request, or an arbitrary/earlier outcome, does not
   satisfy the check. Existing RP01 forward checks continue to require the
   exact attempt binding, raw stage, proposal/revision same-commit evidence,
   and valid outcome/error pairing when the outcome is inserted.

2. In a **dispatch** commit, every `request_attempt` row with
   `attempt_state = 'not_sent'` and `state_seq = NEW.seq` must have a matching
   `request_outcome` row with:
   - the same `attempt_id` and `request_id`;
   - `outcome = 'not_sent'`;
   - `created_seq = NEW.seq`.

   The RP01 attempt transition checks continue to require the exact
   prepared-to-not_sent transition in that same commit. Missing or
   mismatched per-attempt outcomes refuse the seal.

The check is deliberately scoped to initial proposal creation in ingest
commits and `not_sent` transitions in dispatch commits. It does not require
terminal outcomes for raw-only response reception, dispatched, timeout,
unknown, cancelled, unbound historical held evidence, later review revisions,
or the existing rejected/matched-held settlement paths.

## 4. Acceptance matrix and evidence

| Transaction effect | Result |
|---|---|
| Initial proposal + revision without matching committed outcome | Seal refusal (`COMMIT_COMMITTED_OUTCOME_MISSING`), complete rollback, no `commit_log`/`commit_seal` row; lawful retry succeeds |
| `not_sent` transition without matching `not_sent` outcome | Seal refusal (`COMMIT_NOT_SENT_OUTCOME_MISSING`), complete rollback, no `commit_log`/`commit_seal` row; lawful retry succeeds |
| Complete lawful proposal settlement | PASS |
| Complete lawful prepared-to-not_sent settlement | PASS |
| Raw-only response reception | PASS, no terminal outcome required |
| Dispatched, timeout, unknown or cancelled | Existing lawful behavior preserved |
| Unbound historical held evidence | PASS |
| Final rejected or matched held settlement | Existing RP01 checks preserved |
| Later legal review revision | PASS |
| Multiple proposals in one ingest commit | Each proposal must have its own matching committed outcome; a missing one refuses the seal |
| Multiple `not_sent` transitions in one dispatch commit | Each attempt must have its own matching `not_sent` outcome; a missing or wrong-attempt one refuses the seal |

Rollback evidence checks the persisted effects, commit log and seal
independently after failure. The attempt/source state remains at the prior
committed point, no partial proposal/revision/outcome survives, and the
existing commit sequence/seal count is unchanged. The same operation then
succeeds as a complete lawful settlement after rollback.

## 5. Test and fixture adjustments

The repair preserves all prior `CR-L1-01`, `CR-L1-03`, `CR-L1-04`,
`CR-L1-05`, RP01, and other independent passes. Production changes are
limited to the existing `commit_seal_insert` trigger body in
`schema.py`; the outcome table, authority, held attribution, kernel guard,
and public APIs are untouched. Both P3 items and the P4 HeldView
observation remain deferred.

Test-only fixtures were adjusted to create lawful complete settlements:

- `tests/support/rawdb.py`: `RawDB.proposal` now creates an attempt, dispatch,
  raw-response stage, proposal/revision, and matching committed outcome
  rather than leaving an unsealed proposal-only ingest state.
- `test_l1_revision._ServiceSeed`: raw/held evidence and the final
  proposal/group/outcome settlement are separate lawful commits; the
  unbound-held lookup test opts out of group settlement.
- `test_repair_rp02.ConsumerProbe.seed_requests`: held evidence is committed
  in the raw stage; proposal/group/revision settlement carries its matching
  committed outcome. The held-view `received_seq` expectation continues to
  name the raw-stage commit.
- `test_l1_outcome_consistency`: detached `not_sent` and proposal-only setup
  cases now expect the F-02 seal refusal; the RP01 rejected/held-with-proposal
  forward check is retained through a non-ingest synthetic proposal setup,
  while F-02 separately refuses proposal-only ingest settlement.
- `test_schema_dc02`: the cross-domain proposal negative uses a fresh
  un-settled request in the second domain, preserving the FK control now
  that the shared base proposal helper creates lawful complete settlements.
- `test_bd02` and `test_l1_revision` schema-identity tests were updated for
  the new digest and retain the previous /5, /6 R01, and RP01 identities as
  historical values.

All 538 baseline WP01 test entries remain; the repair adds 9 focused tests.
No unrelated test coverage was deleted or weakened.

## 6. Schema identity and exact DDL delta

Only the generated `commit_seal_insert` trigger body changed. The two added
seal checks are:

```sql
SELECT RAISE(ABORT, 'PRIMS:COMMIT_COMMITTED_OUTCOME_MISSING')
WHERE (SELECT txn_kind FROM commit_log WHERE seq = NEW.seq) = 'ingest'
  AND EXISTS (
    SELECT 1 FROM proposal p
    WHERE p.created_seq = NEW.seq
      AND NOT EXISTS (
        SELECT 1 FROM request_outcome o
        WHERE o.request_id = p.request_id
          AND o.outcome = 'committed'
          AND o.created_seq = NEW.seq
      )
  );

SELECT RAISE(ABORT, 'PRIMS:COMMIT_NOT_SENT_OUTCOME_MISSING')
WHERE (SELECT txn_kind FROM commit_log WHERE seq = NEW.seq) = 'dispatch'
  AND EXISTS (
    SELECT 1 FROM request_attempt a
    WHERE a.attempt_state = 'not_sent'
      AND a.state_seq = NEW.seq
      AND NOT EXISTS (
        SELECT 1 FROM request_outcome o
        WHERE o.attempt_id = a.attempt_id
          AND o.request_id = a.request_id
          AND o.outcome = 'not_sent'
          AND o.created_seq = NEW.seq
      )
  );
```

No table, index, column, or trigger count changed: 52 tables, 32 indexes,
249 triggers, and 19 deferred FKs remain. The schema identity changes
because the trigger SQL changes.

New candidate digest:
**`sha256:9cc557646ca0d310ab80ea9d51f831f911df537a0b50c66a801d1fcf21781d3b`**

Historical identities retained:

- Frozen `/5`: `sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
- Earlier unfrozen `/6` R01: `sha256:5d6b1e0f0e9d474731d85dea5ad4a0858ecd6cddb1940acd35f7a95c8fb2279c`
- RP01 candidate: `sha256:d6a2bfd072d7fae6c58501c8ed6673eabf0fa70fe17757df3da58e9c63985596`

Historical admission receipt digest remains
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`.
Older incompatible stores remain refused without mutation; no migration
implementation or I-2 work is included.

## 7. Verification

Executed on 2026-12-15 JST with fresh synthetic lab roots:

| Check | Result |
|---|---|
| New RP02 module `tests.wp01.test_l1_commit_seal_consistency` | **9 PASS** |
| Full WP01 suite | **547 PASS, 0 FAIL, 0 SKIP** |
| Full WP02 suite | **392 PASS** |
| Governance suite | **55 PASS** |
| Context validation | **OK: 30 requirements, 12 decisions, 19 tasks** |
| `context.py check R1-I01` | exit 0, no holds |
| `context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |
| Hard-link alias-refusal test | executed and **PASS** |
| Candidate schema digest | `sha256:9cc557646ca0d310ab80ea9d51f831f911df537a0b50c66a801d1fcf21781d3b` |
| Admission receipt digest | unchanged (above) |

## 8. Changed paths and limitations

Changed paths:

- `product/prims/store/schema.py`
- `product/tests/support/rawdb.py`
- `product/tests/wp01/test_bd02.py`
- `product/tests/wp01/test_l1_commit_seal_consistency.py`
- `product/tests/wp01/test_l1_outcome_consistency.py`
- `product/tests/wp01/test_l1_revision.py`
- `product/tests/wp01/test_repair_rp02.py`
- `product/tests/wp01/test_schema_dc02.py`
- `product/tests/wp01/EVIDENCE_R1-I01-L1-CR-A01-RP02.md`

Limitations retained:

- WP02/WP03 service implementations remain absent; this is the WP01 kernel
  Commit Seal enforcement for their future settlement paths.
- The seal checks are intentionally limited to the two F-02 effect classes;
  existing terminal/outcome/hold/guard rules are preserved unchanged.
- No re-pin, integration merge, freeze, I-2 migration, real data, provider
  activation, new dependency, or release is included.

## 9. Handoff

**Recommendation: READY FOR TARGETED INDEPENDENT CR-R03.**
The branch is a normal non-force descendant of the reviewed candidate on
`task/R1-I01-L1-CR01-05`; remote publication and readback are verified in the
task handoff. No freeze or re-pin is claimed.
