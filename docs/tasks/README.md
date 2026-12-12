# Pembagian tugas migrasi

Gunakan [roadmap](../roadmap.md) untuk tanggal, dependensi dan kriteria selesai. Tabel ini memetakan area kerja yang dituju dalam PDF. Sebagian folder baru akan dibuat saat port modul terkait. Periksa [matriks reuse](../migration/reuse-matrix.md) sebelum mengubah implementasi.

| Task | Slide | Penanggung jawab | Lokasi dan catatan implementasi |
| --- | --- | --- | --- |
| T00 | 00, 00.1 | PM + Foundation + Reviewer | `docs/migration/`, PR ke develop |
| T01 | 02 | Foundation | compose.yaml, `docker/`, `services/`, `worker/`, `frontend/`, `contracts/`, `migration/` |
| T02 | 03 | Foundation | `contracts/`, `migration/`, `services/internal/store/`, `worker/contracts/` |
| T03 | 04 | Foundation + Backend | `services/internal/evidence/`, `worker/telemetry/`, `migration/` |
| T04 | 05 | Backend Agent | `services/cmd/api/`, `services/internal/api/`, `contracts/openapi.yaml` |
| T05 | 06 | Frontend Agent | `frontend/src/`, `frontend/tests/`, generated TypeScript API client |
| T06 | 07 | Gateway Agent | `services/cmd/subscription-gateway/`, `services/internal/providers/` |
| T07 | 08 | Gateway + Broker Agent | `services/internal/quota/`, `services/internal/providers/`, PostgreSQL quota ledger |
| T08 | 09 | Governance Agent | `services/internal/policy/`, `policies/`, `contracts/policy.schema.json` |
| T09 | 10 | Governance + Backend Agent | `services/internal/identity/`, `services/internal/registry/` |
| T10 | 11 | Governance Agent | `services/cmd/broker/`, `services/internal/broker/`, `approvals/` |
| T11 | 12 | Executor Agent | `worker/executor/`, `worker/domains/`, `services/cmd/sandbox-runner/` |
| T12 | 13 | Orchestrator Agent | `worker/orchestrator/`, `worker/routing/`, reuse coordinator.py + scheduler.py after audit |
| T13 | 14 | Orchestrator Agent | `worker/orchestrator/graph/`, `contracts/message.schema.json` |
| T14 | 15 | Executor + Reviewer Agent | `worker/evaluators/`, `worker/release/`, reuse executor/quality.py and merge/t15.py, t19.py |
| T15 | 16 | Control Agent | `services/internal/control/`, `worker/recovery/`, `worker/checkpoints/`, reuse control/t16.py if compatible |
| T16 | 17 | Knowledge Agent | `worker/kb/`, `worker/domains/data/`, `services/internal/data/`, reuse kb/ and pgvector schema |
| T17 | 18 | Governance + Knowledge Agent | `services/internal/change/`, `worker/learning/` |
| T18 | 19 | Benchmark Agent | `benchmarks/core/`, `benchmarks/marble/`, `docker/bench/` |
| T19 | 20 | Benchmark + Domain Agent | `benchmarks/crm_agent_bench/`, `worker/domains/customer_ops/` |
| T20 | 21 | Benchmark + Domain Agent | `benchmarks/handbook/`, `worker/domains/office/` |
| T21 | 22 | Benchmark + Governance Agent | `benchmarks/agentdojo/`, `worker/domains/agentdojo/` |
| T22 | 23 | Evaluation Agent | `benchmarks/evaluation/`, `contracts/evaluation.schema.json` |
| T23 | 24 | Benchmark + Reviewer | `benchmarks/experiments/`, `docs/evaluation.md` |
| T24 | 25–26 | PM + Reviewer + Module Owners | `docs/README.md`, `docs/tasks/`, `tests/e2e/`, CI configuration, dependency tracker |

## Alur review

1. Buat satu branch `feature/Txx-short-name` dari `develop` di worktree terisolasi. Periksa kode, ajukan reuse atau gap dan sepakati area bersama owner atau PM. Foundation memegang kontrak dan migrasi.
2. Sertakan ringkasan, file yang berubah, dampak kontrak dan migrasi, perintah tes beserta hasil aktual, screenshot UI bila relevan, keterbatasan dan langkah rollback dalam PR.
3. Catat DONE, BLOCKED atau NEEDS DECISION dengan bukti. Reviewer memeriksa dependensi dan hasil sebelum integrasi. Hanya PR rilis yang disetujui owner dari `develop` yang boleh masuk `main`.
