# Menjalankan Step 1 secara lokal

1. Jalankan Docker Desktop. Dari folder ini, buat `.env` dengan menyalin `.env.example` jika `.env` belum tersedia.
2. Isi `POSTGRES_PASSWORD`, `LITELLM_MASTER_KEY`, dan `LITELLM_SALT_KEY` dengan nilai acak yang berbeda. Gunakan karakter heksadesimal supaya password Postgres bisa dipakai dalam URL. Awali kedua key LiteLLM dengan `sk-`. Simpan nilai yang sama saat menjalankan ulang stack dengan volume yang sama.
3. Jalankan perintah berikut dari folder ini.

   ```powershell
   docker compose up --build --wait
   docker compose ps
   ```

4. Buka [readiness LiteLLM](http://127.0.0.1:1234/health/readiness) dan [health agent](http://127.0.0.1:4675/health). LiteLLM melaporkan koneksi Postgres dan agent mengembalikan `{"status":"ok"}`. [UI LiteLLM](http://127.0.0.1:1234/ui) memakai username `admin` dan `LITELLM_MASTER_KEY` dari `.env` sebagai password.

Dari komputer lokal, hubungkan klien Postgres ke `127.0.0.1:1029` dengan database dan user `litellm`. Ambil password dari `POSTGRES_PASSWORD` di `.env`.

Jalankan `docker compose down` untuk menghentikan stack. Data Postgres tetap tersimpan di volume `nusa_postgres_data`.

API key provider dan alias `small`, `medium`, dan `large` masuk saat Step 2. Isi `LANGSMITH_API_KEY` saat siap mengaktifkan tracing di Step 3.
