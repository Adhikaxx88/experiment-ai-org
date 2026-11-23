# Menjalankan Nusa secara lokal

1. Jalankan Docker Desktop. Dari folder ini, buat `.env` dengan menyalin `.env.example` jika `.env` belum tersedia.
2. Isi `POSTGRES_PASSWORD`, `NUSA_POSTGRES_PASSWORD`, `LITELLM_MASTER_KEY`, dan `LITELLM_SALT_KEY` dengan nilai acak yang berbeda. Gunakan karakter heksadesimal untuk password. Awali kedua key LiteLLM dengan `sk-`. Simpan nilai yang sama saat menjalankan ulang stack dengan volume yang sama.
3. Jalankan perintah berikut dari folder ini.

   ```powershell
   docker compose up --build --wait
   docker compose ps
   ```

4. Buka [readiness LiteLLM](http://127.0.0.1:1234/health/readiness) dan [readiness agent](http://127.0.0.1:4675/ready). LiteLLM melaporkan koneksi Postgres. Agent mengembalikan `{"status":"ok"}` setelah bisa membaca tabel `runs`. [UI LiteLLM](http://127.0.0.1:1234/ui) memakai username `admin` dan `LITELLM_MASTER_KEY` dari `.env` sebagai password.

Dari komputer lokal, hubungkan klien Postgres ke `127.0.0.1:1029`. Untuk data Nusa, pakai database dan user `nusa` dengan `NUSA_POSTGRES_PASSWORD`. Untuk data gateway, pakai database dan user `litellm` dengan `POSTGRES_PASSWORD`.

Jalankan `docker compose down` untuk menghentikan stack. Data Postgres tetap tersimpan di volume `nusa_postgres_data`.

Setup model memerlukan kredensial provider. Step 2 mendaftarkan alias `small`, `medium`, dan `large` di LiteLLM. Isi `LANGSMITH_API_KEY` saat siap mengaktifkan tracing di Step 3.

## Edit source lewat bind mount

Buka [Nusa](http://127.0.0.1:1729/). Vite memuat ulang perubahan di `frontend/src/` dan `frontend/index.html`. Uvicorn memuat ulang perubahan Python di `backend/`.

Di mode **Preview**, pilih **Run task** untuk mencoba progres dan hasil sampel. Browser menyimpan riwayat lokal. Eksekusi agent menunggu API run.

Jalankan `docker compose up --wait` untuk menyalakan kembali stack. Tambahkan `--build` setelah dependency, konfigurasi Vite, atau Dockerfile berubah.

## Dokumentasi proyek

- [Konsep](docs/konsep.md) menjelaskan tujuan proyek dan peran agent.
- [Roadmap](docs/roadmap.md) mencatat 14 step, subtask, kriteria selesai, dan gap berdasarkan *Multi Agent Implementation (1).pdf*.
- [Arsitektur](docs/arsitektur.md) menjelaskan service, port, dan letak source.
- [Flow](docs/flow.md) menjelaskan alur request saat ini dan rancangan eksekusi task agent.
- [Database dan migrasi](docs/database.md) menjelaskan tabel aplikasi, kebutuhan schema untuk KB, dan cara menjalankan Alembic.
