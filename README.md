# Nusa AI Organization

Nusa mengoordinasikan pekerjaan beberapa agent dan menyimpan bukti yang menghubungkan permintaan, izin, eksekusi dan hasil. **Checkout T00** menyediakan UI Preview, pemeriksaan status FastAPI dan fixture terpisah. Tombol Run di Preview menghasilkan simulasi lokal. Belum ada run produksi dari browser ke worker.

## Arsitektur tujuan

```mermaid
flowchart TD
    Web["Web · React"] --> API["API · Go"]
    API --> DB[("PostgreSQL + pgvector")]
    DB -->|Lease| Worker["Worker · Python"]
    Worker --> Broker["Runtime Broker · Go"]
    Broker --> Gateway["Subscription Gateway · Go"]
    Broker --> Runner["Sandbox Runner · Go"]
    Broker --> DB
    Gateway --> CLI["CLI resmi"]
    Bench["Benchmark job"] --> API
```

| Bagian | Tersedia pada checkout | Target PDF |
| --- | --- | --- |
| UI dan API | React, TypeScript, Tailwind, Vite dan FastAPI | UI live dan Go REST + SSE |
| Eksekusi | Python 3.12, fixture LangGraph dan Deep Agents | Worker Python, Broker dan Sandbox Runner Go |
| Model | LiteLLM lokal untuk stack lama dan pilot Codex opsional terpisah | Gateway Go dengan CLI resmi yang diizinkan |
| Data dan deployment | PostgreSQL 16, pgvector dan Docker Compose | Tujuh layanan persisten, job migrasi dan benchmark serta sandbox sesuai kebutuhan |

Di root, `frontend/` dan `backend/` menjalankan stack lokal. `worker/` memuat logika Python yang dipindahkan. `contracts/` dan `migration/` menyimpan tipe dan riwayat database. `tests/`, `benchmarks/`, `scripts/` dan `docker/` memisahkan verifikasi dari runtime. Lihat [peta lengkap](docs/folder-structure.md).

## Mulai dari checkout baru

Gunakan Git dengan riwayat lengkap, Python 3.12, Docker Engine atau Desktop dengan Compose v2, akses registry dan akses dependency Git Deep Agents yang dipatok. Untuk pengembangan tanpa container, siapkan uv, Node 24 dan npm. Contoh memakai shell POSIX atau WSL dari root. Pada Windows perintah Python dapat memakai `py -3.12`.

1. **Pilih branch.** Dari clone lengkap jalankan `git fetch origin` dan `git switch develop` sesudah PR T00 diintegrasikan. Untuk memeriksa PR sebelum merge, gunakan `git switch feature/T00-consolidation`.
2. **Buat konfigurasi.** Jalankan `python scripts/init_env.py`. File `.env` yang sudah ada tidak ditimpa. Bandingkan dengan [contoh](.env.example). Untuk volume baru, dua password DB harus berbeda dan dua key internal LiteLLM memakai awalan `sk-`. Pertahankan nilai lama untuk volume lama. Jangan isi API key provider.
3. **Uji offline.** Jalankan `python -B tests/baseline.py` dan `python scripts/verify_docs.py`. Keduanya bisa dijalankan tanpa Docker. [Bukti dan batas tes](docs/testing.md) membedakan hasil lokal dan pemeriksaan yang masih menunggu.
4. **Validasi dan mulai stack.** Gunakan project baru agar volume lama tetap terpisah. Pastikan port tersedia. Konfigurasi sudah divalidasi. Build image dan startup masih menunggu host Docker.

```sh
docker compose -p nusa-t00 config --quiet
docker compose -p nusa-t00 up --build --wait
docker compose -p nusa-t00 ps -a
docker compose -p nusa-t00 logs migrate project-repos-init
```

Job `migrate` membuat role dan DB Nusa jika diperlukan, memasang ekstensi dan menjalankan Alembic sampai 0005. `project-repos-init` menyiapkan volume repo. Keduanya harus keluar dengan kode 0. Jangan menjalankan DDL fixture pada DB aplikasi.

5. **Cek akses.** Buka [frontend](http://127.0.0.1:1729/). Jalankan pemeriksaan berikut. Dua URL pertama seharusnya menghasilkan `{"status":"ok"}`. Proxy internal harus melaporkan koneksi database.

```sh
curl -fsS http://127.0.0.1:4675/health
curl -fsS http://127.0.0.1:4675/ready
curl -fsS http://127.0.0.1:1234/health/readiness
curl -fsS http://127.0.0.1:1729/api/health
docker compose -p nusa-t00 stop
```

Untuk mulai lagi gunakan `docker compose -p nusa-t00 up --wait`. Lihat [deployment](docs/deployment.md) untuk koneksi DB, diagnosis dan restore.

## Build pengembangan

Dari root jalankan `uv sync --locked --no-dev` dan `uv build --wheel` untuk paket backend. Job migrasi memakai source terpisah. Jalankan `npm --prefix frontend ci`, `npm --prefix frontend test` dan `npm --prefix frontend run build` untuk web.

## CLI dan benchmark

Uji adapter lokal tanpa akun dengan `python -B -m unittest discover -s tests/pilot`. [Panduan pilot](docs/subscription-gateway.md#pilot-codex) menjelaskan pembuatan token service, login interaktif pemilik dan pemeriksaan health. Setelah persetujuan penggunaan model dan konfigurasi pilot, perintah berikut menghasilkan satu prediksi SWE-bench terisolasi.

```sh
docker compose -f docker/codex-pilot/compose.yaml --profile bench run --build --rm swe-runner
```

Prediksi perlu dinilai terpisah. Empat runner utama T18–T21 belum tersedia. Jangan memakai output pilot sebagai skor Nusa. [Benchmark dan bukti](docs/benchmark.md) menjelaskan batas evaluasi.

## Berkontribusi

Baca [AGENTS.md](AGENTS.md), pilih task yang prasyaratnya terpenuhi di [roadmap](docs/roadmap.md), lalu buat worktree `feature/Txx-...` dari `develop`. Sertakan hasil tes dan rollback dalam PR ke `develop`. Rilis ke `main` memerlukan review dan persetujuan owner.

**[Indeks 16 dokumen](docs/README.md)** · [Arsitektur](docs/architecture.md) · [Setup pengembangan](docs/development-guide.md) · [Laporan T00](docs/migration.md)
