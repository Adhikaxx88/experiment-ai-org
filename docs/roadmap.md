# Roadmap multi-agent orchestration

Sumber dokumen *Multi Agent Implementation.pdf*.

## Setup

### 1. Prepare

**Subtask:**

- [x] Install Docker dan Docker Compose.
- [ ] Siapkan file .env: API key model, master key LiteLLM, password Postgres.
- [ ] Buat akun LangSmith, ambil API key, isi ke .env.
- [x] Jalankan semua container lewat docker compose, cek semuanya sehat.

**Done when:** semua container jalan dan siap dipanggil.

### 2. Model gateway

**Subtask:**

- [ ] Tulis config LiteLLM: daftar model asli dan alias tier small, medium, large.
- [ ] Hubungkan LiteLLM ke Postgres untuk budget dan spend log.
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

### 4. Decide

**Subtask:**

- [ ] Tulis kriteria "bisa dibagi" (misalnya bagian task menyentuh file atau modul berbeda dan tidak saling butuh hasil).
- [ ] Tambahkan langkah classify di call planning orchestrator, outputnya single atau multi.
- [ ] Simpan aturan itu secara tertulis.
- [ ] Tes dengan contoh task yang jelas bisa dibagi dan yang tidak.

**Done when:** ada written rule untuk classify itu.

### 5. Plan

**Subtask:**

- [ ] Aktifkan TodoListMiddleware di orchestrator.
- [ ] Buat template brief: objective, scope, output format, tool, done criteria.
- [ ] Buat orchestrator mengisi brief dan dependency tiap subtask.
- [ ] Bangun scheduler di LangGraph: jalankan subtask yang dependency-nya sudah selesai, paralel maksimal N.
- [ ] Pasang batas M subtask per run.

**Done when:** tiap subtask punya brief dan dependency order.

### 6. Execute

**Subtask:**

- [ ] Buat worktree baru untuk tiap subagent saat ia mulai.
- [ ] Arahkan subagent bekerja hanya di worktree-nya.
- [ ] Siapkan file catatan progres sebagai memory, aktifkan SummarizationMiddleware.
- [ ] Bersihkan worktree setelah subagent selesai.

**Done when:** subagent paralel tidak saling overwrite file.

### 7. Smart router

**Subtask:**

- [ ] Tulis kriteria tier: contoh subtask untuk small, medium, dan large.
- [ ] Buat prompt router: input subtask dan sisa budget, output tier.
- [ ] Pasang ModelRouterMiddleware di tiap subagent.
- [ ] Tes router pada contoh subtask dan cek pilihannya masuk akal.

**Done when:** tiap subtask dapat tier dari router.

### 8. Quality loop

**Subtask:**

- [ ] Tulis automated check: format valid, output tidak kosong, tidak terpotong.
- [ ] Tambah Evaluator (RubricMiddleware sebagai titik awal) dengan rubric dari done criteria.
- [ ] Bangun loop LangGraph: retry di tier yang sama, maksimal 2x, membawa context sebelumnya.
- [ ] Tambah escalate naik 1 tier saat retry habis.
- [ ] Kalau large masih gagal: stop, lapor ke orchestrator sebagai task baru.

**Done when:** yang gagal di-escalate, berhenti di retry limit.

### 9. Merge queue

**Subtask:**

- [ ] Pastikan tiap subagent push ke branch sendiri, bukan ke main.
- [ ] Bangun antrean: kumpulkan branch yang pass jadi satu batch.
- [ ] Gabungkan batch, lalu jalankan tes.
- [ ] Kalau gagal, bagi batch dua dan tes ulang sampai ketemu branch yang rusak.
- [ ] Keluarkan branch yang rusak, sisanya masuk main.

**Done when:** hanya hasil yang pass masuk main.

### 10. Run control

**Subtask:**

- [ ] Pasang ModelCallLimitMiddleware dan ToolCallLimitMiddleware.
- [ ] Set retry limit.
- [ ] Bangun watchdog: deteksi agent tanpa progres, nudge dulu, lalu restart.
- [ ] Pasang kill switch lewat LangGraph interrupt.

**Done when:** run berhenti saat selesai, stuck, atau melewati limit.

### 11. Trace + budget cap

**Subtask:**

- [ ] Aktifkan LangSmith trace dan beri tag per run.
- [ ] Set budget cap di LiteLLM, dengan margin spare.
- [ ] Hitung cost per run, lalu pasang USD ceiling.
- [ ] Cek cost per run terlihat di LangSmith.

**Done when:** cost per run terlihat, run berhenti di budget cap.

## Measure

### 12. Benchmark

**Subtask:**

- [ ] Pilih subset SWE-bench, mulai dari yang kecil.
- [ ] Siapkan harness SWE-bench untuk menjalankan agent per soal.
- [ ] Jalankan dan catat pass atau gagal dan cost per soal.
- [ ] Rangkum % pass dan total cost, lalu tentukan angka M dan N dari hasilnya.

**Done when:** ada angka cost dan % task pass.

## Status di Nusa

- **1. Prepare.** Postgres, LiteLLM, dan agent sudah bisa dijalankan lewat Compose. Kredensial lokal di `.env` sudah ada. API key provider model serta akun dan API key LangSmith masih tertunda.
- **2. Model gateway.** Koneksi LiteLLM ke Postgres sudah terverifikasi. Budget dan spend log untuk panggilan model masih perlu dicek.
- **3. Base agent.** Fork Deep Agents sudah dibuat dan dipasang di image `agent`. Pengaturan peran model, tracing LangSmith, dan uji satu task end-to-end masih terbuka.
- **Frontend Nusa.** Halaman React sudah tampil dan mengambil status FastAPI. Pengiriman task, tampilan progres, dan hasil agent menjadi bagian dari integrasi UI Nusa. Lihat [arsitektur](arsitektur.md) dan [flow](flow.md).
