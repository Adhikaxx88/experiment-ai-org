# Nusa AI Organization · T27 JMIS

The repository root implements the JMIS v0.3 research harness. No containers, Go API, React UI,
Postgres, Codex CLI, KB, embeddings, or previous benchmark adapters are used. GitHub Actions
workflows for the old stack are not part of this tree. Legacy code and CI remain retrievable at
[the T26 revision](https://github.com/Adhikaxx88/Nusa-AI-Organization/tree/c9fa6897d879396a2fbdeacbaf3c51f2536f2ef5).

Read the [T27 status and pilot gates](docs/t27-jmis-experiment.md).

## Offline smoke (W04)

From the root of a checkout of this branch:

```sh
uv sync --locked
uv run --locked python -m harness.validate task_set/W04
uv run --locked pytest -q
uv run --locked python -m harness.run --workflow W04 --setup gate_all --rep 1 --k 3 --human-cost 5 --run-dir runs/w04-gate-all --offline --plant
```

W04 here is a **synthetic reconstruction** of the published viewer, not the reviewed Task_Set.
It preserves the two goods receipts, an omitted receipt in step 3, the discount, and the approve/hold
contrast. Internal schemas, source records and grading rules are illustrative. Fixture results are
not research evidence. No payment service or actual payment is involved.

## Decisions and scope

- Six conditions share the same engine. Gate-dependent ties use authored topological order;
  W04 gates S1/S2, not S3.
- Draft interpretation: k is a shared **total** attempt ceiling per step. Failed validation retries
  on the same worker; a panel rejection escalates where supported. Gate end uses one panel,
  then redoes the earliest flagged step and its transitive dependents with the remaining attempts.
  These choices must be confirmed and frozen during the pilot.
- The scorer sees hidden rules and the exception oracle. Workers get their allowed records and
  accepted dependency outputs. An exception releases the substituted output only to steps that
  depend on it, as prescribed by the study; never sends the answer key as a tool or prompt.
- LangGraph uses a SQLite checkpointer. A separate SQLite journal records each completed call and refuses automatic replay after an ambiguous dispatch.
  Use a private run directory and keep transcripts and outputs out of Git. JSONL is an offline
  export of the evidence; rerunning the same manifest reuses completed calls.

## Before a 1:1 pilot

Import the authored W01–W05 Task_Set (including original check definitions, records and oracle),
review/freeze it and replace the smoke fixture. Pin exact OpenRouter models, serving hosts and settings;
verify reliable telemetry and structured responses and enforce the study's credit/cost cap before any
live run. The CLI blocks all live runs until a study budget guard is verified. The OpenRouter adapter is exercised with an in-memory mock only. No real keys are loaded during offline tests.
The LangChain adapter and LangGraph live entry point use the committed uv lock and still need provider contract tests
and an explicitly authorized live pilot. Remaining work: production-grade budget enforcement,
partial/error call accounting, per-call normalized JSONL audit, verifier comparison, confirmatory dataset, and preregistered R
analysis and calibrated H4 simulation. This first PR is not a claim of full 1:1 acceptance.
