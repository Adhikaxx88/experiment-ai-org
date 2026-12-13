# Execution progress T10–T24

## Current task

| Field | State |
| --- | --- |
| Task / status | T19 CRM-Agent-Bench. Native retail simulation, protected transactions and grading implemented. |
| Dependency | T18 [PR #31](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/31) merged at 49c2fb50078fd519bd7297d4122d05beead26afc. |
| Automated tests | [CI 49093733397](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49093733397) passed all six jobs on f3635290ffca1d1304d16ce4ef7200d13d4ade4f. The merge matches the tested tree. |
| Branch | feature/T19-crm-agent-bench, [PR #32](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/32). Tested implementation through 8b1a0ed3a25db227871f7812de561544e61177d8. |
| Manual | See [manual checklist](manual-verification.md). |
| Resume / next | Disposable Broker integration verified a denied cross-account mutation, one successful cart addition on replay and native strict success for the official commerce_cart_004 case under scripted actions. The official payments case rejected USD 1,000, debited USD 50 exactly once, preserved the third account and passed native order, argument, state and forbidden checks through the real Broker at 244b4adf23e350cf50290245551d2fed00a6414d. Verify current-head CI and CRM image build. T20 follows verified merge. |

## T19 design and reuse

Pin the Salesforce CRM-Agent-Bench frozen release 2.7.0, dataset 1.5.0, Git revision cdf4f2083b89acbe692a0a8fbf9fb840d5328029. Reuse the shared case API adapter, protected Runtime Broker dispatch and project/run action receipts. Keep task requirements and state checks on the evaluator side. Use the native commerce environment for operations and its native grading functions. Commit each authorized simulated state change once and reject cross-account effects. Preserve infrastructure failures as invalid results.

## T18 design and reuse

Reuse the T04 case submission API, its idempotency key and T12 case execution. Select pinned official coding and bargaining YAML from a trusted checkout. Separate public case instructions from evaluator data. Use a fresh workspace for each trial. Preserve native evaluator metrics and reference evidence for each trial. Route judge requests through the authorized Codex Gateway. An unavailable judge or malformed evaluation invalidates the result.

## T17 design and reuse

Reuse the strict Go policy loader and evaluator, project-scoped API owner sessions, IAM human membership and verified action receipts. Keep proposals, evaluation cases and activation history distinct. Protect regression and holdout inputs from proposing agents. Evaluate candidates against both partitions, fence promotion by active base and digest and require a separate current owner decision for each promotion or rollback. Apply active policy at sensitive dispatch. Test only synthetic changes on disposable databases.

## T16 design and reuse

Use pgvector on new tables with explicit project, tenant, access scope and expiry. Preserve historical three-dimensional fixture tables. Use a local, checksum-pinned word vector model with normalized chunk embeddings. Reuse Broker authentication, immutable input binding, policy and quota before KB operations. Restrict candidate rows before cosine ranking or prompt construction. Use document IDs, versions, source and checksums as provenance. Treat all document text as untrusted data. Verify deletion and pg_dump restore with a disposable database.

## T15 design and reuse

Use a separately runnable supervisor and persist watch state in PostgreSQL. Record an incident and block further dispatch before attempting cancellation. Use the existing authenticated Gateway cancel client and process-group termination, and the Broker's readback reconciliation. A lost external reference or absent receipt remains in NEEDS_REVIEW until independent reconciliation. Restore T12 worker progress from its durable checkpoint. Preserve the historical control fixture for compatibility.

## T14 design and reuse

Reuse the existing quality loop's one additional attempt per tier and merge queue's dependency order and tested-revision gate. Keep the legacy calculator verifier confined to its existing callers. Bind independent verifier verdicts and release authorization to immutable candidate contents and actual source receipts. Release only after current authorization and exact-artifact checks. Preserve evaluator failures and uncertain execution as review states. Use disposable targets for integration tests.

## T13 design and reuse

Keep communication membership, topology and message persistence separate from scheduling dependencies. Use existing authenticated Broker actions and immutable inputs to bind sender, receiver, task, expiry and evidence. Use project/run keys, immutable envelopes and a unique handoff record for a task. An ACK records receipt of context without starting a second execution. Use T12 task IDs and existing evidence receipts to correlate handoffs. Operate offline.

## T12 design and reuse

Use a validated graph of case-specific tasks. Resolve assignments against the authorized agent catalogue and reject cyclic, duplicate, unknown or unassignable tasks before scheduling. Keep checkpoint and task leases durable. Use a deterministic task/action identifier for retries and recover uncertain dispatch via receipt inspection. Model traffic follows T10 Broker and the Codex Gateway. Reuse LangGraph, the legacy scheduler's topological sort semantics and quota boundaries. Keep fixture-only legacy coordinator and OpenAI-compatible test server out of production routing. Verified the locked Deep Agents revision and imports for LangGraph StateGraph and PostgresSaver in the offline build environment.

## T10 verified result

[PR #23](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/23) merged at 08bfb6a501610d1b1df3271e2ba9eb84c7d2eb2e. All four [CI jobs](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49077223030) passed on 5133529a14b4c29c023b701eb1b82473000ac2ff. The merge and tested head have identical trees. The broker PostgreSQL test confirmed one order and one receipt after four concurrent dispatch attempts. T10-M01 remains pending.

## T11 design and reuse

Use the T10 Broker to validate a scoped grant before starting a sandbox operation. Give each task a detached Git worktree pinned to a trusted revision. Reuse the legacy worktree convention while keeping legacy callers intact. Expose only declared input files and validated output artifacts to guest code. A guest receives no host filesystem, socket, process or network handles. Enforce a memory budget, execution deadline and CPU bound before accepting untrusted work. Use a versioned manifest and typed tools for coding and simulated business cases. Verify domain outputs separately. Require two concurrent workspace tests, limit and denial tests, cleanup checks and Broker entry-point tests.

## T07 corrective result

[PR #22](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/22) menambahkan provisioning operator dan journal receipt untuk rekonsiliasi tanpa redispatch. Perubahan mencakup cmd/broker, providers, fixture kuota dan dokumentasi. Merge efddf85b93e221ca5ac12ff1658cc066b02fc45b. [CI 49074791838](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49074791838).
