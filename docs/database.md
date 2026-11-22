# Database dan migrasi Nusa

FastAPI mengakses database `nusa` lewat SQLAlchemy 2 dan driver `psycopg`. LiteLLM menyimpan data gateway di database `litellm`. Keduanya memakai server Postgres dan volume yang sama. Nusa memakai user database `nusa` dan password `NUSA_POSTGRES_PASSWORD` dari `.env`.

## Menjalankan migrasi

Pada `docker compose up --build --wait`, service `migrate` menunggu Postgres, membuat user dan database `nusa` jika belum ada, lalu menjalankan `alembic upgrade head`. Compose menunggu job ini sukses sebelum menjalankan agent. Job `migrate` selesai dengan status `Exited (0)`.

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

## Menambah perubahan schema

Tambahkan setiap perubahan schema sebagai revisi baru di `migration/versions/`. Tulis perubahan di `*.up.sql` dan operasi rollback di `*.down.sql`. File revisi `.py` dengan nama dasar yang sama menyimpan ID revisi dan memanggil kedua file SQL. Untuk pola pemanggilannya, lihat [revisi 0001](../migration/versions/0001_create_runs.py).

Perbarui model SQLAlchemy sesuai revisi, lalu jalankan migrasi dan `alembic check`. LangGraph akan membuat tabel checkpoint saat penyimpanan state workflow diaktifkan.
