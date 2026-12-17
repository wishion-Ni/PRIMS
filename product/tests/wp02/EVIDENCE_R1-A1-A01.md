# R1-A1-A01 offline transport primitives

The original HOLD and S01 results are recorded below. See
[RP01 verification](#rp01-verification) for the current review disposition.

**Disposition: HOLD — existing WP02 purity boundary.** The implementation is
a local candidate. The Claim's material-regression stop applies.

## Candidate identity

| Item | Identity |
| --- | --- |
| Claim | `R1-A1-A01` in main `096966894dce6a3574444a28f376a70e87cc8dd1`, blob `e5f1efc47a44f1a073d185de84438462a45707dd` |
| Authorized A02 baseline | `79f580c10cf2559465de2ad25d6edec9ce3d66d5`, tree `d96afab67e93bbc9ea0979c09703d0ad78fb3692` |
| Governance-only merge | `a6443da2454c60114018892fc44c951a689f21b3`, with only the implementation Claims file changed from A02 |
| Implementation and tests | `4e44f2c5bb6e1f95aa585c1cfc302fcd9b7429cf`, tree `d8adf46800051957d0836924de6d77dd1bfcdc27` |
| Frozen interface | `wp01-i1/7`, `0dcf830fcbc19cd4b7b86cedeb1b591946ee8df8`, tree `c54c3de33ac7dc8cfeb257bb5410c9e99a3c5ab1` |

The A02 DS-09, DS-10 and DS-12 source blobs used were
`0fc4dff6cbe0bc26ebe468e347fee17befe89d3c`,
`e6ccc80f78eef1e3078f402d4efaf1d2a6980d01` and
`9cf34a0efe7efc4c1c5a193f6c443f08d6f6d3a8`, respectively. Relevant
clauses are DS-09 §§4, 8.2, DS-10 §§3, 6, and DS-12 §4. The Claim is the
task-specific authority. The generic context helper has no R1-A1 task row.

## API and offline behavior

- `Transport.send(request: TransportRequest) -> TransportResult` carries a
  local `AttemptBinding(request_id, attempt_id)`, exact
  `RouteBinding(route_id, revision, kind, recipient, template_version)`,
  disclosed UTF-8 `context_bytes`, `InstructionTemplate(version, text)`,
  and an optional absolute monotonic `deadline`. The caller prepares and
  authorizes the inputs. The codec checks local consistency.
- `HttpsAdapter(route: HttpsRoute, *, connector, credential, clock)`
  implements `send`. The immutable route config binds the endpoint, model
  string and output-token limit to the caller's route revision. The profile
  accepts an ASCII HTTPS host, optional explicit port, and exact safe path.
  Queries, fragments, userinfo, encoded paths, path traversal and redirects
  are refused. The connector receives a TLS client context with certificate
  and hostname verification enabled, the exact endpoint and remaining time.
  Its contract requires trusted roots, verification using the configured
  hostname, bounded operations, one POST, verified framing and cleanup.
  The injected credential function receives only the route binding. There is
  no live connector, OS credential access or trust-root provisioning here.
- `prepare_package(request: TransportRequest) -> ManualPackage` constructs
  an immutable, labeled temporary manual package. Local association metadata
  accompanies the exact context and template. `import_reply(package:
  ManualPackage, binding: AttemptBinding, pasted: str) -> TransportResult`
  requires exact caller-selected association before parsing. It refuses a
  mismatching V1 request echo. The paste proves neither origin nor delivery.
  The package and paste operations are in memory.

`TransportResult(binding, outcome, delivery, detail, http_status,
envelope_bytes, proposal_bytes)` keeps outcome and delivery evidence
separate. A pre-POST refusal is `not_sent/not_sent`. Timeout before POST is
`timeout/not_sent`. A timeout or connection loss after POST starts and
before final headers is `timeout/unknown` or `unknown/unknown`
respectively. If final headers arrived, timeout or incomplete settlement
retains `response_observed`. HTTP failure and redirect results carry the
status without reading the body. A bounded reply that fails the codec is
`response_rejected/response_observed`. Successful extraction is
`response_received/response_observed`, or
`response_received/manual_unverified` for an associated paste. A single
invocation performs at most one attempt.

The candidate chat request carries the configured model and
`max_completion_tokens`, `stream=false`, a system message with the
template version and instructions, and the exact disclosed context as one
user message. For example, an in-process connector configured for
`https://fixture.invalid/v1/chat/completions` can return HTTP 200 and an
`object: chat.completion` envelope with one choice, index zero, stop reason
`stop`, and assistant string content. The codec retains the complete
provider envelope separately from the exact UTF-8 proposal string,
including whitespace. It refuses truncated content, tools, streaming
content, refusals, multiple choices, malformed JSON and synthetic framing
faults. The codecs use the existing V1 structural parser and schema marker.
Authority, binding and scientific validation remain with the existing
pipeline. The codec does not authenticate provider origin.

The context and template are bounded to 512 KiB. Serialized HTTPS JSON
must also fit 512 KiB, so escaping can lower the effective context limit
for this profile. The provider body cap is 256 KiB with one extra
overflow-detection byte. The V1 proposal cap is 64 KiB of UTF-8 on either
route. Only identity content encoding is supported. Incomplete and
oversized bodies are discarded. Raw provider bytes and proposal text are
excluded from result representations. Complete raw evidence remains
sensitive untrusted input. Diagnostic reason tokens exclude dependency
error text, credentials, payloads and returned recipient data.

## A1-P01 decisions still required

The smallest next integration is an end-to-end synthetic lifecycle through
the existing service and injected offline connector. It needs a separately
authorized scope for shared contracts or persisted representation changes.

| Owner and proposed location | Contract to approve |
| --- | --- |
| WP01, `product/prims/core/contracts.py`, `product/prims/service/facade.py` and store authority/schema boundary | Define an immutable approved route revision binding transport kind, exact recipient and endpoint, model/template version, disclosure field paths, current approval/policy revision and opaque entitlement and cost evidence. Carry approved request/output and attempt limits. Programmatic entitlement and cost approval are separate from an interactive subscription. Require explicit persisted approved status. |
| WP02, `product/prims/service/request.py` | Keep the request/attempt entry points. Prepare T-REQ from committed exact context bytes and independently bound authority and context digests. At T-DISPATCH, recheck current route, recipient, policy, disclosure and context, debit the authorized attempt allowance, and commit the dispatch transition before invoking an external effect. Bind the call to the exact persisted request and attempt with a bounded deadline. |
| WP01/WP02, `product/prims/service/request.py` and the settlement boundary under `product/prims/store/` | Settle by exact request/attempt and current lineage. Persist bounded raw provider bytes and their digest separately from decoded proposal bytes and their digest. Settle oversized or incomplete bodies with bounded evidence of what was observed and no complete raw digest claim. Persist the evidence and transition atomically. Return the durable winning state if receipt, revocation and timeout race. |
| WP01/WP02, injected credential and connection implementation | Isolate secret lookup, TLS trust and exact endpoint/SNI configuration. Establish O-1 route, entitlement, cost and disclosure approval and V-07 credential protection before activation. Verify deadlines across connection, send, headers and read. Authorize real-data disclosure separately. |

- **F-1.** Reconcile durable dispatched attempts with no decisive
  settlement to unknown on restart. Test process death after dispatch,
  refusal to resend, and authorized held or historical handling of a late
  reply keyed by attempt.
- **F-2.** Serialize timeout, receipt and revocation. Test both orders of
  timeout versus receipt, and regrant following revocation. Return the
  durable winner. A resend requires a new explicitly authorized request.
- **F-3.** Decide the 5000 implementation versus 500 DS-09 candidate
  scan bound and preserve the matching basis. Cover deterministic selection,
  boundaries and overflow before disclosure.
- **F-4.** Reject missing persisted route status. Cover it independently of
  the DEV-only proposed-fixture rule.
- **F-5.** Persist bounded evidence and settle oversized replies so the
  attempt leaves dispatched. Test separate provider and proposal caps and a
  late or duplicate reply after settlement.
- **R01 O-1.** Independently verify malformed TimeExpr refusal through the
  eventual integrated validation path before genuine dispatch. This is a
  validator finding separate from the owner O-1 route gate.

## U1-B02 collaboration and source evolution

The existing context builder binds saved source and authorized candidates.
The V1 proposal, review and admission services pin revisions. The feedback
simulation in `product/prims/ui/common/feedback.py` is session-only.

In a separately authorized WP01/WP02/WP03 contract, persist authored
feedback in a batch targeting the exact proposal ID and revision, group,
and field path or evidence anchor. Bind the source, candidate basis and
feedback revision into separately disclosed context. Bind model
explanations, clarifications, inert candidate revisions and diffs to the
batch and its attempt. Restore the batch and reviewed base after restart.
Refuse current application when the source, proposal, target or authority
changes and retain only authorized historical evidence. Explicit
application goes through a validated edit or re-proposal. A material change
invalidates the old approval.

An original-source correction creates a revision and preserves the
original pin and receipt. A late factual supplement is an independent
source with an explicitly typed target link and distinct observation and
recorded times. A changed interpretation is a proposal/review revision
bound to supporting evidence. Correcting an admitted object uses
`revise_record` in `product/prims/service/records.py`, or a separately
authorized compensating change with historical traceability. Feedback
becomes new factual evidence only after lawful capture as its own source.

**B01-SC-01** remains open. WP01/WP03 should coordinate the correction,
review and admission boundaries in `product/prims/service/capture.py`,
`product/prims/service/review.py` and `product/prims/service/admission.py`.
Check current source revision in approval, recovery and admission
transactions. Commit source correction and invalidation of unconsumed
old-source approvals atomically. Test correction before approval, approval
before correction before admission, both correction/admission commit
orders, and old approval recovery after restart. Lawfully committed
admission, original raw evidence and receipts remain historical.

## Verification and publication disposition

These are implementer results. Independent review and Owner acceptance are
pending. CPython 3.12.16 ran the synthetic checks without added dependencies.

| Check | Result |
| --- | --- |
| Offline transport tests | 18 passed on the implementation tree. |
| Exact A02 purity control | 8 passed using the baseline AI blobs and the unchanged purity test. |
| Candidate purity control | 5 passed, 3 failed. The failures reproduce on the committed candidate. |
| Combined regression | 1209 discovered (all 1191 retained plus 18). Corrected environment run in 153.953 s yielded 1203 passed, 5 failed and 1 skipped, with no errors. |
| Governance in its own process | 55 passed, including both committed-source checks that failed in the combined process. |
| Hard-link alias check | NOT_RUN. The existing test skipped because synthetic hard-link creation was unavailable. |
| Frozen identity | PASS. Schema digest `sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d` and historical receipt digest `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9`. |
| Context and readiness | Structural validation passed (30 requirements, 12 decisions, 19 tasks). DS-12 final planning, R1-I01 and R1-I02 reported no prerequisite holds. These checks assess structure and dependencies. |
| Existing CLI demo | PASS in the combined integration tests, which check for `DEMO_OK`. |

The first combined run also reported ten environment errors. The synthetic
scale test needed its lab-root variable, and the bundled runtime could not
initialize Tcl/Tk. An explicit synthetic lab root and an installed runtime
with Tcl/Tk cleared those errors. The two governance checks were rerun in
their own process to separate their combined-run result from the candidate
purity regression.

The three candidate failures in `test_purity.PurityTest` are
`test_only_allowlisted_standard_library_and_package_relative_imports`,
`test_no_second_canonical_serializer_or_digest_profile`, and
`test_no_ddl_provider_or_secret_artefacts`. They enforce the existing
package-wide boundary and flag the adapter's imports, transport JSON
serialization and HTTPS literal. The Claim puts the adapter inside that
package and excludes any existing test change. Project Control must resolve
that boundary before a publishable candidate can pass unchanged acceptance.
The implementation and this evidence were checkpointed separately on the
designated branch. The remote branch was left unpublished under the HOLD.

Elapsed effort for permission recovery, implementation, verification and
evidence was approximately 17 minutes. No real provider, credential,
disclosure or paid provider execution was used.

## S01 verification

**READY FOR TARGETED TRANSPORT PRIMITIVE ACCEPTANCE.** This is an implementer
checkpoint for independent review. Owner acceptance and integration are pending.

| Item | Exact identity |
| --- | --- |
| Authoritative main | `199bfa54158c1205d6fda5bc482cd4ff5f732da6`, tree `b9601bba3e7531232eeacc93f67916f941d1d10a`, Claim blob `9b650ecf8034e6d25bc488342617ad636309c206` |
| Governance-only merge | `9fa61087164ae4c95a1055583a87f93979ef4533`, tree `426533270564f712c1d418b26c4234ad939ae717` |
| Tested reconciliation | `3e4d3cd6bdd3c3880c157b638d6ded9debbea4fe`, tree `3f6e5cb53691c0cd74e83b103d83bb8b37a1abdb` |
| Preserved original evidence tip | `f4d7c521608f2551f71b4f0cd733a2066fb927c8`, tree `78bf5cf68f8de934782f80c1b7ec8d1d252dc40a` |

The reconciliation commit changes only `test_purity.py`. The earlier
implementation and 18 transport tests are byte-identical. All eight original
purity test IDs and their original rules remain active for the legacy modules.
The transport contract and manual codec also follow the original purity rules
and have explicit outbound package dependencies.

The exact `https_adapter.py` exceptions are deadline math and typing imports,
TLS policy construction with certificate and hostname verification, and the
HTTP incomplete-read exception without HTTP connection classes. The single
JSON serialization site formats the provider request envelope. The HTTPS
scheme literal belongs to the endpoint pattern. The bearer scheme and
credential-local references support the injected credential. The tests
constrain injected credential lookup, connection, POST and close to single
call sites and exercise the bounded-read path through the existing fakes.
They reject extra or looped POSTs, aliased effect calls, other network and I/O
capabilities, and runtime imports of the candidate. The existing scientific
serialization and digest checks still apply to the package.

### Combined governance diagnosis

Both context checks failed only after a Windows environment interaction.
`test_store_lifecycle.Genesis.test_dev_root_from_environment` uses
`patch.dict(os.environ)`, which clears and restores the process environment.
In one process, Git resolved HEAD before that test and exited 128 afterward,
reporting a missing `GIT_CONFIG_VALUE_0`. Both governance cases reproduced
their prior failures in that order. Running an empty environment patch also
reproduced the failure. The restored Python mapping still contained the
original empty value, while a child inheriting the native environment saw it
as absent. A child given the original identical environment explicitly
received the empty value and Git again resolved HEAD. The failure is
order-dependent through Windows subprocess environment state.

The complete regression used one driver across all six suites in their
original order. Each suite ran in a child process with the captured original
environment passed explicitly and an external synthetic lab root. The
governance suite ran after WP01 and both committed-source checks passed.
No governance tests or helper code were changed.

### Results

| Suite | Discovered | Passed | Skipped |
| --- | ---: | ---: | ---: |
| WP01 | 569 | 568 | 1 |
| WP02 | 510 | 510 | 0 |
| WP03 | 20 | 20 | 0 |
| Integration | 25 | 25 | 0 |
| Governance | 55 | 55 | 0 |
| WP06 | 35 | 35 | 0 |
| **Total** | **1214** | **1213** | **1** |

There were zero failures and zero errors in 258.359 s. The inventory contains
all 1191 baseline IDs, all 18 original transport IDs, and five new purity
boundary IDs. The 31 focused purity and transport checks passed before the
combined run. Frozen `wp01-i1/7` schema and historical receipt identity,
context validation and readiness checks, and the synthetic CLI demo passed.

The WP01 hard-link alias test was **NOT_RUN** in this run. A separate
synthetic link probe returned Windows `PermissionError` (WinError 5).
The hard-link PASS recorded for the earlier A02 review remains historical
evidence and is separate from this result.

A1-P01 route/egress and durable settlement design, WP02 F-1–F-5,
R01 O-1 malformed TimeExpr verification, owner gates O-1 and V-07, and
U1-B02/B01-SC-01 remain follow-up work. Provider activation, real data,
and RV-04/L2 are outside this checkpoint.

## RP01 verification

**READY FOR TARGETED INDEPENDENT R1-A1-A01-R02.** Project Control accepted
the independent R01 HOLD for A-R01-01. These repair results are implementer
evidence. Independent review of this revision is pending.

| Item | Commit | Tree |
| --- | --- | --- |
| R01 reviewed starting point | `ec11551ff848efecb36b8af901f1424686d513c3` | `f8354451b89d2cdb6f5544f927fafbbd7f7a716e` |
| Tested repair | `e330bb816035479f4fc1c75203ab97a7782f69c5` | `c39fe2b03f6570b962283b8be1c0ace9802d26bb` |

The live main pin was `199bfa54158c1205d6fda5bc482cd4ff5f732da6`
and the Claim blob was `9b650ecf8034e6d25bc488342617ad636309c206`.
The repair descends directly from the R01 reviewed starting point.

The HTTPS candidate profile now reads the reply body only after an HTTP 200
response. Other successful HTTP statuses return `response_rejected`
(`unsupported_success_status`) with `response_observed`, the observed
HTTP status, and no decoded proposal.
The status check follows deadline and HTTP error handling and precedes body
read or extraction. The injected exchange still makes one POST.

Two new injected-exchange test IDs cover complete HTTP 200 extraction and
refusal of HTTP 205 and 206 even with structurally valid provider bodies.
On the R01 production bytes, both negative subcases reproduced
`response_received`. With the repair, they preserve the attempt and
observed status, perform zero body reads, and issue one POST per exchange.

All 33 focused transport and purity tests passed. Discovery reconciled 1216
unique IDs, comprising the 1191 baseline IDs, 18 existing transport IDs,
five S01 boundary IDs, and two RP01 IDs. All eight original purity IDs are
included in the baseline.

The combined Windows regression used the S01 runner and its explicit
environment for each suite process. Results were 1215 passed, zero failures,
zero errors and one skip across 1216 tests in 257.391 s.
All 55 governance tests passed, including both committed-source checks.
The WP01 hard-link alias test was **NOT_RUN** in this run. The R01
hard-link NOT_RUN and the A02 result remain separate historical evidence.
Frozen `wp01-i1/7` identity, context and readiness checks, and the
synthetic CLI demo passed.

Route authorization, durable settlement, WP02 F-1–F-5, malformed TimeExpr
verification, O-1 and V-07 remain outside this repair.
