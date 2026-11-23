# Alur request dan eksekusi agent

## Alur yang sudah jalan

1. Browser membuka halaman Nusa di `127.0.0.1:1729`.
2. React memanggil `GET /api/health` untuk mengambil status backend.
3. Vite menghapus prefix `/api` dan meneruskan request ke `http://agent:8000/health` lewat jaringan Compose.
4. FastAPI mengembalikan `{"status":"ok"}`. Sidebar menampilkan **Backend connected**.

Implementasinya ada di [React](../frontend/src/main.tsx), [proxy Vite](../frontend/vite.config.ts), dan [FastAPI](../backend/agent.py).

Compose memanggil `/ready` untuk mengecek kesiapan backend. Endpoint itu menggunakan SQLAlchemy dan `psycopg` untuk membaca tabel `runs`. Lihat [database dan migrasi](database.md).

Saat user memilih **Run task** di mode **Preview**, browser menampilkan progres, subtask, dan diff sampel. **History** menyimpan run dan hubungan sesi di penyimpanan lokal browser.

## Alur run yang direncanakan

Satu run dimulai saat user mengirim satu task. Rancangan API memakai `POST /runs` untuk membuat run dan mengembalikan ID. Frontend memakai `GET /runs/{id}` untuk membaca status, progres, dan hasil.

```mermaid
flowchart TD
    Start[User mengirim task] --> Decide{Ada bagian mandiri?}
    Decide -->|Tidak| Single[Jalankan satu agent]
    Decide -->|Ya| Plan[Buat brief dan dependency]
    Plan --> Schedule[Jadwalkan subtask yang siap]
    Schedule --> Route[Pilih tier]
    Route --> Execute[Kerjakan di worktree]
    Execute --> Check{Lolos evaluasi?}
    Check -->|Ya| Merge[Merge queue dan tes gabungan]
    Check -->|Tidak| Retry{Jatah retry masih ada?}
    Retry -->|Ya| Execute
    Retry -->|Habis| Escalate{Ada tier lebih tinggi?}
    Escalate -->|Ya| Route
    Escalate -->|Tidak| Replan[Lapor ke orchestrator untuk replan]
    Merge --> Verify[Periksa hasil milestone]
    Verify --> Result[Kembalikan hasil run]
    Single --> Result
```

1. **Tentukan jalur.** Orchestrator memilih single-agent atau multi-agent saat planning. Di jalur multi-agent, orchestrator menulis brief dan dependency untuk setiap bagian.
2. **Jadwalkan dan kerjakan.** Scheduler menjalankan subtask setelah dependency-nya lolos. Batas `M` mengatur jumlah subtask per run dan `N` mengatur jumlah subagent yang jalan bersamaan. Router memilih tier dan subagent menulis hasil ke branch miliknya.
3. **Periksa hasil.** Pemeriksaan otomatis memvalidasi output. Evaluator membandingkan hasil dengan kriteria di brief. Jika gagal, percobaan berikutnya memakai konteks dan temuan sebelumnya.
4. **Batasi retry.** Setelah percobaan awal, sistem bisa retry maksimal dua kali di tier yang sama. Jika habis, naik satu tier dari `small` ke `medium`, lalu ke `large`. Jika `large` habis, kirim temuan ke orchestrator untuk menentukan rencana berikutnya.
5. **Gabungkan dan uji.** Merge queue mengumpulkan branch yang lolos, menguji hasil gabungan, dan membagi batch yang gagal untuk mencari penyebabnya. Setelah semua bagian milestone lolos, evaluator memeriksa hasil keseluruhan sebelum orchestrator melanjutkan atau mengakhiri run.

## Kontrol selama run

- Limit model call, tool call, dan retry membatasi jumlah kerja. Watchdog mengirim pengingat saat progres macet dan me-restart agent bila diperlukan. Rancangan juga menyediakan penghentian manual.
- LiteLLM menerapkan budget gateway. Backend menghitung batas biaya untuk satu run. LangSmith mencatat model, token, dan biaya tiap panggilan untuk ditelusuri.

Urutan implementasi ada di [roadmap](roadmap.md). Pembagian service dan penyimpanannya ada di [arsitektur](arsitektur.md).
