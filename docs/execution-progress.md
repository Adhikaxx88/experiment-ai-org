# Execution progress T10–T24

## Current task

| Field | State |
| --- | --- |
| Task / status | T13 Agent Communication. Message and ACK operations implemented and tested against disposable PostgreSQL. |
| Dependency | T12 [PR #25](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/25) merged to develop at 3bb821dcb951ce09a338389909bf550afab9b807. |
| Automated evidence | [CI 49082328318](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49082328318) passed all four jobs on d6ef133b53c390ac8ccb6b9e086836656a202ac1. Merge tree matches tested head. |
| Branch | feature/T13-agent-communication, [PR #26](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/26), implementation tested at ea95a63f80e9933fb904734f47032673bdd9431d. No T13 merge. |
| Manual | See [manual checklist](manual-verification.md). |
| Resume / next | Verify replay readback and hosted current-head checks before merge. T14 follows verified T13 merge. |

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
