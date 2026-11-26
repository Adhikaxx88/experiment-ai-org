# Database dan migrasi Nusa

FastAPI mengakses database `nusa` lewat SQLAlchemy 2 dan driver `psycopg`. LiteLLM menyimpan data gateway di database `litellm`. Keduanya memakai server Postgres dan volume yang sama. Nusa memakai user database `nusa` dan password `NUSA_POSTGRES_PASSWORD` dari `.env`.

## Menjalankan migrasi

PDF menempatkan migrasi sebagai job sekali jalan di Step 1, di luar empat container runtime. Pada `docker compose up --build --wait`, job `migrate` menunggu Postgres, menyiapkan user dan database `nusa`, lalu menjalankan `alembic upgrade head`. Compose menunggu job selesai dengan status `Exited (0)` sebelum menjalankan agent.

Untuk menerapkan revisi baru pada stack yang sudah dibuild, jalankan dari root proyek.

```powershell
docker compose run --rm migrate
```

Tambahkan `--build` jika dependency Python atau Dockerfile berubah. Alembic mencatat revisi yang sudah diterapkan di tabel `alembic_version`. Perintah yang sama bisa dijalankan lagi setelah sukses.

Untuk melihat revisi aktif dan memeriksa kesesuaian model ORM dengan schema, jalankan perintah berikut setelah migrasi sukses.

```powershell
docker compose run --rm migrate alembic -c migration/alembic.ini current
docker compose run --rm migrate alembic -c migration/alembic.ini check
```

[Readiness agent](http://127.0.0.1:4675/ready) mengembalikan `{"status":"ok"}` saat FastAPI berhasil membaca tabel `runs`.

## Tabel aplikasi

Revisi `0001` membuat tabel `runs`. Satu baris mewakili satu task dari user. Tabel menyimpan instruksi, status, mode `single` atau `multi`, tahap terakhir, hasil atau error, dan waktu eksekusi. Model Python `Run` mendefinisikan cara backend membaca dan menulis data tersebut. [Model ORM](../backend/models.py) · [SQL upgrade](../migration/versions/0001_create_runs.up.sql) · [SQL downgrade](../migration/versions/0001_create_runs.down.sql)

Revisi `0002` menambahkan tiga tabel untuk menyimpan pekerjaan di dalam sebuah run. [SQL upgrade](../migration/versions/0002_create_subtasks.up.sql) · [SQL downgrade](../migration/versions/0002_create_subtasks.down.sql)

| Tabel | Data yang disimpan |
| --- | --- |
| `subtasks` | Run induk, brief JSON, status, hasil, branch, commit, dan waktu eksekusi. |
| `subtask_dependencies` | Subtask yang menunggu dan subtask prasyarat. Keduanya harus berada di run yang sama. |
| `subtask_attempts` | Subtask induk, nomor percobaan, tier `small`, `medium`, atau `large`, status, evaluasi, error, dan waktu eksekusi. |

Setiap dependency unik dan hanya boleh menunjuk ke subtask lain. Nomor percobaan dimulai dari 1 dan unik per subtask. Scheduler akan memeriksa siklus dependency antar-subtask dan menentukan apakah hasil prasyarat sudah lolos.

## Schema yang ditambahkan di revisi 0003 dan 0004

Database aktif di volume `nusa_postgres_pgvector_data` sudah mencapai revisi `0004`. Volume Alpine lama dipertahankan di revisi `0002`. Semua kolom tambahan di `runs` dan `subtask_attempts` menerima `NULL` agar baris lama tetap bisa dibaca.

| Revisi dan tabel | Kolom | Kegunaan |
| --- | --- | --- |
| `0003` · `projects` | `id` UUID, `name` unik, `repo_path`, `default_branch` default `main`, `created_at` default `now()` | Menyimpan repo Git tujuan dan branch default untuk Step 11 dan 14. |
| `0003` · `runs` | `project_id`, `parent_run_id`, `parent_subtask_id` | Mengaitkan run ke project dan mencatat run atau subtask yang memicu task lanjutan pada Step 5 dan 11. Project boleh kosong selama target belum jelas. |
| `0003` · `runs` | `langsmith_trace_id`, `total_input_tokens`, `total_output_tokens`, `total_cost_usd` | Menyimpan trace, total token, dan biaya aktual per run untuk Step 6 dan 14. |
| `0003` · `runs` | `output_shown_at`, `output_merged_at`, `output_kb_saved_at` | Mencatat kapan masing-masing tujuan output Step 14 selesai. |
| `0003` · `subtask_attempts` | `model`, `input_tokens`, `output_tokens`, `cost_usd`, `langsmith_run_id` | Menyimpan nama model selain tier, penggunaan token, biaya, dan trace tiap attempt untuk Step 5 dan 6. |
| `0004` · `merge_batches` | `id` UUID, `project_id`, `parent_batch_id`, `status`, `test_result`, `created_at`, `started_at`, `finished_at` | Menyimpan batch Step 11 per project. `parent_batch_id` mencatat batch asal saat batch gagal dibelah. |
| `0004` · `merge_batch_items` | `batch_id`, `subtask_id`, `position`, `status` | Menyimpan urutan subtask dalam batch dan hasil merge masing-masing. Primary key gabungan adalah `(batch_id, subtask_id)`. |

Token memakai `BIGINT`. Biaya dalam USD memakai `NUMERIC(12,6)`. Aplikasi akan mengisi biaya pada attempt dan total pada run di database `nusa`. Perhitungan itu memakai data dari aplikasi karena jeda penulisan spend log LiteLLM belum terkonfirmasi. Batas retry tetap merupakan aturan runtime.

Status batch memakai `VARCHAR(16)` dengan pilihan `queued`, `testing`, `passed`, `failed`, dan `split`. Item batch memakai `queued`, `merged`, dan `broken`. Keduanya default `queued`. Batch punya `created_at` wajib dengan default `now()`. `started_at` dan `finished_at` opsional. Semua waktu memakai `TIMESTAMPTZ`.

Index tersedia untuk `runs.project_id`, `runs.parent_run_id`, dan `merge_batch_items.subtask_id`. SQLAlchemy membuat UUID dengan `uuid4()`. Pada insert SQL langsung, pengisi data perlu menentukan UUID.

[SQL 0003](../migration/versions/0003_create_projects_and_run_metadata.up.sql) · [SQL 0004](../migration/versions/0004_create_merge_batches.up.sql) · [Model ORM](../backend/models.py)

### ERD revisi 0004

```mermaid
erDiagram
    projects |o--o{ runs : project_target
    runs |o--o{ runs : parent_run
    subtasks |o--o{ runs : parent_subtask
    runs ||--o{ subtasks : memiliki
    subtasks ||--o{ subtask_attempts : memiliki
    subtasks ||--o{ subtask_dependencies : menunggu
    subtasks ||--o{ subtask_dependencies : menjadi_prasyarat
    projects ||--o{ merge_batches : memiliki
    merge_batches |o--o{ merge_batches : parent_batch
    merge_batches ||--o{ merge_batch_items : memuat
    subtasks ||--o{ merge_batch_items : dilacak
```

- Jika run atau subtask asal dihapus, referensi `parent_run_id` atau `parent_subtask_id` di run lanjutan menjadi `NULL`.
- Project dan parent batch yang masih dirujuk dilindungi oleh `ON DELETE NO ACTION`.
- Jika batch atau subtask dihapus, item batch yang merujuknya ikut dihapus. Orchestrator bisa membaca `subtask_id` dari item `broken` untuk membuat task lanjutan dengan `runs.parent_subtask_id`.

Downgrade ke `0002` menghapus tabel dan kolom yang ditambahkan oleh `0003` dan `0004` beserta isinya. Kolom lama dan data lama di tabel `0002` tetap tersedia.

## Penyimpanan yang direncanakan

### Sesi dan KB (Step 13)

| Tabel | Rencana kolom dan relasi | Status |
| --- | --- | --- |
| `sessions` | `id`, `project_id` ke `projects.id`, `created_at`. Satu project bisa punya banyak sesi. | Belum tersedia |
| `session_messages` | `id`, `session_id` ke `sessions.id`, `role`, `content`, `created_at`. Menyimpan riwayat pesan dan prompt per sesi. | Belum tersedia |
| `kb_documents` | `id`, `project_id` ke `projects.id`, `source` dengan pilihan `history`, `document`, `user_input`, `agent_output`. `status` `ok` atau `error` untuk output agent. `run_id` dan `session_id` menunjuk ke `runs.id` dan `sessions.id` sebagai sumber jika ada. | Belum tersedia |
| `kb_chunks` | `id`, `document_id` ke `kb_documents.id`, `chunk_no`, `content`, dan `embedding` bertipe vektor. Satu dokumen bisa punya banyak potongan. | Belum tersedia |

Pemilihan model embedding dan dimensi vektor dilakukan saat implementasi Step 13. Tabel dan isi KB backend belum dibuat.

### Uji restore pgvector

Pada 26 November 2026, volume Compose `nusa_postgres_data` menjalankan PostgreSQL 16.15 Alpine dengan Alembic `0002`. Restore memakai image `pgvector/pgvector:pg16` (PostgreSQL 16.15 Debian) dan volume baru `nusa_postgres_pgvector_data`.

1. Dengan seluruh service aplikasi berhenti, jalankan hanya Postgres sumber. Catat jumlah baris tiap tabel dengan `count(*)` dan periksa sesi lain yang bisa menulis.
2. Gunakan `pg_dump -U litellm -Fc --create -d <database>` untuk `litellm` dan `nusa`. Simpan stdout sebagai byte ke host. Dump, daftar isi dari `pg_restore --list`, dan hitungan baris tersimpan di `backups/20261126-214949/` yang diabaikan Git.
3. Inisialisasi volume tujuan dengan superuser `litellm` dan database awal `postgres`. Salin role memakai `pg_dumpall --roles-only` melalui memori. Lewati perintah pembuatan role `litellm` yang sudah ada dan pertahankan atribut role serta verifier password asli. Jalankan `pg_restore --exit-on-error --create -U litellm -d postgres` untuk masing-masing dump.
4. Cocokkan owner database, ekstensi awal, revisi Alembic dan jumlah baris per tabel. Salinan identik pada 108 tabel LiteLLM (235 baris) dan 5 tabel Nusa (1 baris). Jalankan `CREATE EXTENSION IF NOT EXISTS vector` di `nusa`. Uji jarak dengan dua baris di tabel sementara dalam transaksi, lalu lakukan rollback. Hasil jarak L2 adalah 1 dan 5. Database `litellm` hanya memiliki `plpgsql`.
5. Setelah restore di revisi `0002` lolos, hentikan Postgres sementara dan arahkan service `postgres` ke image serta volume baru. Jalankan `docker compose up -d --no-deps --wait postgres` dan periksa mount serta revisi sebelum memulai service lain.
6. Dengan persetujuan untuk volume baru, jalankan `docker compose up -d --no-deps migrate` lalu `docker wait nusa-migrate-1`. Exit code `0` dan revisi `0004` mengonfirmasi upgrade. Tabel baru `projects`, `merge_batches`, dan `merge_batch_items` kosong. Seluruh 113 tabel asal masih cocok hitungan barisnya.
7. Mulai LiteLLM, agent, dan frontend. Periksa keempat healthcheck, status koneksi DB di LiteLLM, respons agent pada `/health` dan `/ready`, serta frontend pada `/` dan `/api/health`. Hentikan kembali service untuk memulihkan kondisi semula.

Hitungan sebelum backup, setelah restore, setelah migrasi, dan setelah penghentian service disimpan masing-masing dalam `rows-before.json`, `rows-restored.json`, `rows-after-migrate.json`, dan `rows-after-health.json` di folder backup. Satu baris `LiteLLM_ProxyWorkerHeartbeat` masih ada setelah restore dan migrasi. Tabel ini mencatat worker aktif. LiteLLM v1.110.2 membersihkan baris worker saat shutdown dan memangkas heartbeat yang kedaluwarsa. Penurunan dari satu baris ke nol setelah uji operasional konsisten dengan perilaku ini. Hitungan semua tabel lain tetap sama. [Kode heartbeat](https://github.com/BerriAI/litellm/blob/v1.110.2/litellm/proxy/db/proxy_worker_heartbeat.py#L23-L52) · [Handler shutdown](https://github.com/BerriAI/litellm/blob/v1.110.2/litellm/proxy/proxy_server.py#L1441-L1447)

Simpan volume Alpine `nusa_postgres_data` dan backup sampai knowledge base Step 13 terverifikasi berfungsi di volume baru. Pertahankan `/backups/` di `.gitignore` karena dump LiteLLM dapat memuat konfigurasi atau kredensial.

**Pemeriksaan integritas di volume baru.** Sebelum menjalankan job migrasi, pastikan revisi hasil restore adalah `0002` dan daftar tabel beserta hitungan setiap tabel cocok dengan catatan sebelum backup. Hentikan proses jika salah satu berbeda. Pada revisi `0004`, keempat tabel kerja lama masih kosong. Uji dengan role aplikasi `nusa` di dalam transaksi memastikan 10 kolom baru di `runs` dan 5 kolom baru di `subtask_attempts` menerima `NULL` saat insert hanya mengisi kolom lama.

Insert dengan relasi valid berhasil. Status ilegal pada `merge_batches` dan `merge_batch_items` ditolak dengan SQLSTATE `23514`. Referensi ke project yang tidak ada pada `runs` dan `merge_batches` ditolak dengan `23503`. Setelah `ROLLBACK`, jumlah baris setiap tabel Nusa sama dengan sebelum pengujian.

**Pemulihan volume lama.** Hentikan penulisan sebelum mengalihkan Compose kembali ke `postgres:16-alpine` dan `nusa_postgres_data`. Volume ini mencerminkan kondisi sebelum peralihan. Jika sudah ada penulisan aplikasi baru, simpan dan rekonsiliasi data tersebut sebelum rollback. Untuk mempertahankan revisi `0002`, gunakan checkout kode dan direktori migrasi dari sebelum `0003` dan `0004`. Job normal menerapkan `head` dari checkout tersebut. [Job migrasi](../migration/upgrade.py) · [Readiness](../backend/agent.py)

### Hasil benchmark (Step 7)

| Tabel | Rencana kolom dan relasi | Status |
| --- | --- | --- |
| `benchmark_runs` | `id`, `benchmark`, `created_at`, `finished_at`. Satu sesi pengukuran bisa punya banyak hasil soal. | Belum tersedia |
| `benchmark_results` | `id`, `benchmark_run_id` ke `benchmark_runs.id`, `instance_id`, `passed`, `cost_usd`, `run_id` ke `runs.id`. Menyimpan hasil dan biaya per soal. | Belum tersedia |

### Checkpoint LangGraph

Penyimpanan checkpoint **belum tersedia**. Saat integrasi diaktifkan, library checkpointer LangGraph akan membuat dan mengelola tabelnya. Migrasi aplikasi tidak mendefinisikan tabel checkpoint.

## Menambah perubahan schema

Tambahkan setiap perubahan schema sebagai revisi baru di `migration/versions/`. Tulis perubahan di `*.up.sql` dan operasi rollback di `*.down.sql`. File revisi `.py` dengan nama dasar yang sama menyimpan ID revisi dan memanggil kedua file SQL. Untuk pola pemanggilannya, lihat [revisi 0001](../migration/versions/0001_create_runs.py).

Perbarui model SQLAlchemy sesuai revisi, lalu jalankan migrasi dan `alembic check`.
