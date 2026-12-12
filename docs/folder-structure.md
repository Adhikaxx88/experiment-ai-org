# Struktur folder Nusagent

Snapshot: `main` pada `a70b996`. Peta ini memakai tree Git dan pembacaan source serta test, bukan hasil menjalankan stack.

| Status | Arti |
| --- | --- |
| implemented | Terhubung ke stack normal dan punya test atau healthcheck yang relevan. |
| fixture | Terbukti di kode fixture atau harness dengan data/fake provider. |
| stubbed | Placeholder, simulasi, atau respons sampel. |
| missing | Diharapkan, tetapi kodenya tidak ditemukan pada snapshot. |

`unverified` menandai fakta yang tidak bisa dikonfirmasi, bukan status tambahan. Untuk dokumen dan file konfigurasi, status merujuk pada komponen yang mereka jelaskan atau sambungkan, bukan klaim bahwa teksnya bisa dijalankan.

## Stack normal dan kontrak

| Area | Komponen / owner | Tujuan dan file kunci | Status |
| --- | --- | --- | --- |
| `backend/` | Foundation untuk skeleton backend, menurut `AGENTS.md` | `backend/agent.py` mendaftarkan health dan readiness. `backend/database.py` membentuk URL database; `backend/models.py` memetakan model core. Healthcheck stack ada di `compose.yaml`. | implemented |
| `backend/`, registry project | Foundation untuk skeleton; owner spesifik registry: unverified (`AGENTS.md` tidak merinci) | `backend/project_repos.py` (`resolve_project_repo`) mencari `Project` berdasarkan UUID dan memvalidasi checkout Git. `backend/test_project_repos.py` menguji path dan project. Resolver bukan route; `backend/agent.py` tidak memanggilnya. | fixture |
| `frontend/`, shell dan koneksi | KB + Frontend (`AGENTS.md`) | `frontend/index.html` memuat entrypoint; `frontend/src/main.tsx` (`BackendStatusLabel`) membaca health. `frontend/vite.config.ts` meneruskan `/api/`. `frontend/Dockerfile` memakai `npm ci` dan start Vite; `compose.yaml` mengecek proxy health. | implemented |
| `frontend/`, workspace Preview | KB + Frontend (`AGENTS.md`) | `frontend/src/main.tsx` dan `frontend/src/preview.ts` mensimulasikan run dan menyimpan riwayat di browser. `frontend/src/knowledge-base.tsx`, `frontend/src/project-picker.tsx`, `frontend/src/run-progress.tsx`, dan `frontend/src/run-result.tsx` merender tiga panel kerja dan pemilih project. `frontend/src/bot.test.mjs` menguji tampilan presenter, bukan eksekusi backend. | stubbed |
| `contracts/` | Foundation (`AGENTS.md`) | `contracts/__init__.py` mendefinisikan `RunRecord`, `Subtask`, `Attempt`, dan `Tier`. Kontrak dipakai harness (contoh `docker/fixtures/calculator_agent.py`, diperiksa oleh `docker/fixtures/calculator_probe.py`); root image hanya menyalin `backend/` (`Dockerfile`). | fixture |
| `migration/` | Foundation (`AGENTS.md`) | `migration/upgrade.py` menyiapkan database dan role. Di bawah advisory lock, job memasang dan memverifikasi `vector` dan `btree_gist` sebelum menjalankan Alembic. Revisi `0001` sampai `0004` membangun tabel inti. Revisi `0005` menjalankan DDL yang memakai ekstensi tersebut, membuat atau mengadopsi relasi KB dan ledger yang kompatibel, dan menambah skema reservasi. Lihat [bukti T26-a](../migration/T26-a.md). | implemented |

PostgreSQL memakai `pg_isready`, LiteLLM memakai `/health/readiness` dan memeriksa koneksi DB, agent memakai `/ready`, dan frontend memakai `/api/health` yang meneruskan liveness `/health`. Agent menunggu LiteLLM sehat dan job `migrate` serta `project-repos-init` selesai sukses. Readiness agent mengecek head tunggal `0005`, ekstensi `vector` dan `btree_gist` di `public`, relasi wajib, dimensi KB `vector(3)`, dan empat trigger linkage aktif yang initially deferred. Compose memakai volume bernama `postgres_pgvector_data` dan `product_repos`.

## Runtime yang baru tersambung lewat fixture

| Area | Komponen / owner | Tujuan dan file kunci | Status |
| --- | --- | --- | --- |
| `orchestrator/` | Orchestrator (`AGENTS.md`) | `orchestrator/scheduler.py` melepas job siap berdasar dependency. `orchestrator/coordinator.py` merencanakan pekerjaan calculator dan mencatat receipt. `orchestrator/runtime.py` (`start_fixture`, `_dispatch`) mendispatch pekerjaan siap dengan batas concurrency; `orchestrator/runtime_settings.py` memvalidasi limit. `orchestrator/test_scheduler.py` dan `orchestrator/test_runtime_dispatch.py` menguji urutan, overlap, serta stop/drain. Root agent tidak menyambungkannya (`backend/agent.py`). | fixture |
| `executor/` | Executor (`AGENTS.md`) | `executor/worktrees.py` membuat worktree dan menggabungkan parent. `executor/runner.py` memakai checkout untuk subtask. `executor/quality.py` menjalankan quality loop; `executor/integration.py` menyediakan `execute_fixture`. Lihat `executor/test_worktrees.py`, `executor/test_quality.py`, dan `executor/test_combined_base.py`. | fixture |
| `gateway/` | Gateway (`AGENTS.md`) | `gateway/budget.py` (`GatewayBudget`) membuat virtual key dan memanggil LiteLLM; `gateway/transport.py` membaca spend native dari receipt; `gateway/cost_trace.py` menyimpan ledger fixture; `gateway/budget_stop.py` mengatur stop setelah penolakan budget. `gateway/budget_window_probe.py` dan `gateway/run_transport_probe.py` menguji jalur lokal. `compose.yaml` menyalakan LiteLLM, tetapi `backend/agent.py` tidak menyambungkan Gateway run ini. | fixture |
| `merge/` | Merge and Control (`AGENTS.md`) | `merge/t15.py` menyediakan aturan readiness/promosi fixture. `merge/t19.py` (`merge_artifacts`) menguji gabungan artifact ke target simulasi; bukan promosi root ke branch target nyata. Lihat `merge/test_t15.py` dan `merge/test_t19.py`. | fixture |
| `control/` | Merge and Control (`AGENTS.md`) | `control/t16.py` (`RunControl`, `Watchdog`) memisahkan admission hitungan model/tool dari watchdog; `control/test_t16.py` menguji limit, stop, dan kondisi macet. Root agent tidak menginstansiasinya (`backend/agent.py`). | fixture |
| `kb/` | KB + Frontend (`AGENTS.md`) | `kb/fixture.py` menjalankan ingest/search per project dengan `vector(3)`. `kb/web_fixture.py` dan `kb/runtime_web.py` menyimpan hasil dan membentuk view fixture. Alembic `0005` memiliki DDL tabel KB dan hasil web sekarang. Root masih belum menyambungkan API atau runtime KB. | fixture untuk runtime |
| `backend/routes/` | Owner path: unverified; `AGENTS.md` memberi KB + Frontend ownership route pada lokasi lain | `backend/routes/t18_fixture.py` dan `backend/routes/t19_fixture.py` dipasang sebagai entrypoint terpisah di `kb/web_fixture.compose.yaml` dan `kb/web_runtime.compose.yaml`. Tidak diimpor root app. | fixture |
| `frontend/`, adapter browser fixture | KB + Frontend (`AGENTS.md`) | `frontend/src/fixture-workspace.tsx` memanggil view/run/stop/dokumen. `frontend/src/main.tsx` memilih fixture T18/T19 hanya pada dev mode dan query yang cocok. `kb/check_web_fixture.py` menyiapkan harness browser. | fixture |
| `docker/` | Foundation (`AGENTS.md`) | Tracked tree hanya memiliki `docker/fixtures/`. `docker/fixtures/calculator-compose.yaml`, `docker/fixtures/calculator_agent.py`, dan `docker/fixtures/calculator_probe.py` merangkai task calculator; `docker/fixtures/budget-compose.yaml` dan `docker/fixtures/budget_probe.py` menguji native cap dengan fake provider. | fixture |

## File root, dokumen, dan riwayat

| Area | Komponen / owner | Tujuan dan bukti | Status |
| --- | --- | --- | --- |
| `compose.yaml` | Foundation (`AGENTS.md`) | Mendefinisikan empat service jangka panjang dan job `migrate` serta `project-repos-init`. Healthcheck memeriksa readiness Postgres, LiteLLM, agent, dan proxy frontend. | implemented |
| `Dockerfile` | Foundation (`AGENTS.md`) | Build image Python 3.12 dengan Git, `uv sync --locked --no-dev`, serta CMD Uvicorn untuk `backend.agent:app`; dipakai agent dan migrate (`compose.yaml`). | implemented |
| `pyproject.toml`; `uv.lock` | Foundation (`AGENTS.md`) | Manifest dan lock dependency Python; `pyproject.toml` juga mem-pin source Deep Agents. Keduanya dikonsumsi oleh build (`Dockerfile`). | implemented |
| `.env.example` | Foundation (`AGENTS.md`) | Contoh nama konfigurasi untuk stack, antara lain `NUSA_POSTGRES_PASSWORD` dan `NUSA_PROJECT_REPO_ROOT`. Dibaca sebagai referensi setup di `README.md`; konsumsi variabel terlihat di `compose.yaml` dan `backend/project_repos.py`. Tidak memuat ulang nilai konfigurasi di sini. | implemented |
| `.gitignore`; `.dockerignore` | Foundation (`AGENTS.md`) | Aturan ignore repository dan build context root. Cakupan efektifnya tidak diuji terpisah di sini. | implemented |
| `AGENTS.md`; `CLAUDE.md` | Foundation untuk root (`AGENTS.md`) | Catatan ownership; `CLAUDE.md` merujuk `AGENTS.md`. Bukan entrypoint service. | implemented |
| `README.md` | Foundation (`AGENTS.md`) | Panduan setup dan health stack. Cocokkan service dan volume dengan `compose.yaml`. | implemented untuk setup/health; stubbed untuk run Preview |
| `docs/archive/SPIKES.md` | Foundation (`AGENTS.md`) | Catatan eksperimen. Bandingkan dengan `docker/fixtures/subagent_models.py`, `docker/fixtures/budget_probe.py`, dan `docker/fixtures/budget-strict.yaml`. Bukan konfigurasi stack normal. | fixture |
| `docs/` | PM untuk struktur/ownership; owner dokumen lain: unverified (`AGENTS.md`) | `docs/arsitektur.md`, `docs/database.md` dan `docs/flow.md` mencatat stack, skema, dan alur. `docs/konsep.md` serta `docs/archive/roadmap-14-step.md` memisahkan target dan Preview; cek `compose.yaml`, `backend/agent.py`, dan `frontend/src/preview.ts` sebelum menganggap target sudah tersedia. | implemented untuk wiring yang dirujuk; stubbed untuk Preview; missing untuk target tanpa kode normal |
| `bench/` dan `pm/` | Benchmark dan PM (`AGENTS.md`) | Tidak ada pada snapshot. Benchmark yang dirujuk `docs/archive/roadmap-14-step.md` belum memiliki harness pada tree ini. `pm/` disebut sebagai area ownership, bukan folder yang terlihat di snapshot. | missing |

## Pisahkan bukti dari artefak

| Jenis | Yang terlihat pada snapshot | Status |
| --- | --- | --- |
| Provider, probe, dan Compose fixture | `executor/fixture_provider.py`, `orchestrator/runtime_provider.py`, `gateway/cost_trace_fakes.py`, `kb/provider.py`, serta `orchestrator/runtime.compose.yaml`. Pakai probe/test untuk memahami cakupan, bukan untuk menyimpulkan integrasi root. | fixture |
| Dokumen tugas/handoff | `orchestrator/T11.md`, `orchestrator/T19.md`, `merge/T15.md`, `merge/T19.md`, `control/T16.md`, `executor/QUESTIONS.md`. Ini catatan, bukan modul yang dipanggil root stack. Tidak ada file bernama `HANDOFF.md` pada snapshot. | fixture untuk pekerjaan harness yang dicatat |
| Arsip/peta yang tidak ada di tree | Tidak ada folder `docker-stack/`, `config/`, atau `tests/contracts/` pada snapshot. Dua nama terakhir dirujuk `AGENTS.md`; ini bukan bukti bahwa branch lain tidak memilikinya. | missing |

## Selisih dokumentasi lama

- [README](../README.md) dan [arsitektur](arsitektur.md) menjelaskan bahwa `compose.yaml` memasang `postgres_pgvector_data` pada project `nusa`.
- Step 1 di [roadmap](archive/roadmap-14-step.md) mencatat dua job startup, `migrate` dan `project-repos-init`. Compose menunggu keduanya sukses sebelum agent mulai.
- `docs/archive/roadmap-14-step.md` menyebut scheduler, quality loop, merge, run control, dan KB belum tersedia di runtime normal. Tidak ada wiring root untuk fitur itu, tetapi kode dan tes fixture sudah ada pada area yang dicatat di atas. Jangan samakan `missing` di root dengan tidak adanya implementasi `fixture`.
