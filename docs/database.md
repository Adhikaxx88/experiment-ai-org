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

## Tabel pertama

Revisi `0001` membuat tabel `runs`. Satu baris mewakili satu task dari user. Tabel menyimpan instruksi, status, mode `single` atau `multi`, tahap terakhir, hasil atau error, dan waktu eksekusi. Model Python `Run` mendefinisikan cara backend membaca dan menulis data tersebut. [Model ORM](../backend/models.py) · [SQL upgrade](../migration/versions/0001_create_runs.up.sql) · [SQL downgrade](../migration/versions/0001_create_runs.down.sql)

## Menambah perubahan schema

Tambahkan setiap perubahan schema sebagai revisi baru di `migration/versions/`. Tulis perubahan di `*.up.sql` dan operasi rollback di `*.down.sql`. File revisi `.py` dengan nama dasar yang sama menyimpan ID revisi dan memanggil kedua file SQL. Untuk pola pemanggilannya, lihat [revisi 0001](../migration/versions/0001_create_runs.py).

Perbarui model SQLAlchemy sesuai revisi, lalu jalankan migrasi dan `alembic check`. Tabel `subtasks`, `subtask_dependencies`, dan `subtask_attempts` direncanakan saat planner, scheduler, dan retry mulai memakai data itu. LangGraph akan membuat tabel checkpoint saat penyimpanan state workflow diaktifkan.
