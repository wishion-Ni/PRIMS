# Evidence — R1-I01-L1-CR-A01-RP01 (Bounded F-01 Durable Outcome Consistency Repair)

**Status:** implementation candidate, not accepted, not frozen, not re-pinned.
**Authority:** Owner-approved R1-I01-L1-CR-A01-RP01, 2026-12-15 JST, within
the bounded F-01/RO-I01–RO-I06 scope only.
**Branch:** `task/R1-I01-L1-CR01-05` (authorized publication branch).

## 1. Identities and authority

| Item | Identity |
|---|---|
| Starting candidate | `ce6f3b68469d012046cfdade5bc0fc43f4cdab9b` (tree `3fda854ed0f3c1dc71a0e5b65cc755373a5d89ba`) |
| Previous A01 implementation | `1ea4253362e153d1f112ccf2c63f95165466d555` |
| Authoritative main merged (governance only) | `2820764dfdcd31e772c8f213d37ac95ae80b1a46` |
| Governance merge | `e59274db4dc87c94f59d3aeb7f4eb11dd976b0ff` (tree `295d016ac2b0d133d1f1a2e333f65a6a19e2a0e4`) |
| Claim blob verified at merge | `7da1ec8344f09d824a663d1610baf7197c93cc35` |
| RP01 implementation commit | `30b70661cb059bf6e5ab8757d999df21ee1ceb0e` (tree `8eaa5d35f07df05019201695000dccae2d40da23`) |
| Frozen interface preserved | `wp01-i1/5` (unchanged) |
| Candidate interface | `wp01-i1/6` (unfrozen) |

The governance merge changed only `development/R1_IMPLEMENTATION_CLAIMS.json`;
product bytes before repair were identical to the reviewed candidate.
The two deferred P3 items remain untouched: the facade registry
implemented-status description and the redundant `review_defer` approval
effect declaration.

## 2. Original F-01 reproduction (exact starting candidate)

Before any repair, synthetic probes against `ce6f3b6` reproduced the accepted
CR-R01 findings:

| Probe on starting candidate | Observed before repair |
|---|---|
| `not_sent` with `RESP_STRUCTURE` | ACCEPTED (contradictory outcome/error pairing) |
| Matched terminal row with `REC_OLD_LINEAGE` | ACCEPTED (unbound code used as terminal code) |
| `held` terminal with no `held_response` | ACCEPTED (missing linked held evidence) |
| `rejected` terminal with an existing proposal | ACCEPTED |
| `not_sent` transition and terminal row in different dispatch commits | ACCEPTED (detached transition/outcome) |
| `committed` terminal after an earlier proposal commit | ACCEPTED (detached proposal/outcome) |
| Proposal inserted after a `rejected` terminal | ACCEPTED (later contradictory effect) |
| Parsed echo-mismatch row claimed a different request; verified-request lookup | DENIED (no verified matched held association) |

Post-repair probes and the new focused tests refuse the contradictory cases
and return the verified held association for the echo-mismatch case.

## 3. Finite settlement and transition matrix

| Outcome | Allowed error codes | Required persistent facts and commit boundary |
|---|---|---|
| `not_sent` | `REQ_CONTEXT_STALE`, `REQ_BINDING`, `REQ_SOURCE` | Dispatch transaction; exact `prepared -> not_sent` transition and outcome in the same commit (`request_attempt.state_seq = outcome.created_seq`); no raw response; no proposal; no same-commit held evidence. |
| `rejected` | `RESP_STRUCTURE`, `RESP_SCHEMA`, `RESP_SOURCE_INTEGRITY`, `RESP_DOMAIN` | Ingest transaction after a separately committed `response_received` raw stage; raw retained; no proposal; no same-commit held evidence. |
| `held` | `REQ_BINDING`, `REQ_SOURCE`, `NO_REVIEWABLE_GROUP` | Ingest transaction after a separately committed raw stage; exactly one same-commit linked `held_response`; unique `held_id`; matching reason, raw digest/bytes, current instance; no proposal. Claimed request is preserved and may differ from the verified request. |
| `committed` | `NULL` | Ingest transaction after a separately committed raw stage; initial proposal and revision 1 in the same commit as the outcome; no same-commit held evidence. Later review revisions remain legal. |
| Unbound/foreign holds | excluded from terminal matrix | `REC_OLD_LINEAGE` / `REC_ATTEMPT_NOT_FOUND` remain unbound held-response reasons only; no matched terminal request/attempt row is fabricated. |

`request_attempt` updates now require a current-commit `state_seq` and forbid
`state_seq`-only relabeling. This preserves the approved raw-receipt stage
while preventing detached transitions from being presented as atomic.

Both directions are enforced: terminal rows require their corresponding
effects, and later proposal inserts cannot be added after an established
terminal outcome. A legal later proposal review revision after `committed`
remains supported.

## 4. RO-I01–RO-I06 dispositions

| Invariant | Disposition and evidence |
|---|---|
| RO-I01 finite outcome/error pairing | **Repaired.** `request_outcome` CHECK is outcome-specific and excludes `REC_*` terminal codes; targeted invalid-pair matrix refuses all contradictory combinations. |
| RO-I02 terminal facts agree with attempt/proposal/held evidence | **Repaired.** State, raw-stage, proposal/revision and same-commit held checks are enforced in `request_outcome_insert`; missing/mismatched evidence tests refuse each case. |
| RO-I03 verified held association, not claimed identity | **Repaired.** Unique `held_id` association is stored on the terminal row; `held_target` and `view_for_request` use it as authoritative when present, preserve `claimed_request_id`, and retain conservative unique-claimed fallback for unbound rows. |
| RO-I04 atomic terminal result/effects and rollback | **Repaired.** Same-commit `state_seq`/raw-stage/proposal/held evidence checks, unique association, and rollback tests prove the complete effect rolls back on failure. |
| RO-I05 immutable terminal results, no later contradictions | **Repaired.** Terminal rows are immutable; duplicate terminal inserts are refused; `proposal_insert` refuses a proposal after any terminal outcome; legal review revisions after `committed` remain legal. |
| RO-I06 phased raw reception, replay/late/duplicate and unknown/no-resend | **Preserved and tested.** Raw reception commits separately with no terminal row; final validation follows in a later ingest commit; duplicate/late terminal processing is inert; timeout/unknown remain nonterminal and create no resend or proposal rows. |

## 5. Held attribution and authorization decisions

- `request_outcome.held_id` is nullable, uniquely constrained and references
  `held_response(held_id)`. A `held` outcome requires exactly one same-commit
  held row with matching reason, raw digest/bytes and current store instance.
- The original `claimed_request_id` is never rewritten. A response may claim a
  different request; the verified request/attempt association in
  `request_outcome` is authoritative for domain attribution and
  `get_held`-style lookup.
- `held.view_for_request` uses the explicit held outcome when present; it
  refuses a terminal non-held request and excludes outcome-associated rows
  from the unassociated fallback. Genuinely unbound/historical rows retain
  the existing unique-claimed/Owner contract.
- `held.view`/disposition use the verified association for the domain when it
  exists. Existing current `read` and `read + propose` requirements, and
  Owner-only unmatched handling, are unchanged.
- `request_matched` is domain-scoped so a verified association cannot disclose
  existence of a claimed request in another domain. A terminal outcome for an
  independent request is not blocked merely because an unbound historical hold
  claims that request.

## 6. Exact DDL delta and schema identity

Historical identities retained:

- Frozen `/5`: `sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210`
- Earlier unfrozen `/6` R01 candidate: `sha256:5d6b1e0f0e9d474731d85dea5ad4a0858ecd6cddb1940acd35f7a95c8fb2279c`

Repaired candidate identity:
**`sha256:d6a2bfd072d7fae6c58501c8ed6673eabf0fa70fe17757df3da58e9c63985596`**
(52 tables, 32 indexes, 249 triggers; `SCHEMA_VERSION` remains `1`).

Exact DDL changes from the R01 candidate:

```sql
CREATE TABLE request_outcome (
  request_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  store_instance_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('not_sent','rejected','held','committed')),
  error_code TEXT CHECK (error_code IS NULL OR error_code IN
    ('REQ_CONTEXT_STALE','REQ_BINDING','REQ_SOURCE','RESP_STRUCTURE','RESP_SCHEMA',
     'RESP_SOURCE_INTEGRITY','RESP_DOMAIN','NO_REVIEWABLE_GROUP')),
  held_id TEXT REFERENCES held_response(held_id),
  created_seq INTEGER NOT NULL REFERENCES commit_log(seq),
  PRIMARY KEY (request_id, attempt_id),
  UNIQUE (held_id),
  FOREIGN KEY (domain_id, request_id) REFERENCES proposal_request(domain_id, request_id),
  FOREIGN KEY (attempt_id) REFERENCES request_attempt(attempt_id),
  FOREIGN KEY (lineage_id, store_instance_id) REFERENCES lineage(lineage_id, store_instance_id),
  CHECK (
    (outcome = 'not_sent' AND error_code IS NOT NULL
     AND error_code IN ('REQ_CONTEXT_STALE','REQ_BINDING','REQ_SOURCE') AND held_id IS NULL)
    OR (outcome = 'rejected' AND error_code IS NOT NULL
        AND error_code IN ('RESP_STRUCTURE','RESP_SCHEMA','RESP_SOURCE_INTEGRITY','RESP_DOMAIN')
        AND held_id IS NULL)
    OR (outcome = 'held' AND error_code IS NOT NULL
        AND error_code IN ('REQ_BINDING','REQ_SOURCE','NO_REVIEWABLE_GROUP')
        AND held_id IS NOT NULL)
    OR (outcome = 'committed' AND error_code IS NULL AND held_id IS NULL)
  )
) STRICT
```

Additional DDL delta:

- New index `held_response_created_seq` on `held_response(created_seq)`.
- `request_outcome_insert` now additionally enforces outcome-derived facts,
  `OUTCOME_TRANSITION`, unique `held_id` association, and same-commit
  proposal/revision/held evidence.
- `proposal_insert` now also raises `PROPOSAL_TERMINAL_OUTCOME` when a
  terminal outcome already exists for the request.
- `request_attempt_transition` now also raises `ATTEMPT_STATE_SEQ` for a
  non-current or relabel-only `state_seq`.
- No table was added or removed. `/5` and earlier `/6` R01 digests remain
  historical and are refused without mutation; no migration or I-2 work was
  added.

Historical admission receipt digest remains
`sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`.
Kernel guard change is limited to allowing the new FK parent-key read
`held_response.held_id` for `dispatch`/`ingest`; no new write allowlist or
unrelated guard permission was added.

## 7. Tests and regressions

Executed on 2026-12-15 JST with fresh synthetic lab roots:

| Check | Result |
|---|---|
| New RP01 module `tests.wp01.test_l1_outcome_consistency` | **15 PASS** |
| Focused L1 repair/regression set (`test_l1_revision`, new module, `test_bd02`) | **50 PASS** |
| Full WP01 suite | **538 PASS, 0 FAIL, 0 SKIP** |
| Full WP02 suite | **392 PASS** |
| Governance suite | **55 PASS** |
| Context validation | **OK: 30 requirements, 12 decisions, 19 tasks** |
| `context.py check R1-I01` | exit 0, no holds |
| `context.py check DS-12 --phase final_r1_plan` | exit 0, no holds |
| Hard-link alias-refusal test | executed and **PASS** |
| Schema digest | `sha256:d6a2bfd072d7fae6c58501c8ed6673eabf0fa70fe17757df3da58e9c63985596` |
| Admission receipt digest | unchanged (above) |

The starting candidate had 523 WP01, 392 WP02 and 55 governance tests. All
523 baseline WP01 entries were retained; the repair adds 15 focused tests.
Necessary expectation adjustments were limited to the new schema digest
oracle, the CR-L1-02 outcome/association tests and the schema-identity test
covering both historical digests. The previously accepted CR-L1-01, CR-L1-03,
CR-L1-04 and CR-L1-05 implementations and evidence are preserved.

## 8. Changed paths and limitations

Changed paths:

- `product/prims/store/authority.py`
- `product/prims/store/held.py`
- `product/prims/store/kernel_guard.py`
- `product/prims/store/schema.py`
- `product/tests/wp01/test_bd02.py`
- `product/tests/wp01/test_l1_revision.py`
- `product/tests/wp01/test_l1_outcome_consistency.py`
- `product/tests/wp01/EVIDENCE_R1-I01-L1-CR-A01-RP01.md`

Limitations retained:

- WP02/WP03 service implementations remain absent; this is the WP01 kernel
  and shared-interface enforcement for their future settlement paths.
- Genuinely unbound/historical held rows retain the existing conservative
  claimed/Owner authority contract. They are not promoted to verified
  associations by this repair and do not create a terminal request row.
- No new `attempt_id` column was added to the historical `held_response`
  table; the verified association is carried by the unique
  `request_outcome.held_id` plus the bound request/attempt/domain/lineage and
  same-commit evidence checks.
- No migration framework, in-place upgrade, integration merge, freeze/re-pin,
  WP02/WP03 implementation, I-2, real data, provider activation or release is
  included. CR-L1-06 interval obligations remain deferred.

## 9. Handoff

**Recommendation: READY FOR TARGETED INDEPENDENT CR-R02.**
The branch is a normal non-force descendant of the reviewed candidate on
`task/R1-I01-L1-CR01-05`; remote publication and readback are verified in the
task handoff. No freeze or re-pin is claimed.
