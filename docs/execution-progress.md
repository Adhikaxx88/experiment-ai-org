# Execution progress T10–T24

## Current task

| Field | State |
| --- | --- |
| Current task | T11 Sandbox & Domain Pack |
| Status | Broker routes two typed capabilities into a single-threaded WASI guest in a private detached Git worktree. Independent output validation precedes receipt. Local PostgreSQL race and isolation tests passed. Hosted CI pending. |
| Dependency | T10 merged into develop at 08bfb6a501610d1b1df3271e2ba9eb84c7d2eb2e. |
| Branch | feature/T11-sandbox-domain-pack |
| Head / PR / merge | [Draft PR #24](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/24), implementation head cebc020464bfb2181a4c76b6bc987f0944421d66. Starting revision 08bfb6a501610d1b1df3271e2ba9eb84c7d2eb2e. No T11 merge. |
| Automated tests | PostgreSQL race tests passed for broker (10.646s), sandboxrunner (10.172s) and domain tools (1.023s). Bad grants produced zero receipts. Replays retained one receipt. Guest could not read or overwrite host sentinel or connect to host listener. Memory exhaustion and deadline tests passed. Current-head hosted CI required. |
| Manual verification | See [manual verification](manual-verification.md). |
| Blockers | None identified at design checkpoint. Live execution disabled. |
| Next / resume | Inspect current T11 branch and PR. Verify hosted Compose and regression checks on the current head, then merge and compare trees before starting T12. |

## T10 verified result

[PR #23](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/23) merged at 08bfb6a501610d1b1df3271e2ba9eb84c7d2eb2e. All four [CI jobs](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49077223030) passed on 5133529a14b4c29c023b701eb1b82473000ac2ff. The merge and tested head have identical trees. The broker PostgreSQL test confirmed one order and one receipt after four concurrent dispatch attempts. T10-M01 remains pending.

## T11 design and reuse

Use the T10 Broker to validate a scoped grant before starting a sandbox operation. Give each task a detached Git worktree pinned to a trusted revision. Reuse the legacy worktree convention while keeping legacy callers intact. Expose only declared input files and validated output artifacts to guest code. A guest receives no host filesystem, socket, process or network handles. Enforce a memory budget, execution deadline and CPU bound before accepting untrusted work. Use a versioned manifest and typed tools for coding and simulated business cases. Verify domain outputs separately. Require two concurrent workspace tests, limit and denial tests, cleanup checks and Broker entry-point tests.

## T07 corrective result

[PR #22](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/22) menambahkan provisioning operator dan journal receipt untuk rekonsiliasi tanpa redispatch. Perubahan mencakup cmd/broker, providers, fixture kuota dan dokumentasi. Merge efddf85b93e221ca5ac12ff1658cc066b02fc45b. [CI 49074791838](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49074791838).
