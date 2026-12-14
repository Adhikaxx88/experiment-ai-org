# Struktur repo pada T04

Slide 00.1 · [Keputusan per modul](migration.md) · [Pemilik dan dependency](roadmap.md#pembagian-tugas)

## Checkout T04

| Path | Fungsi | Penanggung jawab |
| --- | --- | --- |
| `compose.yaml`, `compose.dev.yaml`, `Dockerfile`, `.env.example` | Stack default, overlay dev, image FastAPI untuk fixture lama dan konfigurasi awal | Foundation |
| `pyproject.toml`, `uv.lock` | Dependency Python 3.12 dan revisi Deep Agents | Foundation |
| `frontend/` | Vite, React, TypeScript, Tailwind, aset, workspace live, client OpenAPI, Preview dan tes browser | Frontend |
| `backend/` | FastAPI, DB, model, pemeriksaan skema dan repositori produk | Backend |
| `contracts/`, `migration/` | Skema v1, generator, tipe TypeScript, dataclass lama, Alembic dan probe upgrade | Foundation |
| `services/cmd/`, `services/internal/health/` | Empat entry point Go dan handler health/readiness | Foundation |
| `services/internal/contracts/`, `services/internal/store/`, `worker/contracts/` | Validasi, tipe Go dan Python, transaksi dan outbox | Foundation |
| `services/internal/evidence/`, `services/internal/telemetry/`, `worker/telemetry/` | Audit, penyimpanan privat, logging dan korelasi trace | Foundation dan Backend |
| [services/internal/api/](../services/internal/api/), [contracts/openapi.yaml](../contracts/openapi.yaml) | REST, SSE, akses lokal, lease dan tes integrasi | Backend |
| `worker/service.py` | Proses Python dan probe ke Broker | Foundation |
| `worker/orchestrator/` | Scheduler LangGraph dan pengaturan runtime | Orchestrator |
| `worker/executor/`, `worker/evaluators/` | Worktree dan pemeriksaan kualitas | Executor |
| `worker/release/` | Syarat promosi serta adaptor integrasi artefak | Executor dan Reviewer |
| `worker/kb/` | Validasi embedding dimensi fixture | Knowledge |
| `orchestrator/`, `executor/` | Coordinator, runtime, adapter, import kompatibilitas, tes dan probe historis | Orchestrator dan Executor |
| `merge/`, `control/` | Harness Git, kontrol panggilan, watchdog polling dan tes | Control dan Reviewer |
| `gateway/` | Codex HTTP Bridge di `codex_bridge/` serta transport, budget dan trace untuk fixture LiteLLM | Gateway |
| `kb/` | Fixture Postgres, runtime web simulasi dan pemeriksaan isolasi | Knowledge |
| `tests/` | Entry point offline, kontrak reviewer, route fixture, tes Subscription Gateway dan layout | Reviewer |
| `benchmarks/` | Indeks empat benchmark T18–T21, belum ada runner | Benchmark |
| `docker/` | Build Go, worker dan migrasi serta pemantau source untuk dev. Bridge opt-in dan fixture terpisah | Foundation |
| `scripts/` | Inisialisasi environment, penerimaan T01, validasi dokumen dan bundle Git | Foundation dan PM |
| `docs/`, `archive/` | Spesifikasi aktif serta indeks bukti historis terpisah | PM |
| `AGENTS.md`, `CLAUDE.md` | Aturan kerja bersama dan rujukan agent | PM |

## Target lanjutan

- T06–T11 melengkapi gateway, Broker dan runner dengan provider, kuota, policy, identity, registry, approval dan adapter.
- T12–T17 melengkapi routing, graph komunikasi, domain pack, checkpoint, release, recovery, KB dan learning. Folder Python lama tetap dibutuhkan oleh fixture sampai paritas teruji.
- T18–T24 memisahkan adapter, domain, evaluasi, eksperimen dan tes end-to-end. Tidak ada service aktif yang diwakili folder kosong.

- Kandidat T06: `services/cmd/subscription-gateway/` entrypoint, `services/internal/providers/` HTTP jobs, Codex-only adapter, reservation journal, typed client dan tes; `docker/subscription-gateway.Dockerfile`, `compose.codex.yaml` opt-in dan `scripts/check_t06.py` fake Docker acceptance. Tidak ada runtime fallback ke bridge lama.
