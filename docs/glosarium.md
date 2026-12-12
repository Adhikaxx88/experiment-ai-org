# Glosarium Nusagent

Acuan: `main` pada `a70b996`. **implemented**: tersambung ke stack normal dan ada pengujian; **fixture**: terbatas pada harness atau data/provider palsu; **stubbed**: placeholder atau keluaran sampel; **missing**: diharapkan tetapi tidak ditemukan implementasinya. `unverified` berarti bukti yang ada tidak cukup.

| Istilah | Arti di repo | Status dan rujukan |
| --- | --- | --- |
| Alembic | Runner migrasi skema aplikasi sampai `head`. | implemented · `migration/upgrade.py` (`upgrade`), `compose.yaml` (`migrate` dan healthcheck `agent`) |
| Attempt | Satu usaha subtask; menyimpan nomor, tier, status, dan, bila ada, model serta biaya. | implemented untuk skema · `backend/models.py` (`SubtaskAttempt`), `migration/versions/0002_create_subtasks.up.sql`, `migration/versions/0003_create_projects_and_run_metadata.up.sql`; fixture untuk kontrak eksekusi · `contracts/__init__.py` (`Attempt`) |
| Bisect | Mencari prefix pertama batch berurutan yang gagal dalam skenario satu regression. | fixture · `merge/t15.py` (`Fixture.bisect_failure`), `merge/test_t15.py` |
| Budget stop | Penolakan anggaran menutup dispatch berikutnya; bukan verdict bahwa kode gagal. | fixture · `gateway/budget.py` (`BudgetExceeded`), `executor/quality.py` (`run_quality`), `orchestrator/test_runtime_dispatch.py` |
| Combined test | Pemeriksaan pada satu checkout yang berisi commit artifact gabungan, bukan test tiap subtask sendiri. | fixture · `merge/t19.py` (`merge_artifacts`, `nested_calculator_check`), `merge/test_t19.py` |
| Deep Agents | Dependency Git ter-pin; fixture calculator memanggil `create_deep_agent` untuk planning dan execution lewat proxy. | fixture · `pyproject.toml`, `docker/fixtures/calculator_agent.py` (`model_step`), `docker/fixtures/calculator_probe.py` |
| Dependency | Parent subtask harus sukses sebelum child dilepas. | fixture · `orchestrator/scheduler.py` (`release_ready`), `orchestrator/test_scheduler.py`; relasi skema · `migration/versions/0002_create_subtasks.up.sql` |
| done_when | Kriteria selesai pada brief; di quality loop dicek setelah patch scope dan build/lint. | fixture · `contracts/__init__.py` (`Subtask`), `executor/quality.py` (`QualityChecks`, `run_quality`) |
| Embedding | Vektor tiga komponen untuk ingest/search KB fixture; provider palsu menghasilkan vektor deterministik. | fixture · `kb/fixture.py` (`embed`, `vector`), `kb/provider.py` (`embed`), `kb/test_fixture.py` |
| Escalation | Setelah dua usaha pada tier yang sama tidak lolos, quality loop pindah ke tier berikutnya. | fixture · `executor/quality.py` (`run_quality`), `executor/test_quality.py` |
| Evaluator | Pemeriksa rubric setelah pemeriksaan deterministik lolos; fixture integration memakai alias `evaluator-medium`. | fixture · `executor/quality.py`, `executor/integration.py` (`execute_fixture`), `executor/test_quality.py` |
| FAIL_TO_PASS | Kelompok tes evaluasi yang gagal pada base dan harus lulus setelah perbaikan. | planned, roadmap PM Step 7. |
| Fixture | Lingkungan terisolasi untuk skenario khusus; provider palsu dan database disposable dapat dipasang bersama. | fixture · `kb/fixture.compose.yaml`, `kb/check_fixture.py` |
| Hold | Nilai maksimum yang menahan kapasitas pada kedua cap sebelum call. | Skema aplikasi tersedia pada 0005. Admission produk masih direncanakan dalam [T41-a](../kb/T26-a-schema-spec.md). Probe native strict adalah fixture. |
| Reservasi | Catatan durable untuk satu call, dengan UUID, scope, run, hold dan statusnya. | Skema 0005. |
| Admission | Keputusan kebijakan kedua cap yang menyimpan reservasi dan hold sebelum call. | Planned, T41-a. |
| Dispatch claim | Otorisasi terpisah yang memakai fence aktif setelah mapping korelasi disimpan. | Planned, T41-a. |
| Provider send | Pengiriman request setelah claim berhasil. | Planned pada jalur durable, T41-a. |
| Settlement | Memakai receipt otoritatif untuk mencatat biaya efektif tepat sekali. | Planned pada jalur durable, T41-a. |
| Intake | Menerima laporan `ExhaustedLarge`, membuat follow-up unik, dan tidak membebaskan child yang masih bergantung pada task asal. | fixture · `orchestrator/scheduler.py` (`apply_reports`), `orchestrator/test_runtime_dispatch.py` |
| Integration branch | Jalur sementara untuk merangkai commit sebelum combined test; adapter T19 memakai checkout detached disposable. | fixture · `merge/t15.py` (`Fixture.integrate`), `merge/t19.py` (`merge_artifacts`), `merge/test_t19.py` |
| Knowledge base (KB) | Entri dan hasil run disimpan per project; chunk dokumen boleh tidak punya run asal. | fixture · `kb/fixture.py` (`initialize`, `ingest`, `search`), `kb/runtime_web.py` (`persist`), `kb/probe.py` |
| LangGraph | Scheduler memakai `StateGraph` untuk stop, laporan hasil, dan pelepasan job siap. | fixture · `orchestrator/scheduler.py`, `orchestrator/test_scheduler.py` |
| LangSmith | Output trace untuk panggilan model; probe cost/trace memakai penerima lokal, bukan layanan akun nyata. | fixture · `gateway/cost_trace.py` (`record_attempt`), `gateway/cost_trace_fakes.py` (`TraceReceiver`), `gateway/cost_trace_probe.py` |
| Ledger | Catatan lokal run/attempt, receipt ID, penggunaan token dan biaya aktual dari bukti spend. | fixture · `gateway/cost_trace.py` (`create_ledger`, `record_attempt`), `gateway/run_transport_probe.py` |
| LiteLLM | Proxy model; stack normal memeriksa koneksi Postgres, sedangkan key budget dan model palsu diuji terpisah. | implemented untuk readiness · `compose.yaml`; fixture untuk dispatch/key · `gateway/budget.py`, `gateway/budget_probe.py` |
| Merge queue | Memilih branch yang siap sesuai dependency dan memeriksa gabungan sebelum artifact dianggap layak. | fixture · `merge/t15.py` (`next_ready`, `Fixture.integrate`), `merge/test_t15.py` |
| Migration head | Revisi terakhir untuk `upgrade(..., "head")`. Baseline ini memiliki head tunggal `0005`. | implemented, `migration/versions/0005_product_schema.py`. |
| PASS_TO_PASS | Kelompok tes evaluasi yang sudah lulus pada base dan harus tetap lulus setelah perbaikan. | planned, roadmap PM Step 7. |
| pgvector | Extension yang diaktifkan untuk database aplikasi; fixture KB memakai `vector(3)`. | implemented untuk provisioning · `compose.yaml` (`migrate`); fixture untuk search · `kb/fixture.py`, `kb/test_fixture.py` |
| Probe | Program pemeriksaan suatu skenario, biasanya mengukur provider calls, biaya, state, atau artifact. | fixture · `gateway/budget_probe.py` (`main`), `orchestrator/runtime_probe.py` (`verify_case`) |
| Promotion | Gate fixture yang menuntut persetujuan dan kecocokan commit integration dengan commit yang diuji. | fixture · `merge/t15.py` (`promotion_allowed`), `merge/test_t15.py` |
| Quality loop | Patch scope, build/lint, done_when, regression, lalu evaluator bila ada rubric; menangani retry dan escalation. | fixture · `executor/quality.py` (`run_quality`), `executor/test_quality.py` |
| Receipt | Identitas request native, penggunaan token, dan routed model yang dibaca dari respons, lalu dicocokkan ke spend native. | fixture · `gateway/transport.py` (`CompletionReceipt`, `RunTransport.settled_cost`), `gateway/run_transport_probe.py` |
| Regression | Check perilaku lama setelah perubahan; pemeriksaan gabungan dapat menangkap masalah yang tidak terlihat pada check subtask. | fixture · `executor/quality.py` (`QualityChecks.regression`), `merge/t15.py` (`Fixture.combined_test`), `merge/test_t15.py` |
| Resolver | Dalam merge fixture, menyusun kandidat resolusi konflik dan menjalankan quality checks atas kandidat itu. | fixture · `merge/t15.py` (`Fixture.resolve_conflict`), `merge/test_t15.py` |
| Router | Fixture memilih tier dari brief/routing policy; auto-router stack normal yang memilih dari sisa budget tidak tersambung. | fixture · `orchestrator/coordinator.py` (`plan_calculator`), `executor/quality.py`; missing untuk router live · `backend/agent.py`, `docs/archive/roadmap-14-step.md` (Step 4) |
| Rubric | Kriteria tambahan pada subtask yang hanya memicu evaluator setelah semua check sebelumnya lolos. | fixture · `contracts/__init__.py` (`Subtask.rubric`), `executor/quality.py`, `executor/test_quality.py` |
| Run | Unit kerja satu goal; tabel normal menyimpan status run, sementara fixture mendorong lifecycle eksekusi. | implemented untuk skema dan readiness; fixture untuk lifecycle, `orchestrator/runtime.py::start_fixture`. |
| Stopped | Run berhenti dengan alasan `budget`, `limit`, `user`, atau `config`. | Kontrak produk [T29-a](specs/T29-a-api-contract.md). |
| Interrupted | Terminal akibat kehilangan owner atau fence. Artefak dipertahankan dan run tidak lanjut otomatis. | Kontrak recovery [T27-a](specs/T27-a-recovery-spec.md). |
| Cancelled (legacy) | Status lama tetap dapat dibaca. Jika tidak ada alasan tersimpan, tampilkan alasan null. | Kontrak pembaca [T29-a](specs/T29-a-api-contract.md). |
| Scheduler | Menentukan job siap dari dependency, batas concurrency dan konflik write scope. | fixture · `orchestrator/scheduler.py` (`release_ready`), `orchestrator/test_scheduler.py` |
| Settlement | Setelah call, biaya nyata muncul di spend native; biaya dicocokkan dari receipt sebelum ledger lokal diisi. | fixture · `gateway/transport.py` (`settled_cost`), `gateway/cost_trace.py`, `gateway/budget_probe.py` |
| Stub | Pengganti deterministik untuk bagian sebenarnya; Preview mensimulasikan phase, hasil dan biaya. | stubbed · `frontend/src/preview.ts` (`getRunState`, `getCost`) |
| Subtask | Brief unit kerja dalam run, dengan tier, dependency dan kriteria selesai. | implemented untuk skema · `migration/versions/0002_create_subtasks.up.sql`; fixture untuk eksekusi · `contracts/__init__.py` dan `executor/integration.py` |
| SWE-bench | Dataset benchmark yang direncanakan untuk mengukur pass rate dan biaya; harness tidak ditemukan pada tree ini. | missing · `docs/archive/roadmap-14-step.md` (Step 7), `docs/database.md` (hasil benchmark) |
| Tier | `small`, `medium`, `large`; urutan quality loop dan alias model fixture. | fixture · `executor/quality.py` (`TIERS`), `kb/proxy.yaml`, `executor/test_quality.py` |
| Trace | Bukti langkah scheduler atau span model yang menghubungkan run, attempt, penggunaan token dan biaya. | fixture · `orchestrator/scheduler.py` (`TraceEntry`), `gateway/cost_trace.py` (`record_attempt`), `gateway/cost_trace_probe.py` |
| Verdict | Hasil evaluator: `satisfied`, `needs_revision`, `failed`, atau `grader_error`. | fixture · `executor/quality.py` (`Verdict`), `executor/test_quality.py` |
| Virtual key | Key LiteLLM yang dibuat untuk satu run, dengan daftar model, metadata run ID dan `max_budget`. | fixture · `gateway/budget.py` (`create_run_key`), `gateway/budget_window_probe.py` (`check_roles`) |
| Watchdog | Detektor macet per attempt berdasarkan clock dan progres unik; diperiksa saat checkpoint. | fixture · `control/t16.py` (`Watchdog`), `orchestrator/runtime.py` (`RunBoundary`), `control/test_t16.py` |
| Worktree | Checkout Git terpisah dengan direktori kerja dan index sendiri. | fixture, `executor/worktrees.py`. |
| Branch ref | Nama Git yang menunjuk ke commit dan dapat dipindahkan. | `executor/worktrees.py`, [T33-a](specs/T33-a-merge-queue-spec.md). |
| Commit SHA | Identitas tetap satu commit Git. | [T33-a](specs/T33-a-merge-queue-spec.md). |
| Pinned parent snapshot | SHA artefak parent yang lulus dan dipilih eksplisit sebagai input child. | `executor/worktrees.py`. |
| Combined base | Commit dasar gabungan untuk child, dibentuk dari run base dan snapshot parent terpilih. | `executor/worktrees.py`. |
| Exact tested SHA | Identitas commit gabungan yang benar-benar diuji. Persetujuan merujuk SHA itu, dan promosi memakai perubahan ref yang terpisah. | [T33-a](specs/T33-a-merge-queue-spec.md). |
