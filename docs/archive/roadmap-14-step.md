> **Arsip rencana 14 langkah.** Gunakan [roadmap T00–T24](../roadmap.md) untuk jadwal aktif.

# Roadmap multi-agent orchestration

Sumber desain adalah PDF *Skenario Gabung Repo Model Routing dengan LangChain Ecosystem.pdf* dan revisi aturan retry Step 5 dari user. Roadmap ini mengelompokkan 14 step dalam fase Setup, Build, Measure, Multi-agent, serta Knowledge dan output.

- **Inti:** Step 1-7. Kerangka ini dikerjakan lebih dulu.
- **Tahap lanjut:** Step 8-14. Mulai setelah step inti stabil.

Lihat [status dan gap Nusa](#status-dan-gap-nusa) untuk kondisi repo dan stack lokal.

## Setup

### 1. Prepare

Step inti ini memakai empat container runtime dan satu job migrasi database sekali jalan saat setup. Frontend menyediakan **Stop run**, dengan API di container `agent`. Di frontend Nusagent, tombol **Run task** berubah menjadi **Stop run** saat Preview berjalan. Pemilih project dan tema ada di header. Bot, label status dan bar tahap mengikuti data sampel. Status live menunggu integrasi API. [Komponen bot](../../frontend/src/bot.tsx)

**Subtask:**

- [x] Install Docker dan Docker Compose.
- [ ] Siapkan file .env: API key model, master key LiteLLM, password Postgres.
- [ ] Buat akun LangSmith, ambil API key, isi ke .env.
- [x] Siapkan frontend (container web) dan endpoint API di container agent.
- [x] Jalankan semua container lewat docker compose, cek semuanya sehat.

**Done when:** semua container jalan dan siap dipanggil.

### 2. Model gateway

**Subtask:**

- [ ] Tulis config LiteLLM: daftar model asli dan alias tier small, medium, large.
- [x] Hubungkan LiteLLM ke Postgres untuk budget dan spend log.
- [ ] Tes call ke tiap alias tier lewat satu endpoint.

**Done when:** semua tier bisa dipanggil lewat satu endpoint.

## Build

### 3. Base agent

**Subtask:**

- [x] Fork deepagents.
- [ ] Set orchestrator ke tier large dan subagent ke tier small (lewat alias LiteLLM).
- [ ] Aktifkan LangSmith trace.
- [ ] Jalankan 1 task sederhana: orchestrator memecah, subagent mengerjakan, hasil digabung.

**Done when:** 1 task jalan end-to-end.

### 4. Smart router

**Subtask:**

- [ ] Tulis kriteria tier: contoh subtask untuk small, medium, dan large.
- [ ] Buat prompt router: input subtask dan sisa budget, output tier.
- [ ] Pasang ModelRouterMiddleware di tiap subagent.
- [ ] Tes router pada contoh subtask dan cek pilihannya masuk akal.

**Done when:** tiap subtask dapat tier dari router.

### 5. Quality loop

Step inti ini menetapkan satu evaluator per subagent dengan kode yang sama. PDF menyebut evaluator dipanggil sekali per subtask. Evaluasi subtask paralel berjalan terpisah. Kegagalan hanya memicu retry atau eskalasi untuk subtask yang gagal. Revisi Step 5 menetapkan 1 retry per tier (2 call per tier). [Parameter retry](#parameter-desain) bisa disetel dari hasil Step 7.

**Subtask:**

- [ ] Tulis automated check: format valid, output tidak kosong, tidak terpotong.
- [ ] Tambah Evaluator (RubricMiddleware sebagai titik awal) dengan rubric dari done criteria.
- [ ] Bangun loop LangGraph dengan 1 retry per tier (2 call per tier). Bawa context sebelumnya saat retry.
- [ ] Tambah escalate naik 1 tier saat retry habis.
- [ ] Kalau large masih gagal: stop, lapor ke orchestrator sebagai task baru.

**Done when:** yang gagal di-escalate, berhenti di retry limit.

### 6. Trace + budget cap

**Subtask:**

- [ ] Aktifkan LangSmith trace dan beri tag per run.
- [ ] Set budget cap di LiteLLM, dengan margin spare.
- [ ] Hitung cost per run, lalu pasang USD ceiling.
- [ ] Cek cost per run terlihat di LangSmith.

**Done when:** cost per run terlihat, run berhenti di budget cap.

## Measure

### 7. Benchmark

**Subtask:**

- [ ] Pilih subset SWE-bench, mulai dari yang kecil.
- [ ] Siapkan harness SWE-bench untuk menjalankan agent per soal.
- [ ] Jalankan dan catat pass atau gagal dan cost per soal.
- [ ] Rangkum % pass dan total cost, lalu tentukan angka M dan N dari hasilnya.

**Done when:** ada angka cost dan % task pass.

## Multi-agent

### 8. Decide

**Subtask:**

- [x] Tulis kriteria "bisa dibagi" (misalnya bagian task menyentuh file atau modul berbeda dan tidak saling butuh hasil).
- [ ] Tambahkan langkah classify di call planning orchestrator, outputnya single atau multi.
- [x] Simpan aturan itu secara tertulis.
- [ ] Tes dengan contoh task yang jelas bisa dibagi dan yang tidak.

**Done when:** ada written rule untuk classify itu.

### 9. Plan

**Subtask:**

- [ ] Aktifkan TodoListMiddleware di orchestrator.
- [ ] Buat template brief: objective, scope, output format, tool, done criteria, context (potongan KB).
- [ ] Buat orchestrator mengisi brief dan dependency tiap subtask.
- [ ] Bangun scheduler di LangGraph: jalankan subtask yang dependency-nya sudah selesai, paralel maksimal N.
- [ ] Pasang batas M subtask per run.

**Done when:** tiap subtask punya brief dan dependency order.

### 10. Execute

**Subtask:**

- [ ] Buat worktree baru untuk tiap subagent saat ia mulai.
- [ ] Arahkan subagent bekerja hanya di worktree-nya.
- [ ] Siapkan file catatan progres sebagai memory, aktifkan SummarizationMiddleware.
- [ ] Bersihkan worktree setelah subagent selesai.

**Done when:** subagent paralel tidak saling overwrite file.

### 11. Merge queue

**Subtask:**

- [ ] Pastikan tiap subagent push ke branch sendiri, bukan ke main.
- [ ] Bangun antrean: kumpulkan branch yang pass jadi satu batch.
- [ ] Gabungkan batch, lalu jalankan tes.
- [ ] Kalau gagal, bagi batch dua dan tes ulang sampai ketemu branch yang rusak.
- [ ] Keluarkan branch yang rusak dan laporkan ke orchestrator sebagai task baru, sisanya masuk main.

**Done when:** hanya hasil yang pass masuk main.

### 12. Run control

**Subtask:**

- [ ] Pasang ModelCallLimitMiddleware dan ToolCallLimitMiddleware.
- [ ] Set retry limit.
- [ ] Bangun watchdog: deteksi agent tanpa progres, nudge dulu, lalu restart.

**Done when:** run berhenti saat selesai, stuck, atau melewati limit.

## Knowledge dan output

### 13. Context project

**Subtask:**

- [ ] Hubungkan sumber KB: history prompt dan session, dokumen yang diinput user, dan output agent.
- [ ] Buat penyimpanan KB per project dengan tanda sumber dan status (berhasil atau error). Prasyarat image pgvector dan ekstensi di database `nusa` sudah terpenuhi.
- [ ] Tambah alias embedding model di config LiteLLM.
- [ ] Tulis ingest: pecah dokumen jadi potongan, buat embedding, simpan.
- [ ] Tulis search: ambil potongan yang relevan per task dan masukkan ke brief (step 9).
- [ ] Tambah halaman frontend (dan endpoint API di agent): tambah dan edit KB, lihat history dan output agent.
- [ ] Tes: dokumen yang dimasukkan user ditemukan agent, dan output agent (berhasil dan error) tersimpan di KB.

**Done when:** user bisa mengisi KB lewat frontend, agent menerima potongan KB yang relevan di brief, dan output agent masuk KB.

### 14. Output loop

**Subtask:**

- [ ] Tambah field project target di task: diisi user, atau ditanyakan orchestrator kalau kosong.
- [ ] Buat daftar project: nama, repo, dan KB-nya.
- [ ] Tambah langkah pilah hasil di orchestrator setelah done: baca output format di brief, tentukan tujuan.
- [ ] Sambungkan task yang sudah oke ke merge queue (step 11).
- [ ] Sambungkan output run, berhasil maupun error, ke KB (step 13).
- [ ] Tampilkan ringkasan dan cost run ke user di frontend.

**Done when:** tiap hasil run sampai ke tujuan yang benar: tampil ke user, merge ke project, atau masuk KB.

## Status dan gap Nusa

| Step | Desain di PDF | Kondisi di repo | Gap | Bukti file atau folder |
| --- | --- | --- | --- | --- |
| 1. Prepare (**Inti**) | Empat container runtime dan satu job migrasi sekali jalan. API berada di `agent`. Frontend menyediakan **Stop run**. | **Sudah tersedia.** Compose punya empat service runtime dan job `migrate` serta `project-repos-init`. Job repo menyiapkan root pada named volume sebelum agent mulai. API menyediakan health dan readiness. Task dan **Stop run** masih **Preview**. | API aplikasi dan penghentian run live, kredensial model, serta LangSmith. | [Compose](../../compose.yaml), [API](../../backend/agent.py), [workspace web](../../frontend/src/main.tsx) |
| 2. Model gateway (**Inti**) | LiteLLM memakai Postgres untuk budget dan spend log. Tiga alias tier bisa dipanggil lewat satu endpoint. | **Sudah jalan.** Gateway terhubung ke Postgres. Daftar model kosong saat dicek. | Daftarkan dan uji alias `small`, `medium`, dan `large`. Verifikasi pencatatan spend dari panggilan model. | [Compose LiteLLM](../../compose.yaml) |
| 3. Base agent (**Inti**) | Fork Deep Agents. Orchestrator `large`, subagent `small`, trace LangSmith, dan satu task end-to-end. | **Belum dibuat.** Fork terpasang sebagai dependency. Tracing nonaktif. | Wiring model dan agent, tracing, dan uji end-to-end. | [Dependency](../../pyproject.toml), [API](../../backend/agent.py), [Compose](../../compose.yaml) |
| 4. Smart router (**Inti**) | Middleware per subagent memilih tier dari subtask dan sisa budget. | **Belum dibuat.** Attempt punya kolom tier dan UI menampilkan tier sampel. | Router, prompt, tes pilihan tier, dan kriteria tier (**TBD**). | [SQL attempts](../../migration/versions/0002_create_subtasks.up.sql), [Preview](../../frontend/src/preview.ts) |
| 5. Quality loop (**Inti**) | Satu evaluator per subagent. Aturan terbaru adalah 1 retry per tier (2 call per tier). Bawa context saat retry. Jika retry gagal, naik satu tier. Jika retry `large` gagal, hentikan subtask dan lapor ke orchestrator sebagai task baru. | **Belum dibuat** di runtime. Attempt punya evaluasi dan error. Revisi `0003` menambah referensi asal run dan subtask untuk task lanjutan. **Details** di Preview menampilkan tier, jumlah attempt dan hasil evaluator per subagent. Contoh retry habis menautkan task baru ke induknya. | Evaluator dan loop LangGraph, satu parameter retry per tier, context retry, eskalasi, dan pelaporan kegagalan. | [SQL 0003](../../migration/versions/0003_create_projects_and_run_metadata.up.sql), [panel Details](../../frontend/src/run-progress.tsx) |
| 6. Trace + budget cap (**Inti**) | Trace per run di LangSmith, cap LiteLLM dengan spare margin, dan batas biaya per run di agent. | **Belum dibuat** di runtime. Revisi `0003` menambah kolom model, trace, token, dan biaya di database `nusa`. **Result** menampilkan total biaya sampel dan rincian per tier. | Aktifkan trace, isi penggunaan aktual per attempt dan total per run, konfigurasi cap, dan tetapkan spare margin (**TBD**). | [Schema baru](../database.md#schema-yang-ditambahkan-di-revisi-0003-dan-0004), [Compose](../../compose.yaml) |
| 7. Benchmark (**Inti**) | Jalankan subset SWE-bench. Ukur pass rate dan biaya untuk menentukan `M` dan `N`. | **Belum dibuat.** Schema hasil benchmark baru dicatat sebagai rencana. | Harness, penyimpanan dan hasil per soal, rangkuman biaya dan pass rate, serta nilai `M` dan `N` dari pengukuran. | [Rencana benchmark](../database.md#hasil-benchmark-step-7), [Backend](../../backend/) |
| 8. Decide (**Tahap lanjut**) | Tentukan single-agent atau multi-agent dalam call planning yang sama dengan Step 9. | **Belum dibuat.** Aturan tertulis dan kolom mode tersedia. | Classifier dan tes kedua jalur. | [Aturan tertulis](../konsep.md#kapan-memakai-beberapa-agent), [SQL runs](../../migration/versions/0001_create_runs.up.sql), [backend](../../backend/) |
| 9. Plan (**Tahap lanjut**) | TodoListMiddleware, brief dengan potongan KB, dependency, dan scheduler LangGraph. | **Belum dibuat.** Schema punya brief JSONB dan dependency. Subtask UI masih **Preview**. | Planner, template brief, scheduler, retrieval KB, serta batas `M` dan `N` (**TBD**). | [SQL subtask dan dependency](../../migration/versions/0002_create_subtasks.up.sql), [Preview](../../frontend/src/preview.ts) |
| 10. Execute (**Tahap lanjut**) | Per subagent, sediakan worktree terisolasi, memory file, summarization, dan cleanup. | **Belum dibuat.** Git tersedia di image. Animasi editing masih **Preview**. | Buat, batasi, dan bersihkan worktree. Hubungkan memory dan summarization ke agent. | [Dockerfile](../../Dockerfile), [backend](../../backend/), [Preview](../../frontend/src/preview.ts) |
| 11. Merge queue (**Tahap lanjut**) | Tes batch branch yang lolos. Belah batch gagal, keluarkan branch rusak, dan lapor ke orchestrator sebagai task baru. | **Belum dibuat** di runtime. Revisi `0004` menyediakan batch per project, hasil tes, parent batch, dan item `broken` yang menunjuk ke subtask. **Result** menyimulasikan antrean, merge berhasil dan branch rusak dengan tautan ke task perbaikan. | Antrean, uji batch, pelaporan branch gagal lewat `runs.parent_subtask_id`, serta merge ke branch default project. | [SQL 0004](../../migration/versions/0004_create_merge_batches.up.sql), [panel Result](../../frontend/src/run-result.tsx) |
| 12. Run control (**Tahap lanjut**) | Limit panggilan model, panggilan tool, dan retry. Watchdog mengirim nudge lalu restart jika agent masih macet. | **Belum dibuat.** Backend baru menyediakan health dan readiness. | Limit runtime dan watchdog. | [backend](../../backend/) |
| 13. Context project (**Tahap lanjut**) | KB per project dari riwayat prompt dan sesi, dokumen user, input user, serta output agent berhasil atau error. Potongan KB masuk ke brief Step 9. | **Preview.** Panel KB per project menyediakan pencarian lokal, catatan, unggah teks/Markdown, riwayat prompt dan output berstatus OK/Error dengan tautan ke run asal. Revisi `0003` menyediakan tabel `projects`. Infrastruktur pgvector Step 13 siap. Database `nusa` di volume baru memakai `vector` 0.8.6 dan Alembic `0004`. Tabel dan isi KB backend belum tersedia. | Tabel sesi dan KB, alias embedding, ingest, edit dokumen, API, retrieval untuk brief, serta tes pencarian backend. | [Rencana sesi dan KB](../database.md#sesi-dan-kb-step-13), [panel KB](../../frontend/src/knowledge-base.tsx), [penyimpanan Preview](../../frontend/src/preview.ts) |
| 14. Output loop (**Tahap lanjut**) | Tentukan project saat task masuk dan tanya user jika target belum jelas. Selalu tampilkan ringkasan dan biaya. Jika task lolos, merge ke repo target bersama task sebelumnya melalui Step 11. Tulis hasil dan error ke KB. | **Preview.** Workspace menyediakan pemilih project dan kartu klarifikasi. Result menunjukkan biaya serta status tampil, merge, dan simpan KB untuk hasil dan error sampel. Revisi `0003` menyediakan project target, total biaya, dan tiga penanda output. Runtime output loop **belum dibuat**. | Resolusi project dan klarifikasi oleh orchestrator, biaya aktual, merge Git, tulis KB di backend, dan pemakaian context di run berikutnya. | [SQL 0003](../../migration/versions/0003_create_projects_and_run_metadata.up.sql), [panel Result](../../frontend/src/run-result.tsx) |

### Parameter desain

| Parameter | Status | Dasar penentuan |
| --- | --- | --- |
| Jumlah retry per tier | **1** | Satu parameter untuk seluruh tier. Attempt awal dan satu retry memberi maksimal dua call per tier. Nilai bisa disetel dari hasil tes Step 7. |
| `M`, jumlah maksimum subtask per run | **TBD** | Hasil benchmark Step 7. |
| `N`, jumlah maksimum subagent paralel | **TBD** | Hasil benchmark Step 7. |
| Kriteria tier | **TBD** | Step 2 dan 4 menyebut harga, skor benchmark, dan sisa budget. Batas dan contoh per tier masih perlu ditetapkan. |
| Spare margin budget LiteLLM | **TBD** | Step 6 memerlukan margin. Angka di PDF merupakan contoh. |

### Prioritas implementasi Nusa

1. **Jalankan kerangka inti.** Siapkan API aplikasi dan alur frontend di Step 1. Uji pengiriman task dan pembacaan hasil dengan runner uji sebelum API key tersedia. Setelah provider siap, uji tiga alias LiteLLM dan satu run agent end-to-end. Lanjutkan routing, quality loop, tracing, budget cap, dan benchmark. Lihat [alur UI dan run](../flow.md).
2. **Kerjakan tahap lanjut setelah inti stabil.** Tambahkan klasifikasi, planner, worktree, merge queue, dan watchdog. Siapkan penyimpanan project dan KB. Uji pencarian setelah alias embedding tersedia. Integrasi Step 14 mengikuti kesiapan merge queue dan penyimpanan KB.

## Perlu keputusan

1. **Evaluasi setelah retry.** PDF menyebut evaluator dipanggil sekali per subtask dan juga menetapkan retry jika evaluasi gagal. Perlu ditentukan apakah satu evaluator yang sama menilai ulang setiap attempt, atau pemeriksaan setelah retry dilakukan dengan cara lain.
2. **Kontrak API dan project target.** Kontrak API, cara orchestrator mengenali target yang ambigu dan kebijakan pindah project di tengah sesi masih perlu ditetapkan. Preview memakai satu project per sesi. Untuk **Stop run** live, tetapkan mekanisme pembatalan di agent dan cara melaporkan statusnya ke frontend.
3. **Cakupan benchmark inti.** Step 7 ada di inti, sedangkan scheduler paralel dan worktree ada di tahap lanjut. Perlu ditentukan beban uji inti dan kapan mengukur ulang `M` serta `N` setelah eksekusi paralel tersedia.
4. **Penyimpanan KB setelah rollout pgvector.** Restore di `0002` dan pemeriksaan integritas di `0004` sudah lulus pada volume baru. Ekstensi `vector` aktif di `nusa`. Model embedding dan dimensi vektor diputuskan saat implementasi Step 13. Simpan volume lama dan backup sampai KB terverifikasi berfungsi di volume baru. [Verifikasi restore dan migrasi](../database.md#uji-restore-pgvector)
5. **Salinan PDF revisi.** PDF lokal yang dapat diperiksa masih memuat aturan retry sebelumnya. Docs dan label UI mengikuti revisi Step 5 dalam instruksi terbaru. File PDF yang memuat revisi itu masih perlu dikonfirmasi.
6. **Validasi lineage dan urutan batch.** Tentukan apakah parent run dan parent subtask harus menunjuk asal yang sama. Tentukan aturan kesamaan project untuk split batch dan item batch, serta apakah `position` harus unik per batch dan dimulai dari nol atau satu.
7. **Cakupan total biaya run.** Tentukan cara memasukkan panggilan orchestrator atau evaluator yang terjadi di luar attempt subtask ke total token dan biaya run.
8. **Dokumen KB dan riwayat.** Tentukan format dan batas ukuran upload untuk backend serta cara menampilkan tautan parent jika run induk dihapus. Preview menerima file teks/Markdown lokal.
