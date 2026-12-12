# Peta route HTTP Nusagent

Snapshot: `a70b996`. Path di tabel adalah path pada service, bukan URL browser. Tidak ada request yang dikirim saat menulis dokumen ini.

| Status | Arti |
| --- | --- |
| implemented | Terhubung ke stack normal dan punya test atau healthcheck yang relevan. |
| fixture | Tersedia pada fixture atau harness dengan fake/canned data. |
| stubbed | Placeholder atau respons sampel. |
| missing | Diharapkan, tetapi tidak ada handler pada service yang dimaksud. |

`unverified` menandai bagian yang tidak terkonfirmasi. Probe dan test di bawah dibaca, bukan dijalankan.

## Root stack

| Method dan path | Service | Request dan respons | Error | Status / bukti |
| --- | --- | --- | --- | --- |
| GET `/health` | `agent` (FastAPI) | Tanpa body. 200 `{"status":"ok"}`; tidak membaca DB. | Tidak ada error khusus di handler. | implemented · `backend/agent.py::health`; healthcheck frontend `/api/health` di `compose.yaml`. |
| GET `/ready` | `agent` (FastAPI) | Tanpa body. Query terbatas memeriksa head tunggal `0005`, ekstensi `vector` dan `btree_gist` di `public`, relasi wajib, dimensi KB `vector(3)`, dan empat trigger linkage aktif yang initially deferred. Mengembalikan 200 `{"status":"ok"}`. | Schema tidak siap: 503 `{"detail":"Nusa schema is not ready"}`. Kesalahan SQLAlchemy: 503 `{"detail":"Nusa database is not ready"}`. | implemented, `backend/agent.py::ready` dan `backend/schema_readiness.py`. |
| GET `/` | `frontend` (Vite) | Halaman workspace HTML dari `frontend/index.html`; memuat `frontend/src/main.tsx`. Ini halaman web, bukan API. | Error khusus aplikasi: unverified; tidak ada handler HTTP sendiri. | implemented · `frontend/Dockerfile`, `frontend/package.json`; pemeriksaan root UI dicatat `docs/database.md`. |

PostgreSQL memakai `pg_isready`, LiteLLM memakai `/health/readiness` dan memeriksa koneksi DB, agent memakai `/ready`, dan frontend memakai `/api/health` yang meneruskan liveness `/health`. Agent menunggu LiteLLM sehat dan job `migrate` serta `project-repos-init` selesai sukses. T18/T19 hanya tersedia melalui launcher fixture. Endpoint produk masih mengikuti [rencana T29-a](specs/T29-a-api-contract.md).

Root hanya mendaftarkan dua handler API eksplisit di `backend/agent.py`. `FastAPI(...)` tidak mengubah pengaturan docs. Endpoint bawaan yang perlu dibedakan dari API bisnis: GET/HEAD `/openapi.json` (skema JSON), `/docs` (Swagger HTML), `/redoc` (ReDoc HTML), dan `/docs/oauth2-redirect` (halaman redirect Swagger), pada root dan app calculator T06. Registrasi persis per method, respons/error dan test untuk FastAPI versi lock: **unverified**; dependency tidak disalin ke tree dan tidak dijalankan. `docs/arsitektur.md` menyebut `/docs`. Sumber konfigurasi: `backend/agent.py`, `docker/fixtures/calculator_agent.py`, `uv.lock`.

`frontend/vite.config.ts` mencocokkan `^/api/`, menghapus prefix `/api`, lalu meneruskan ke `http://agent:8000`. Jadi GET `/api/health` adalah jalur proxy ke GET `/health`, bukan handler tambahan. `frontend/src/main.tsx::BackendStatusLabel` memanggilnya. Handler di bawah membutuhkan entrypoint fixture; menambahkan query `?fixture=t18`/`?fixture=t19` di dev hanya memilih UI (`frontend/src/main.tsx`), tidak mengubah service backend.

## Browser fixture T18/T19

T18 memakai `backend/routes/t18_fixture.py::Handler` dari `kb/web_fixture.compose.yaml`. Overlay `kb/web_runtime.compose.yaml` menggantinya dengan `backend/routes/t19_fixture.py::Handler`, yang mewarisi parsing dan sebagian handler T18. Frontend memakai `frontend/src/fixture-workspace.tsx::request` untuk akses melalui prefix `/api`.

Untuk kedua fixture: project hanya `A` atau `B` (`kb/web_fixture.py::PROJECTS`). Prefix salah, project kosong atau tidak dikenal → 404 `{"error":"Choose a fixture project"}`. POST menerima objek JSON dengan `Content-Length` 1–65.536 byte; invalid size/JSON, aksi tidak dikenal, atau `ValueError` dari handler → 400 `{"error":"..."}`. Field teks mengikuti `content`: string nonkosong setelah trim, paling banyak 4.000 karakter sebelum trim. Semua jalur sukses di bawah mengembalikan 200, bukan 201 atau 202. Tidak ada pemetaan JSON khusus untuk exception lain. Sumber: `backend/routes/t18_fixture.py::handle_request`, `content`.

| Method dan path | Service | Request dan respons 200 | Error tambahan | Status / test |
| --- | --- | --- | --- | --- |
| GET `/health` | agent T18 atau T19 | Tanpa body; `{"status":"ok"}`. | Tidak memeriksa project atau DB. | fixture · `backend/routes/t18_fixture.py::handle_request`; healthcheck `kb/web_fixture.compose.yaml`, diwarisi T19. |
| GET `/t18/{project}` | agent T18 | Query opsional `q` (nilai pertama, trim). `{entries,runs,queue}`; entri dicari per project dan difilter dengan substring case-insensitive. | Error bersama di atas. | fixture · `backend/routes/t18_fixture.py::get_view`, `kb/web_fixture.py::Fixture.view`; test HTTP langsung unverified; `kb/test_fixture.py` dan `kb/probe.py` relevan ke KB, bukan adapter HTTP. |
| POST `/t18/{project}/runs` | agent T18 | `{task,outcome}`; outcome `pass`, `fail`, atau `manual`. Mengembalikan run T18. `manual` mulai `running`; dua lainnya langsung terminal. | Outcome/task invalid → 400. | fixture · `backend/routes/t18_fixture.py::write`, `kb/web_fixture.py::Fixture.submit`; `kb/test_web_fixture.py::test_only_pass_queues_and_every_terminal_case_keeps_branch` menguji logika terminal, bukan HTTP. |
| POST `/t18/{project}/stop` | agent T18 | `{id}` (UUID); mengembalikan run T18 berstatus `stopped`. | UUID tidak valid, run dari project lain/tidak ada, sudah tidak aktif atau bukan manual → 400. | fixture · `backend/routes/t18_fixture.py::write`, `kb/web_fixture.py::Fixture.stop` dan `finish`; `kb/test_web_fixture.py::test_only_running_manual_case_can_stop` menguji logika, bukan HTTP. |
| POST `/t18/{project}/documents` | agent T18 | `{text}`; membuat chunk tanpa run, respons `{id}` UUID. | Teks invalid → 400. | fixture · `backend/routes/t18_fixture.py::write`, `kb/web_fixture.py::Fixture.document`, `kb/fixture.py::ingest`; test HTTP langsung unverified. |
| POST `/t18/{project}/documents/{id}` | agent T18 | `{text}`; edit dokumen tanpa run di project yang sama; respons `{id}` UUID. | UUID invalid, dokumen tidak ditemukan, project lain, atau chunk milik run → 400. | fixture · `backend/routes/t18_fixture.py::write`, `kb/web_fixture.py::Fixture.document`; test HTTP langsung unverified. |
| GET `/t19/{project}` | agent T19 | Query `q` seperti T18. `runs=1` (tepat satu nilai) melewati pencarian KB dan memberi `entries: []`. Respons `{entries,runs,queue}` dengan view T19. | Finalizer gagal: 400 dengan pesan `Fixture finalization failed; inspect agent logs`. | fixture · `backend/routes/t19_fixture.py::get_view`, `kb/runtime_web.py::RuntimeWeb.project_view`; `kb/test_runtime_web.py` menguji queue gate, bukan HTTP. |
| POST `/t19/{project}/runs` | agent T19 | `{task,outcome}`; outcome `pass`, `budget`, `model-limit`, `tool-limit`, `manual`, `combined-fail`, `invalid-plan`. Mengembalikan `{id}` saat finalizer thread sudah dimulai. | Outcome/task invalid atau sudah ada run aktif di instance fixture → 400. | fixture · `backend/routes/t19_fixture.py::write`, `kb/runtime_web.py::RuntimeWeb.submit`; kasus runtime diuji di `orchestrator/runtime_probe.py`; test HTTP langsung unverified. |
| POST `/t19/{project}/stop` | agent T19 | `{id}` (UUID); respons `{id,acknowledged}`. `acknowledged` adalah stop reason snapshot (`budget`, `limit`, `user`, atau null), bukan jaminan finalisasi. | UUID invalid, run tidak ada, atau project lain → 400. | fixture · `backend/routes/t18_fixture.py::write`, `kb/runtime_web.py::RuntimeWeb.stop`; jalur stop diuji `orchestrator/runtime_probe.py`, bukan lewat HTTP web. |
| POST `/t19/{project}/documents` | agent T19 | `{text}`, respons `{id}` UUID. Mewarisi T18. | Teks invalid → 400. | fixture · `backend/routes/t19_fixture.py::write` dan `kb/web_fixture.py::Fixture.document`; test HTTP langsung unverified. |
| POST `/t19/{project}/documents/{id}` | agent T19 | `{text}`, respons `{id}` UUID. Mewarisi T18. | UUID invalid, dokumen tidak ada/bukan dokumen mandiri di project itu → 400. | fixture · `backend/routes/t19_fixture.py::write` dan `kb/web_fixture.py::Fixture.document`; test HTTP langsung unverified. |

- `entries[]` = `{id,body,run_id}`, dengan `run_id` nullable; `queue[]` = `{id,branch,commit}`. T18 `runs[]` memakai `{id,project,task,outcome,status,summary,cost_usd,queued,branch,commit}` dan menambah `retained` ketika dibaca lewat view; respons POST T18 tidak menambah `retained` (`kb/web_fixture.py::Fixture.submit`, `view`).
- View run T19 memuat `id,task,status,summary,cost_usd,total_spend,opening_spend,stop_reason,queued,retained,branch,commit,artifacts,model_calls,tool_calls,model_limit,tool_limit,paid,stop_ready`. `artifacts[]` = `{task_id,branch,commit,files}`. View terminal menambah `fake_completions,fake_embeddings,seed,trace_ids`; `seed` null atau `{commit,entry}`. Queue T19 hanya menampilkan hasil tersimpan dengan tested commit dan `queued` (`kb/runtime_web.py::project_run`, `persist`, `project_view`, `tested_commit`).

## Fixture kalkulator dan provider internal

Route di bagian ini hanya untuk harness. Respons fake completion berbentuk `{id,object,created,model,choices,usage}`, dengan `choices[].message` dan token prompt/completion/total. Variasi dicatat per handler. `send_error` adalah error HTTP dari handler stdlib, bukan JSON error browser T18/T19.

| Method dan path | Service / handler | Request, respons, dan error terlihat | Status / test |
| --- | --- | --- | --- |
| GET `/health` | agent calculator T06, `docker/fixtures/calculator_agent.py::health` | Tanpa body; 200 `{"status":"ok"}`; tidak ada error khusus. | fixture · healthcheck `docker/fixtures/calculator-compose.yaml`. |
| POST `/runs` | agent calculator T06, `docker/fixtures/calculator_agent.py::submit` | `{goal,left,right}`, dengan operand tetap 19 dan 23. 200 `{run,output,cost_usd,trace}`. `output={function,operands,result}`; `cost_usd={planning,execution,total}`; `trace={session_id,planning_call_id,execution_call_id}`; `run` dari `RunRecord` (`contracts/__init__.py`). Input gagal validasi FastAPI → 422; error internal tidak dipetakan khusus. | fixture · `docker/fixtures/calculator_probe.py::main` menguji POST melalui `/api/runs`, termasuk hasil dan trace. |
| GET `/pause`, `/release`, `/count` dan GET path lain | FakeProvider budget, `docker/fixtures/budget_probe.py::FakeProvider.do_GET`; diwarisi calculator, WindowProvider dan CostProvider | Tanpa body; 200 daftar call. `/pause` menahan respons, `/release` melepas, `/count` tidak khusus: path lainnya juga mengembalikan daftar. Tidak ada 404 di method ini. | fixture · `docker/fixtures/budget_probe.py`, `gateway/budget_stop_probe.py`, `gateway/cost_trace_probe.py`. |
| POST `/v1/chat/completions` (dan POST path lain) | FakeProvider budget, `docker/fixtures/budget_probe.py::FakeProvider.do_POST`; diwarisi `gateway/budget_window_provider.py` dan provider di `gateway/cost_trace_fakes.py` | JSON `model` dan opsional `max_tokens` untuk catatan; 200 fake completion. 503 bila event release tidak terbuka dalam 12 detik. Tidak memvalidasi path. Window memberi ID unik; CostProvider mengubah token usage dan dapat memberi ID unik. | fixture · `docker/fixtures/budget_probe.py`, `gateway/budget_window_probe.py`, `gateway/run_transport_probe.py`. |
| POST `/v1/chat/completions` | CalculatorProvider, `docker/fixtures/calculator_provider.py::do_POST` | JSON `model`; 200 fake completion berisi respons tetap berdasarkan model. Alias/path lain → 400. | fixture · `docker/fixtures/calculator_probe.py`. |
| GET `/calls` | fake executor `executor/fixture_provider.py::Provider.do_GET`; diwarisi coordinator, provider KB, runtime, browser | 200 daftar call; field mengikuti provider. GET path lain → 404 kecuali override di bawah. | fixture · `executor/fixture_probe.py`, `orchestrator/coordinator_probe.py`, `kb/probe.py`. |
| POST `/v1/chat/completions` | fake executor, `executor/fixture_provider.py::Provider.do_POST` | `{model,messages}`; 200 fake completion dari alias atau payload fixture khusus. Path atau alias tidak dikenal dan error validasi quality yang ditangkap → 400. | fixture · `executor/fixture_probe.py`, `executor/quality_probe.py`. |
| GET `/entered`, `/release` | CoordinatorProvider dan RuntimeProvider, `orchestrator/coordinator_provider.py::do_GET`, `orchestrator/runtime_provider.py::do_GET`; BrowserProvider mewarisi RuntimeProvider | 200 boolean: `entered` membaca flag, `release` membukanya dan mengembalikan true. | fixture · `orchestrator/coordinator_probe.py`, `orchestrator/runtime_probe.py`. |
| POST `/v1/chat/completions` | CoordinatorProvider, `orchestrator/coordinator_provider.py::do_POST` | `model,messages,max_tokens`; pesan terakhir berisi JSON role/payload fixture. 200 fake completion. Path lain → 404; hold tidak dilepas → 504. | fixture · `orchestrator/coordinator_probe.py`. |
| GET `/embeddings` | Provider KB, `kb/provider.py::Provider.do_GET`; diwarisi runtime/browser | 200 daftar `{model,input}` yang direkam. | fixture · `kb/probe.py`. |
| POST `/v1/embeddings` | Provider KB, `kb/provider.py::Provider.embed`; diwarisi runtime/browser | `{model,input}` dengan iterable teks; 200 `{object,model,data,usage}`, `data[]` punya `object,index,embedding`, vektor 3 komponen. Model/input teks salah → 400; POST path tidak dikenal → 404. | fixture · `kb/probe.py`. |
| POST `/v1/chat/completions` | Provider KB, RuntimeProvider, BrowserProvider (`kb/provider.py::complete`, `orchestrator/runtime_provider.py::complete`, `kb/runtime_web_provider.py::complete`) | `model,messages,max_tokens`; JSON di pesan terakhir. 200 fake completion; goal planning KB yang salah → 400, path tidak dikenal → 404, hold runtime tidak dilepas → 504. Browser dan runtime punya variasi respons untuk kasus gagal. | fixture · `kb/probe.py`, `orchestrator/runtime_probe.py` dan jalur browser `kb/runtime_web.py::RuntimeWeb.submit`. |
| GET `/reset` | BrowserProvider, `kb/runtime_web_provider.py::do_GET` | Clear event entered/released; 200 boolean true. Tidak menghapus daftar call. | fixture · dipanggil `kb/runtime_web.py::RuntimeWeb.submit`; test HTTP langsung unverified. |
| POST `/runs` dan GET `/captured` | trace receiver, `gateway/cost_trace_fakes.py::TraceReceiver` | POST JSON span → 200 `{}`; GET → 200 daftar span. Path lain → 404. | fixture · `gateway/cost_trace_probe.py` dan `gateway/run_transport_probe.py` memeriksa span hasil tangkapan. |

## Route dependency di luar handler Nusagent

`compose.yaml` mengecek GET `/health/readiness` pada LiteLLM dan membaca field `db`. `gateway/budget.py` memakai POST `/key/generate` (`models,max_budget,metadata`; membaca `key`) dan POST `/v1/chat/completions` (`model,messages,max_tokens`; 422 `budget_exceeded` diterjemahkan menjadi `BudgetExceeded`). `gateway/budget_window_probe.py::key_info` memakai GET `/key/info` (200 `info`); `kb/fixture.py::embed` memakai POST `/v1/embeddings` (`model,input`; membaca `data[0].embedding`). Readiness berstatus implemented di stack normal (healthcheck); akses model/key berstatus fixture dalam bukti kode ini. GET `/ui` disebut `README.md`, tetapi handler, test, dan inventaris lengkap LiteLLM **unverified** karena image eksternal. Ini bukan route FastAPI root.

## Route yang belum ada

Tidak ada path resmi untuk baris di bawah; jangan menafsirkan label fitur sebagai kontrak URL.

| Fitur HTTP di agent root | Yang menyiratkan kebutuhan | Status |
| --- | --- | --- |
| Submit task/run; baca progres, riwayat atau hasil run | `frontend/src/main.tsx::startRun`, `frontend/src/preview.ts` dan `docs/flow.md`. Root tidak punya registrasi handler run (`backend/agent.py`). `POST /runs` hanya milik T06, bukan API normal. | missing |
| Stop run live | `frontend/src/main.tsx::stopRun` mengubah Preview lokal; `docs/archive/roadmap-14-step.md` membedakan Stop live. Root tidak punya handler (`backend/agent.py`). | missing |
| Pilih/daftar project dari backend | `frontend/src/project-picker.tsx` dan rencana di `docs/flow.md`. `backend/project_repos.py::resolve_project_repo` adalah fungsi DB/Git, bukan endpoint; tidak didaftarkan di `backend/agent.py`. | missing |
| Cari/tambah/edit dokumen KB dan baca output per project dari stack normal | `frontend/src/knowledge-base.tsx`, `frontend/src/preview.ts` dan `docs/archive/roadmap-14-step.md`. HTTP tersedia di adapter T18/T19 saja; tidak didaftarkan di `backend/agent.py`. | missing |
