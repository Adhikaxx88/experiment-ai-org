# Execution progress T10–T24

## Current task

| Field | State |
| --- | --- |
| Task / status | T12 Orchestrator, Planner & Scheduler. Deep Agents and LangGraph planning, scoped Broker model adapter, task DAG registration, worker CLI, durable leases and parallel scheduler implemented. Hosted CI and recovery review pending. |
| Dependency | T11 [PR #24](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/24) merged to develop at a04ce141e5740075e5bf76102bacb13cec0c2780. |
| Branch | feature/T12-orchestrator, [draft PR #25](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/25), implementation head a1effcec125e1b82470587b0578b44a114d6cbc5. |
| Automated evidence | T11 [CI 49079936412](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49079936412) passed all four jobs on aab6836b96027b81a7e2b697fb340a3f37633bea. The merge contains zero file differences against that head. |
| Manual / blockers | [Owner-local checks](manual-verification.md) remain pending. No live model authorization. |
| Resume / next | Six offline tests passed, including CLI restart. Native PostgreSQL acceptance verified the case goal, model quota and task dependency persistence. Review lost planning response recovery and exact-head CI before merge. T13 follows verified T12 merge. |

## T12 design and reuse

Use a validated graph of case-specific tasks. Resolve assignments against the authorized agent catalogue and reject cyclic, duplicate, unknown or unassignable tasks before scheduling. Keep checkpoint and task leases durable. Use a deterministic task/action identifier for retries and recover uncertain dispatch via receipt inspection. Model traffic follows T10 Broker and the Codex Gateway. Reuse LangGraph, the legacy scheduler's topological sort semantics and quota boundaries. Keep fixture-only legacy coordinator and OpenAI-compatible test server out of production routing. Verified the locked Deep Agents revision and imports for LangGraph StateGraph and PostgresSaver in the offline build environment.

## T10 verified result

[PR #23](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/23) merged at 08bfb6a501610d1b1df3271e2ba9eb84c7d2eb2e. All four [CI jobs](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49077223030) passed on 5133529a14b4c29c023b701eb1b82473000ac2ff. The merge and tested head have identical trees. The broker PostgreSQL test confirmed one order and one receipt after four concurrent dispatch attempts. T10-M01 remains pending.

## T11 design and reuse

Use the T10 Broker to validate a scoped grant before starting a sandbox operation. Give each task a detached Git worktree pinned to a trusted revision. Reuse the legacy worktree convention while keeping legacy callers intact. Expose only declared input files and validated output artifacts to guest code. A guest receives no host filesystem, socket, process or network handles. Enforce a memory budget, execution deadline and CPU bound before accepting untrusted work. Use a versioned manifest and typed tools for coding and simulated business cases. Verify domain outputs separately. Require two concurrent workspace tests, limit and denial tests, cleanup checks and Broker entry-point tests.

## T07 corrective result

[PR #22](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/22) menambahkan provisioning operator dan journal receipt untuk rekonsiliasi tanpa redispatch. Perubahan mencakup cmd/broker, providers, fixture kuota dan dokumentasi. Merge efddf85b93e221ca5ac12ff1658cc066b02fc45b. [CI 49074791838](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49074791838).
