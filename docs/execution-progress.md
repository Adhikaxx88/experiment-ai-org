# Execution progress T10–T24

## Current task

| Field | State |
| --- | --- |
| Task / status | T17 Governed Learning & Policy Lifecycle. Implementation under review. |
| Dependency | T16 [PR #29](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/29) merged at 45a7eca96e851ba49c773aa1237a8b50adee3dd6. |
| Automated tests | [CI 49089150354](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49089150354) passed five jobs on 4751844801e3e716aead0d216906d1dad3a2f5c0 including real local model and PostgreSQL restore. Merge matches tested tree. |
| Branch | feature/T17-governed-learning, [PR #30](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/30). |
| Manual | See [manual checklist](manual-verification.md). |
| Resume / next | Authenticated lifecycle test and full Broker race suite passed locally on the implementation published at e492d771f5888886c2c617e0cac93025d7f6f6d9. Verify all five current-head CI jobs and merge SHA. T18 follows verified merge. |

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
