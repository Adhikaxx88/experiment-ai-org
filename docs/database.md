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

## Penyimpanan yang direncanakan untuk Step 13 dan 14

Revisi lokal `0002` punya tabel run, subtask, dependency, dan attempt. Schema untuk project, sesi, dan knowledge base (KB) serta penyimpanan checkpoint LangGraph belum dibuat.

| Data | Kebutuhan |
| --- | --- |
| Project target | Catat nama, repo Git, dan KB milik project. Hubungkan run dengan project target yang ditentukan saat task masuk. |
| Riwayat prompt dan sesi | Riwayat dari project yang sama menjadi sumber KB. History Preview saat ini tersimpan di browser. |
| Dokumen dan input user | Simpan dokumen serta input yang user tambah atau edit di KB project. |
| Output agent | Simpan hasil yang berhasil dan catatan error di KB project yang sama dengan ID asal run dan statusnya. |
| Potongan dan embedding | Hubungkan setiap potongan ke sumbernya. Cari potongan dengan pgvector dalam KB project target, lalu kembalikan context yang relevan untuk brief subtask. |

Stack lokal memakai `postgres:16-alpine`, yaitu PostgreSQL mayor 16. Kandidat image untuk Step 13 adalah `pgvector/pgvector:pg16` karena memakai mayor Postgres yang sama. [Compose](../compose.yaml) · [Tag resmi pgvector](https://github.com/pgvector/pgvector#docker)

Ekstensi `vector` belum aktif di database `nusa`. Step 13 masih memerlukan revisi SQL untuk mengaktifkan ekstensi di database KB. Cara memindahkan volume dari image Alpine ke image pgvector perlu diputuskan sebelum rollout. Lihat [topologi target PDF](arsitektur.md#topologi-target-pdf) dan [perlu keputusan](roadmap.md#perlu-keputusan).

## Menambah perubahan schema

Tambahkan setiap perubahan schema sebagai revisi baru di `migration/versions/`. Tulis perubahan di `*.up.sql` dan operasi rollback di `*.down.sql`. File revisi `.py` dengan nama dasar yang sama menyimpan ID revisi dan memanggil kedua file SQL. Untuk pola pemanggilannya, lihat [revisi 0001](../migration/versions/0001_create_runs.py).

Perbarui model SQLAlchemy sesuai revisi, lalu jalankan migrasi dan `alembic check`. LangGraph akan membuat tabel checkpoint saat penyimpanan state workflow diaktifkan.
