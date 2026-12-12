# Alur request dan eksekusi agent

## Alur yang sudah jalan

1. Browser membuka halaman Nusa di `127.0.0.1:1729`.
2. React memanggil `GET /api/health` untuk mengambil status backend.
3. Vite menghapus prefix `/api` dan meneruskan request ke `http://agent:8000/health` lewat jaringan Compose.
4. FastAPI mengembalikan `{"status":"ok"}`. Sidebar menampilkan **Backend connected**.

Implementasinya ada di [React](../frontend/src/main.tsx), [proxy Vite](../frontend/vite.config.ts), dan [FastAPI](../backend/agent.py).

Compose memanggil `/ready` untuk mengecek kesiapan backend. Endpoint itu menggunakan SQLAlchemy dan `psycopg` untuk membaca tabel `runs`. Lihat [database dan migrasi](database.md).

Saat user memilih **Run task** di mode **Preview**, browser menampilkan progres, subtask, biaya, dan diff sampel. Tombol **Stop run** menghentikan simulasi. **History** membaca riwayat dan hubungan sesi dari penyimpanan lokal browser. Panel **Details** menampilkan `1 retry per tier` sebagai batas sampel. Lihat [logika Preview](../frontend/src/preview.ts) dan [panel Details](../frontend/src/run-progress.tsx).

## Alur run yang direncanakan

Saat task masuk lewat frontend web, backend di container `agent` menentukan project target dari input user. Jika target belum jelas, orchestrator bertanya kepada user. Setelah target jelas, orchestrator bisa mengambil context dari knowledge base (KB) project itu. API task, project, dan KB masih dalam rencana. Lihat [keputusan kontrak API](archive/roadmap-14-step.md#perlu-keputusan).

Diagram ini menunjukkan alur target saat step inti dan tahap lanjut sudah terhubung.

```mermaid
flowchart TD
    Start[Task masuk dari frontend] --> Target{Project target jelas?}
    Target -->|Belum| Ask[Orchestrator bertanya ke user]
    Ask --> Target
    Target -->|Ya| Context[Ambil context dari KB project target]
    Context --> Decide{Ada bagian mandiri?}
    Decide -->|Tidak| Single[Jalankan satu agent]
    Decide -->|Ya| Plan[Buat brief dan dependency]
    Plan --> Schedule[Jadwalkan subtask yang siap]
    Schedule --> Route[Pilih tier]
    Route --> Execute[Kerjakan di worktree]
    Execute --> Check{Lolos evaluasi subtask?}
    Check -->|Ya| Done[Catat hasil subtask]
    Check -->|Tidak| Retry[1 retry per tier, 2 call per tier. Eskalasi jika retry gagal]
    Retry -->|Lolos| Done
    Retry -->|Large tetap gagal| Replan[Hentikan subtask. Lapor sebagai task baru]
    Done --> Result[Ringkas hasil setelah run selesai]
    Replan --> Result
    Single --> Result
```

1. **Tentukan jalur.** Orchestrator memilih single-agent atau multi-agent dalam call planning yang sama dengan Step 9. Di jalur multi-agent, orchestrator menulis brief dan dependency untuk setiap bagian. Setiap brief membawa potongan KB yang relevan untuk subtask tersebut.
2. **Jadwalkan dan kerjakan.** Scheduler menjalankan subtask setelah dependency-nya lolos. Jumlah subtask per run (`M`) dan batas subagent paralel (`N`) masih **TBD**. Router mempertimbangkan brief dan sisa budget. Subagent menulis hasil ke branch miliknya.
3. **Periksa hasil.** Pemeriksaan otomatis memvalidasi output. Setiap subagent punya satu evaluator dengan kode yang sama. PDF menyebut evaluator dipanggil sekali per subtask. Subtask paralel dinilai terpisah. Kegagalan hanya memicu retry atau eskalasi pada subtask yang gagal. Jadwal evaluasi setelah retry masih [perlu keputusan](archive/roadmap-14-step.md#perlu-keputusan).
4. **Batasi retry.** Step 5 memakai 1 retry per tier (2 call per tier). Jika attempt awal gagal, retry sekali di tier yang sama dengan membawa context sebelumnya. Jika retry gagal, naik satu tier dan ulangi dari attempt awal. Jika retry di tier `large` gagal, hentikan subtask, laporkan ke orchestrator sebagai task baru, dan simpan catatan error untuk KB.
5. **Ringkas hasil.** Setelah run selesai, orchestrator membaca format output di brief untuk menentukan tujuan hasil. Satu run bisa punya beberapa tujuan.

Contoh eskalasi dimulai dengan attempt Sonnet yang gagal, lalu satu retry Sonnet yang juga gagal. Tier naik ke Opus. Jika attempt awal dan retry Opus sama-sama gagal, subtask berhenti dan orchestrator menerima laporan sebagai task baru.

## Tujuan hasil setelah run (Step 14)

```mermaid
flowchart LR
    Input[Riwayat prompt dan sesi, dokumen dan input user] --> KB[Knowledge base project]
    KB --> Run[Context untuk run]
    Run --> Output[Pilah hasil run]
    Output --> User[Frontend menampilkan ringkasan dan biaya]
    Output -->|Perubahan yang lolos| Merge[Merge queue project target]
    Output -->|Output berhasil dan error| KB
```

- **Frontend.** Setiap run menampilkan ringkasan hasil dan biaya aktual. User bisa menambah atau mengedit isi KB lewat halaman project.
- **Repo target.** Queue Step 11 menggabungkan perubahan yang lolos bersama branch task sebelumnya yang masih dalam antrean, lalu menguji batch. Jika batch gagal, queue membagi batch dan menguji ulang untuk mengisolasi branch yang rusak. Queue mengeluarkan branch itu dan melaporkannya ke orchestrator sebagai task baru. Hanya hasil yang lolos masuk ke `main`.
- **KB project.** Output berhasil dan error masuk ke KB project yang sama bersama sumber, ID run, dan status. Ingest memecah isi menjadi potongan dan membuat embedding melalui alias LiteLLM. Pencarian dengan pgvector mengambil context yang relevan untuk brief pada run berikutnya.

## Stop run di frontend

Step 1 mempertahankan **Stop run** sebagai fitur frontend. Penghentian run live masih menunggu kontrak API dan mekanisme pembatalan di agent. Step 12 tetap mencakup limit runtime dan watchdog.

## Kontrol yang direncanakan selama run

- **Step 6.** LiteLLM akan menegakkan budget gateway. Spare margin masih **TBD**. Agent akan menegakkan batas biaya per run. LangSmith akan mencatat model, token, dan biaya tiap panggilan.
- **Step 12.** Limit panggilan model, panggilan tool, dan retry membatasi jumlah kerja. Watchdog mendeteksi agent yang macet, mengirim nudge, lalu me-restart agent jika masih macet.

Urutan implementasi terbaru ada di [roadmap](roadmap.md). Pembagian service dan penyimpanannya ada di [arsitektur](arsitektur.md).
