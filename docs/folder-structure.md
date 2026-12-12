# Struktur repo sesudah T00

Slide 00.1 · [Keputusan per modul](migration.md) · [Pemilik dan dependency](roadmap.md#pembagian-tugas)

## Checkout T00

| Path | Fungsi | Penanggung jawab |
| --- | --- | --- |
| `compose.yaml`, `Dockerfile`, `.env.example` | Stack lokal, image FastAPI dan konfigurasi awal | Foundation |
| `pyproject.toml`, `uv.lock` | Dependency Python 3.12 dan revisi Deep Agents | Foundation |
| `frontend/` | Vite, React, TypeScript, Tailwind, aset, Preview dan client fixture | Frontend |
| `backend/` | FastAPI, DB, model, pemeriksaan skema dan repositori produk | Backend |
| `contracts/`, `migration/` | Dataclass lintas modul, Alembic, SQL, probe upgrade | Foundation |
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
| `docker/` | Konfigurasi terpisah di `codex-bridge/` serta fixture Compose historis | Foundation |
| `scripts/` | Inisialisasi environment serta validasi dokumentasi dan bundle Git | Foundation dan PM |
| `docs/`, `archive/` | Spesifikasi aktif serta indeks bukti historis terpisah | PM |
| `AGENTS.md`, `CLAUDE.md` | Aturan kerja bersama dan rujukan agent | PM |

## Target lanjutan

- T01–T04 membuat `services/cmd/api/`, `services/internal/api/`, `store/` dan `evidence/` di bawah `services/internal/` saat implementasi Go dimulai.
- T06–T11 menambah `services/cmd/subscription-gateway/`, `broker/` dan `sandbox-runner/` di bawah `services/cmd/` beserta provider, quota, policy, identity, registry, approval dan adapter.
- T12–T17 melengkapi routing, graph komunikasi, domain pack, checkpoint, release, recovery, KB dan learning. Folder Python lama tetap dibutuhkan oleh fixture sampai paritas teruji.
- T18–T24 memisahkan adapter, domain, evaluasi, eksperimen dan tes end-to-end. Tidak ada service aktif yang diwakili folder kosong.
