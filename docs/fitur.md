# Katalog fitur Nusagent

Snapshot: `main` pada `a70b996`. Status dinilai dari source, wiring, test, dan probe di commit ini. Tidak ada service atau test yang dijalankan.

## Cara membaca status

| Status | Arti |
| --- | --- |
| implemented | Aktif di stack normal dan punya pemeriksaan yang relevan. |
| fixture | Berfungsi di fixture, unit harness, atau pipeline dengan fake provider. |
| stubbed | Placeholder atau simulasi dengan respons sampel. |
| missing | Diperlukan oleh alur target, tetapi implementasinya belum ada pada jalur itu. |

Dari **50 fitur dan gap** di tabel, ada **4 implemented**, **33 fixture**, **2 stubbed**, dan **11 missing**. Stack normal punya healthcheck, proxy UI, dan jalur migrasi. Sebagian besar pipeline agent hanya tersambung melalui fixture; mode Preview bukan eksekusi produk (`compose.yaml`, `backend/agent.py`, `kb/web_runtime.compose.yaml`, `frontend/src/main.tsx`).

`unverified` berarti bukti kurang; bukan status kelima. Kolom test menunjukkan cakupan yang terlihat dari pembacaan, bukan hasil run baru.

## Orchestrator

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Rencana single/multi | Memvalidasi satu brief per outcome, scope, dan urutan dependency. | `orchestrator/fixture.py::plan` | fixture | `orchestrator/test_fixture.py` | Planner memakai request contoh; bukan classifier produksi. |
| Scheduler | Melepas job setelah parent sukses, tanpa benturan file dan dalam batas concurrency. | `orchestrator/scheduler.py::release_ready` | fixture | `orchestrator/test_scheduler.py::test_dependency_overlap_file_conflict_and_cap` | State scheduler berada di memori. |
| Dispatch paralel | Menjalankan job siap secara bersamaan sesuai batas per run. | `orchestrator/runtime.py::_dispatch` | fixture | `orchestrator/test_runtime_dispatch.py::test_two_calls_overlap_and_same_file_and_dependency_wait` | Dipanggil oleh start_fixture. |
| Intake kegagalan | Menerbitkan task lanjutan setelah tier large habis. Dependent tetap tertahan. | `orchestrator/scheduler.py::apply_reports` | fixture | `orchestrator/test_runtime_dispatch.py::test_exhausted_intake_carries_all_gaps_once_and_keeps_dependents_blocked` | Bukan antrean persisten. |
| Gaps: run end-to-end normal | Root agent belum menghubungkan planner, scheduler, dan executor. | `backend/agent.py`; `docs/flow.md` | missing | — | Route job baru ada di harness. |

## Router

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Tier awal | Memakai label small, medium, large. Fixture memeriksa tier brief terhadap jumlah file scope. | `contracts/__init__.py::Tier`; `orchestrator/fixture.py::plan` | fixture | `orchestrator/test_fixture.py` | Aturan fixture bukan rekomendasi model produksi. |
| Deployment alias | Mengirim alias tier ke proxy dan mencatat model yang dipilih. | `docker/fixtures/tier_probe.py::probe` | fixture | `docker/fixtures/tier_probe.py::audit` | Pemetaan berlaku di harness lokal. |
| Eskalasi tier | Mengulang pada tier yang sama, lalu pindah dari small ke medium ke large jika perlu. | `executor/quality.py::run_quality` | fixture | `executor/test_quality.py::test_each_failure_short_circuits_and_exhausts_tiers` | Mulai dari tier yang dipilih planner. Budget stop tidak naik tier. |
| Gaps: smart router produksi | Belum ada router normal yang memilih tier dari brief dan sisa budget. | `docs/archive/roadmap-14-step.md`; `backend/agent.py`; `orchestrator/fixture.py::plan` | missing | — | Kriteria produksi unverified. |

## Executor

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Worktree per subtask | Membuat checkout dan branch terpisah dari run base atau parent yang lulus. | `executor/worktrees.py::create_worktree`; `executor/runner.py::prepare_checkout` | fixture | `executor/test_worktrees.py` | Parent yang belum tersedia tidak menghasilkan checkout. |
| Gabung base parent | Menggabungkan beberapa parent dalam urutan input dan membersihkan state sementara. | `executor/worktrees.py::combine_parents` | fixture | `executor/test_combined_base.py` | Konflik berisi branch dan path terkait. |
| Commit terkendali | Membuat commit pada worktree subtask; menolak checkout main. | `executor/worktrees.py::commit_worktree` | fixture | `executor/test_worktrees.py::test_commit_rejects_main_checkout` | Tidak mempromosikan branch target. |
| Scope nested | Mengecek root checkout dan target path sebelum operasi fixture. | `executor/integration.py::_check_targets`; `executor/integration.py::execute_fixture` | fixture | `executor/nested_probe.py` | Probe mencakup path nested dan symlink. |
| Gaps: pengelolaan worktree run nyata | Root agent tidak memanggil executor untuk repo project terdaftar. | `backend/agent.py`; `backend/project_repos.py::resolve_project_repo`; `docs/archive/roadmap-14-step.md` | missing | — | Resolver repo lokal ada; wiring run belum ada. |

## Quality loop

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Gerbang teknis | Memeriksa patch scope, build/lint, done_when, lalu regression; berhenti di kegagalan pertama. | `executor/quality.py::run_quality` | fixture | `executor/test_quality.py::test_each_failure_short_circuits_and_exhausts_tiers` | Check dikirim sebagai callback. |
| Evaluator rubrik | Evaluator dipakai setelah gerbang teknis jika ada rubric. Grader error dicoba sekali lagi. | `executor/quality.py::run_quality` | fixture | `executor/test_quality.py` | Grader error berulang menjadi held_for_review. |
| Revisi dan eskalasi | Verdict failed/needs_revision memulai percobaan berikutnya. Tier habis menghasilkan new_task. | `executor/quality.py::run_quality` | fixture | `executor/test_quality.py::test_unsatisfied_verdicts_retry_the_task` | Percobaan membawa kegagalan terakhir. |
| Budget stop tanpa retry | Menghasilkan stopped_budget dan mempertahankan kandidat yang sudah ada. | `executor/quality.py::run_quality` | fixture | `executor/test_quality.py::test_budget_stop_and_grader_error_keep_the_candidate_without_task_retry`; `executor/test_execution_budget.py` | Tidak mencatat refusal sebagai kegagalan quality. |

## Merge and queue

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Urutan dependency dan combined test | Mengharuskan artifact semua subtask, memvalidasi tip, mengintegrasikan di detached worktree, lalu mengetes hasil gabungan. | `merge/t19.py::merge_artifacts` | fixture | `merge/test_t19.py` | Conflict dikembalikan, tidak diselesaikan oleh T19. |
| Resolver konflik | Mencoba resolusi pada skenario harness sebelum branch kembali ke batch. | `merge/t15.py::Fixture.resolve_conflict` | fixture | `merge/test_t15.py::test_conflict_pass_rejoins_and_exhaustion_blocks_promotion` | Tidak dipanggil oleh T19. |
| Bisection dan dependent drop | Mengisolasi regression gabungan contoh dan melaporkan dependent yang ikut tertahan. | `merge/t15.py::Fixture.bisect_failure` | fixture | `merge/test_t15.py::test_bisects_combined_regression_and_reports_blocked_dependents` | Generalisasi ke arbitrary batch unverified. |
| Approval simulasi | Memeriksa approval dan tested commit; T19 hanya bisa memindahkan ref simulasi. | `merge/t15.py::promotion_allowed`; `merge/t19.py::merge_artifacts` | fixture | `merge/test_t19.py::test_integrates_actual_artifacts_and_requires_approval` | Tidak mempromosikan main. |
| Gaps: durable queue dan promosi normal | Skema batch/items ada. Root belum memasang queue worker atau integrasi ke product ref. | `migration/versions/0004_create_merge_batches.up.sql`; `backend/models.py::MergeBatch`; `backend/agent.py`; `docs/archive/roadmap-14-step.md` | missing | — | Migrasi skema bukan bukti consumer. |

## Gateway and budget

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Virtual key per run | Membuat key dengan daftar model, batas biaya dan metadata run; RunTransport memakai key itu untuk panggilan chat. | `gateway/budget.py::GatewayBudget.create_run_key`; `gateway/transport.py::RunTransport` | fixture | `gateway/budget_window_probe.py::check_roles` | Tidak membuktikan semua jalur menggunakan key run. |
| Native pre-call hold | Strict fixture menolak estimasi yang tidak muat dan memeriksa settlement aktual. | `docker/fixtures/budget_probe.py::run_strict`; `kb/proxy.yaml` | fixture | `docker/fixtures/budget_probe.py::run_strict` | Ini perilaku native proxy pada konfigurasi fixture. |
| Aggregate window | Membaca cap/reset proxy bersama dan menguji biaya lintas run keys. | `gateway/proxy-cap.yaml`; `gateway/budget_window_probe.py::check_window` | fixture | `gateway/budget_window_probe.py::check_window` | Cap proxy bukan reservation ledger aplikasi. |
| Receipt dan ledger | Membaca spend dari key hash dan native request ID, mencatat attempt dan trace. | `gateway/transport.py::read_native_spend`; `gateway/cost_trace.py::record_attempt` | fixture | `gateway/run_transport_probe.py` | Receipt transport chat berasal dari respons. |
| Budget stop | Menutup dispatch; harness async membatalkan sibling, sedangkan runtime menunggu pekerjaan yang sudah admitted. | `gateway/budget_stop.py::RunBudgetStop`; `orchestrator/runtime.py::_dispatch` | fixture | `gateway/budget_stop_probe.py`; `orchestrator/test_runtime_dispatch.py::test_parallel_budget_stop_drains_admitted_receipt_and_closes_dispatch` | Jangan menyamakan cancellation async dan drain runtime. |
| Gaps: atomic reservation aplikasi | Revisi 0005 menyediakan skema hold, window, audit dan ledger. Admission atomik dan recovery receipt hilang belum tersambung ke root. | `migration/versions/0005_product_schema.up.sql`; `gateway/transport.py::RunTransport`; `backend/agent.py` | missing | [Kontrak T41-a](../kb/T26-a-schema-spec.md) | Backstop native fixture tidak membuktikan ceiling prospektif produk. |

## Control and watchdog

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Cap panggilan | Menolak dispatch model/tool setelah cap; default runtime 40/100. | `control/t16.py::RunControl.dispatch`; `orchestrator/runtime_settings.py::CallLimits`; `orchestrator/runtime.py::RunBoundary.admit` | fixture | `orchestrator/test_runtime.py::test_configured_default_limits_refuse_the_41st_model_and_101st_tool` | Default Python dapat di-override lewat runtime settings. |
| Manual stop | Menutup admission secara kooperatif dan mempertahankan hasil yang sudah ada. | `orchestrator/runtime.py::RuntimeHandle.stop`; `kb/runtime_web.py::RuntimeWeb.stop` | fixture | `orchestrator/test_runtime.py::test_wait_drains_an_admitted_integration_without_publishing_its_late_pass`; `control/test_t16.py::test_manual_stop_preserves_committed_branch_and_project_kb` | Tidak membunuh request yang sudah admitted. |
| Watchdog attempt | Memeriksa progress saat dipoll; batas 180 detik atau 10 check buruk, dengan interval 15 detik. | `control/t16.py::Watchdog.poll`; `orchestrator/runtime.py::RunBoundary.poll` | fixture | `control/test_t16.py` | Konstanta Python; bukan healthcheck Docker. |
| Gaps: restart dari run state | Root belum melakukan recovery run atau restart aktif berbasis watchdog. | `backend/agent.py::lifespan`; `kb/runtime_web.py::ActiveRun`; `docs/archive/roadmap-14-step.md` | missing | — | Hasil recovery live unverified. |

## KB

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Embedding dan penyimpanan | Mengisi kb_chunks dengan vector(3); menyimpan hasil run di kb_runs. | `kb/fixture.py::initialize`; `kb/fixture.py::ingest`; `kb/runtime_web.py::RuntimeWeb.persist` | fixture | `kb/test_fixture.py`; `kb/probe.py` | Embedding memakai fake provider. |
| Retrieval per project | Memfilter project dan mengurutkan jarak cosine, lalu ID. T19 dapat membaca context KB sebelum planning. | `kb/fixture.py::search`; `kb/runtime_web.py::RuntimeWeb.submit` | fixture | `kb/probe.py` | Dimensi dan performa produksi unverified. |
| Tambah dan edit dokumen | Membuat chunk tanpa run; update dibatasi ke project yang sama dan dokumen tanpa run. | `kb/web_fixture.py::Fixture.document`; `backend/routes/t18_fixture.py::Handler.write` | fixture | unverified: tidak ditemukan test HTTP langsung untuk operasi ini | T19 mewarisi handler dokumen. |
| Hasil dan queue project | Menyimpan view terminal T19, membaca by project, dan hanya menandai queued jika combined test lulus dengan tested commit. | `kb/runtime_web.py::RuntimeWeb.persist`; `kb/runtime_web.py::RuntimeWeb.project_view`; `kb/runtime_web.py::tested_commit` | fixture | `kb/test_runtime_web.py::test_requires_actual_pass_and_tested_commit_to_queue` | Test membuktikan gate, bukan restart. |
| Gaps: KB normal | Alembic 0005 membuat atau mengadopsi tabel KB. Root belum menyambungkan API KB. | `migration/versions/0005_product_schema.up.sql`; `backend/agent.py` | missing | [Bukti T26-a](../migration/T26-a.md) | DDL KB tersedia di stack normal. |

## Frontend and API

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Health dan readiness | GET /health melaporkan proses. GET /ready memeriksa head tunggal `0005`, ekstensi `vector` dan `btree_gist` di `public`, relasi wajib, dimensi KB `vector(3)`, dan empat trigger linkage aktif yang initially deferred. Status database atau schema tidak siap menghasilkan 503. | `backend/agent.py`; `backend/schema_readiness.py` | implemented | [Bukti T26-a](../migration/T26-a.md) | Root menyediakan kedua handler ini. Route T18/T19 tetap fixture dan route T29-a masih direncanakan. |
| Proxy Vite dan indikator | Mengganti prefix /api dan meneruskan request ke agent. UI membaca /api/health. | `frontend/vite.config.ts`; `frontend/src/main.tsx::BackendStatusLabel` | implemented | `compose.yaml`: healthcheck frontend | Proxy tidak menambahkan handler bisnis. |
| Run task, progress, history, stop | Mode Preview menghitung state dan menyimpan run lokal. | `frontend/src/main.tsx`; `frontend/src/preview.ts::getRunState` | stubbed | unverified: tidak ditemukan test flow Preview end-to-end | Bukan status dari backend. |
| KB Preview | Menampilkan catatan dan output per project dari data browser. | `frontend/src/knowledge-base.tsx`; `frontend/src/preview.ts::projectKnowledge` | stubbed | unverified: tidak ditemukan test browser langsung | Terpisah dari KB fixture. |
| HTTP project-scoped T18/T19 | Adapter menyediakan baca view, submit, Stop, dan dokumen untuk project fixture. | `backend/routes/t18_fixture.py::Handler`; `backend/routes/t19_fixture.py::Handler`; `frontend/src/fixture-workspace.tsx` | fixture | `kb/test_web_fixture.py`; `kb/test_runtime_web.py`; `kb/web_fixture.compose.yaml`: healthcheck | Unit test dan healthcheck, bukan seluruh kontrak HTTP. |
| Gaps: task API root | Normal stack tidak punya submit, progress/hasil, atau stop run backend. | `backend/agent.py`; `frontend/src/main.tsx`; `docs/flow.md` | missing | — | Menambahkan query fixture di UI tidak memasang route. |

## Stack and ops

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Startup service dan healthcheck | PostgreSQL memakai `pg_isready`, LiteLLM memakai `/health/readiness` dan memeriksa koneksi DB, agent memakai `/ready`, dan frontend memakai `/api/health` yang meneruskan liveness `/health`. Agent menunggu LiteLLM sehat dan job `migrate` serta `project-repos-init` selesai sukses. | `compose.yaml` | implemented | [Bukti T26-a](../migration/T26-a.md) | Volume bernama `postgres_pgvector_data` dan `product_repos`. |
| Migrasi core, KB, ledger dan reservasi | Job upgrade mencapai head tunggal 0005, memasang vector dan btree_gist sebelum DDL terkait, lalu membuat atau mengadopsi relasi fixture yang kompatibel. | `migration/upgrade.py`; `migration/versions/0005_product_schema.py`; `migration/versions/0005_product_schema.up.sql` | implemented | [Bukti T26-a](../migration/T26-a.md) | Aktivasi runtime produk masih terpisah. |
| Repos project terdaftar | Resolver memeriksa UUID di DB dan checkout Git di bawah root repo. Compose menyediakan volume repo. | `backend/project_repos.py::resolve_project_repo`; `backend/models.py::Project`; `compose.yaml` | fixture | `backend/test_project_repos.py` | Resolver diuji terpisah; root belum memanggilnya. |
| Gaps: boot ulang runtime persisten | Startup root belum merekonsiliasi run aktif. Adopsi relasi kompatibel pada migrasi 0005 sudah tersedia. | `backend/agent.py::lifespan`; `migration/versions/0005_product_schema.py` | missing | [Kontrak T27-a](specs/T27-a-recovery-spec.md) | Recovery produk belum tersambung. |

## Benchmark

| Fitur | Fungsi | Lokasi (file dan simbol) | Status | Test atau probe | Catatan |
| --- | --- | --- | --- | --- | --- |
| Gaps: harness SWE-bench | Roadmap mengusulkan pass rate dan biaya. Tidak ada harness benchmark pada tree snapshot. | `docs/archive/roadmap-14-step.md`; `docs/database.md` | missing | — | Calculator probe bukan benchmark SWE-bench. |
| Gaps: hasil benchmark dan tuning | Tidak ada hasil per soal atau hasil tuning router dari benchmark pada snapshot. | `docs/archive/roadmap-14-step.md`; `docs/database.md`; `orchestrator/fixture.py::plan` | missing | — | Skor/provider produksi unverified. |

## Selisih dengan dokumen sebelumnya

- Pada baseline historis `0143737`, README menyebut volume lama `nusa_postgres_data`. Compose pada baseline katalog ini memakai `postgres_pgvector_data`.
- Pada baseline historis `0143737`, dokumen arsitektur menjelaskan satu job migrasi. Compose pada baseline katalog ini juga memakai job `project-repos-init`.
- `docs/archive/roadmap-14-step.md` menjelaskan watchdog nudge/restart sebagai desain target. `control/t16.py::Watchdog.poll` menghasilkan kegagalan attempt; retry/escalation terjadi di `executor/quality.py::run_quality`. Tidak ada restart container dari jalur itu.
- Ringkasan status normal di `docs/archive/roadmap-14-step.md` bukan katalog fixture. Scheduler, quality loop, integration merge, dan KB telah punya entrypoint fixture yang dirujuk di atas; root agent tetap belum menyambungkannya.

## Batas bukti

- Kriteria pemilihan tier, performa/dimensi embedding, dan skor/provider benchmark produksi: fixture dan dokumen target bukan bukti.
- Bisection untuk batch arbitrer: test yang ditemukan berfokus pada seeded regression.
- T42-a membuktikan korelasi lokal pada LiteLLM v1.110.2 dengan fake provider. Lookup di database proxy memakai `public."LiteLLM_SpendLogs"` dengan hash SHA256 run key dan UUID pra-kirim dari `x-litellm-call-id`. Receipt berbiaya nol berbeda dari row yang belum ditemukan. `gateway/transport.py` pada jalur fixture masih mengambil native request ID dari respons. Korelasi pada provider live belum diverifikasi.
- Recovery live: tidak dijalankan, dan `backend/agent.py::lifespan` tidak memasang recovery.
- Test HTTP dokumen dan test browser end-to-end untuk run/KB Preview: tidak ditemukan di snapshot. Hasil aktual test dan healthcheck tidak diverifikasi dengan menjalankan stack.
