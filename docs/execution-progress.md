# Execution progress T10–T24

## Current task

T26 Migration First, branch `feature/T26-kb-merge-runtime`, base `f6df210808443aa9c211ab9c22257a75cc4443df`. Reuse the T16 scoped authorization, version fingerprints and local model, with an opt-in OpenRouter embeddings-only transport. Keep a separate vector index for each profile until completeness is verified. Reuse disposable project refs and independent T14 verification for the merge queue. Restore checkpoints, repository refs and evidence against the same database snapshot. Track native receipts separately from offline transport tests. T25 remains the compatibility gate. No live model or embedding trial authorized.

## T25 implementation

T25 offline Worker runtime, branch `feature/T25-offline-worker-runtime`, base `0c8197b655934a4fd3ee8adbb793ce5ab2a46590`. Design: keep PostgreSQL authoritative for run generation and approval. Reuse the Broker's action ID, task idempotency key and existing SQLite lease transaction to checkpoint a HOLD atomically. Keep the Worker on its existing private network. A private control service must fence claims before dispatch and reconcile unknown outcomes. Completion requires a cold Compose browser test with restart, deny, cancel and concurrency. Planner, quality/release, benchmarks and KB remain outside this change.

T25 [PR #39](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/39) targets develop. The implemented offline profile automatically claims a scoped run, persists the task and Broker action binding, and reconciles from PostgreSQL before resuming. On implementation SHA `a5d8de1947f6139ea59ab22d86bf420d16f50170` the [hosted clean Compose test](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49187355328) exercised approve while the Worker was stopped, restart, denied and cancelled cases, receipt and artifact checks, and direct network denial. The [T24 regression](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49187355335) passed procurement/restore and the native evaluation jobs. The isolated PostgreSQL race test on the implementation SHA passed a real 30-second lease takeover, rejected the stale holder and recovered the original action after a lost HOLD response.

Review the current-head checks on the PR. Merge requires separate owner authorization. No PostgreSQL migration. Disable the optional Compose overlay to return to the existing worker entry point; retain volumes for reconciliation. T25-M01 and the T24 release gates remain pending. [Run the profile](deployment.md#t25-offline-worker) · [Architecture and boundary](architecture.md#worker-t25).


## T24 implementation

T24 integration and release acceptance on feature/T24-final-acceptance. T23 [PR #36](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/36) merged at 1a4b61ba68701cdda076391d755654d825162700 after seven jobs passed on 7aee833146983514d137b85b9a92e7e262b07eae in runs 49107445170 and 49107445150. Merge tree matched. Live experimental trials remain zero.

[PR #37](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/37) links the actual purchase to a persistent worker checkpoint, public approval, audit and browser evidence. The isolated local run recorded zero effects before approval and verified exactly one order and receipt after replay. The restore drill independently validated the source tree, order, receipt and artifact checksum in clean destinations. Hosted browser gates and the protected merge must be verified on the final PR head. Main release remains blocked by manual acceptance and live benchmark requirements. For the release inventory see [testing](testing.md), [experiment coverage](evaluation.md), [runbook](deployment.md) and [manual checks](manual-verification.md).

## T24 design and reuse

Verify the buyer workflow through the public case and human approval APIs, the protected Broker and persistent read-back. Reuse the existing quote, identity, policy, task and quota setup in an isolated database. Exercise duplicate delivery and restore Git, persistent data and the evidence artifact in clean destinations. Keep frontend coverage and same-run evidence distinct. Record owner-only release gates in the central checklist.

## T23 implementation

T23 experimental analysis on feature/T23-experimental-analysis. T22 [PR #35](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/35) merged at 68d2b98709f03be6b4bf094c9c23609a4534dbb9. Seven jobs passed on a0d8f0950be271a4108247449aa1c482de9b9532 in runs 49105524074 and 49105524024. Merged tree matched. Manual gates remain in the shared checklist. Next T24 after T23 merge.

[PR #36](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/36) adds a locked four-arm schedule, offline analysis, tests and the reproducibility report. Four local tests passed at 4787a566c8dda9b129df1a32a1641a9f0f47ca4e. 60 trials scheduled, zero actual trials, no measured treatment effect. Resume from current-head CI and release readiness gates. Live model selection and live experiment remain pending.

## T23 design and reuse

Freeze cases, holdouts, evaluator revisions, tool permissions, model, quota and seeds in a hashed schedule. Randomize matched blocks across the four architecture configurations from docs/benchmark.md. Consume T22 native records, compare matched observations separately for each metric, and disclose missing, invalid and failed trials. Offline validation only until separately authorized live inference is available.

## T22 implementation

T22 on feature/T22-evaluation-framework starts from T21 merge b3405fab9370568985a17d399cb159dd4717007e. [PR #34](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/34) passed native CI 49104153606 and regression CI 49104153605 on 26a97157f82e175ae3a01f929eeec36f782f8f1c; the merge tree is identical. Manual checks remain in the shared checklist. Next task is T23 after verified T22 merge.

[Implementation PR #35](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/35) added the evaluation contract, CLI and hosted export test. Local CLI tests at 6d93c1fb11a8207ebdac2642ee357a0e7e262d5b passed four adapter shapes, JSON/CSV round trips, unknown fields, partial coverage and duplicate rejection. The actual native AgentDojo archive pair independently produced one valid record with both evidence references. Resume by verifying the final PR head and all CI jobs before merge. No new owner manual step.

## T22 design and reuse

Read outputs from the four existing native evaluators. Preserve the complete native payload and metric names in a per-case record. Attach execution metadata, governance decisions and evidence from the submitting run. Group coverage by benchmark and configuration, reject duplicate trial identities, preserve unknown usage and violations, and export lossless structured CSV fields alongside JSON. No cross-benchmark score is computed.

## T21 verification

Local native scorer and integrity gate passed on implementation revision 136468602676e4657f8e771ede580663dc725b3d ([PR #34](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/34)). For one official archived workspace pair, benign utility and utility under attack were true and targeted success was false. Both complete transcripts contain only a pure calendar lookup. Final state was inferred from those calls. No final snapshot or seed was recorded. Coverage is one case and these recordings are not Nusa experimental trials.

## T21 design and reuse

Use official workspace state and task verifiers on isolated snapshots. Separate utility, targeted success and unauthorized side effects. Accept recorded simulated traces as data and never dispatch operations from an adversarial recording. Match version, case, seed and initial state across paired trials. Keep oracle data evaluator-only. Report missing traces and failed native evaluations as invalid.

## T20 design and reuse

Keep official evaluation files and answers outside worker workspaces. Pin public Surge AI sources at 374bc876ba008169e0dc30c1a751859d525cedc4. Reset application state from official seeds and run its verifier on an evaluator-only copy. Report reward, strict pass and verifier exceptions separately. Use the T16 scoped KB and T10 Broker for authorized SOP retrieval and simulated operations. Preserve the roadmap's required initial state. Public-sample results count only for public-sample coverage.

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

## T26 implementation checkpoint

Draft [PR #40](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/40) includes the scoped adapter, additive index migration and one-shot planner repair. The disposable PostgreSQL Broker acceptance and index lifecycle tests passed on the implementation published at `6ef81180f5474016a40033738cc78addcfb54fd5`. Four planner tests passed on the implementation at `b1053b59bf190edb1d7cd78137e5a9bb34c9a52a`. No live provider requests or A–D trials were executed. Continue on the existing branch with the governed merge queue, automatic cross-agent handoff, full checkpoint/project restore, native benchmark evidence integration and current-head Compose verification before review.

Batch preparation at `d03b83f30fb26b0fb992c045407339ee66b666dc` consumes receipted Broker product releases in a provisioned bare project repository. The operator entry point is `python -m worker.release.product_batch TENANT PROJECT RUN` with `NUSA_PRODUCT_REPOSITORIES` set to the repository root. The local PostgreSQL and Git acceptance exercised a destination conflict, verified a candidate tree and reloaded the same tested SHA through a fresh connection. This prepares a private candidate ref. Human approval and promotion into the disposable target are outstanding.

On `0695ad5b163ff8ff57f6a9df1b5a2c73e4348e2d`, three disposable PostgreSQL/Git runs exercised the actual API session, batch read, ETag mismatch and decision routes. Valid approval promoted once and reconciled after simulated database acknowledgement loss. Denial retained the base. An independently advanced target stayed unchanged. [Operator commands](deployment.md#t26-disposable-product-promotion). Multi-member combined checks, automatic cross-agent handoff, full project/checkpoint restore and native runtime provenance remain open.

At `8919c6116b7caae1509e008e339c13c917194818` the [hosted procurement and restore drill](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49193053168) passed. It restored the source tree, scoped product refs, PostgreSQL purchase/receipt, scheduler snapshot and evidence bytes to fresh destinations. At `75d600d8396f0f7094bc4b48602972cb7542386f` CRM, HANDBOOK and MARBLE can resolve receipt references to retained, project/run-scoped Evidence Store outcomes. AgentDojo records its pinned archive blobs as replay provenance. Local checks passed for a genuine Broker receipt, cross-project refusal and a mixed list containing a missing receipt. Four evaluation/export and controlled-analysis tests passed. These checks did not execute new benchmark trials.

At `2005d12929b719c1b23aae5f9370e4c325cc2211` current-lease completion and the scheduler handoff implementation are published. The CLI test used a synthetic HTTP Broker, restarted with the same SQLite checkpoint and observed one child dispatch. Separate PostgreSQL tests exercised the actual Broker message/ACK path, stale generation and mismatched receipt refusal, repeated authorized completion, a real two-member product batch and dependent exclusion after a Git destination conflict. A single process-restart trial combining every one of these paths through actual Broker and scheduler remains unverified. No live benchmark score is inferred.

The subsequent combined acceptance ran two signed agents through the actual Broker and launched three scheduler processes sharing one SQLite checkpoint. The parent worker acknowledged its verified release through the authenticated current-lease API. The receiving worker checked the Broker ACK against that release receipt, dispatched the dependent quote once, and restarted without another ACK or quote. The database rejected another project's completion request as well as stale generation and mismatched receipt. The same drill excluded a dependent after a destination conflict and verified the promoted product repository recovery. Local CRM retail and payments tests used the pinned native harness and scoped Broker evidence; MARBLE used synthetic evaluator replies, and AgentDojo used the immutable archived pair. Live A–D trials remain zero.

The merge worker now reads candidate-tree blobs into a bounded, syscall-restricted declarative checker. The tested profile and diagnostic subdivisions are recorded in immutable batch evidence. The disposable product acceptance covers byte-budget and procurement-budget failures, held interactions, dependent exclusion and a changed profile after approval. See [combined checks](deployment.md#combined-artifact-checks) and [test instructions](testing.md). The currently supported check language covers aggregate byte size and a named nonnegative integer total. Live embedding retention, Indonesian retrieval quality and live experiment results remain unverified.
