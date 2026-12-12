# Nusa AI Organization

Nusa mengoordinasikan pekerjaan beberapa agent dan menyimpan bukti yang menghubungkan permintaan, izin, eksekusi dan hasil. **T01 menyiapkan infrastruktur.** Tombol Run di React masih memakai simulasi lokal. Belum ada eksekusi model, tool bisnis atau benchmark dari stack ini.

## Arsitektur T01

```mermaid
flowchart TD
    Browser["Browser"] --> Web["Web · React dan Nginx"]
    Browser --> API["API · Go"]
    Web -->|/api/| API
    API -->|Cek skema| DB[("PostgreSQL dan pgvector")]
    Migration["Job migrasi"] --> DB
    Worker["Worker · Python"] -->|Readiness| Broker["Broker · Go"]
    Broker --> Gateway["Subscription Gateway · Go"]
    Broker --> Runner["Sandbox Runner · Go"]
```

Lihat [referensi konfigurasi](docs/configuration.md) untuk alamat, port, jaringan, volume, secret dan health check tujuh layanan serta job migrasi. [Arsitektur target](docs/architecture.md) menjelaskan integrasi tahap berikutnya.

## Mulai dari checkout baru

Siapkan Git, Python 3.12 dan Docker Desktop dengan Linux containers atau Docker Engine dengan Compose v2. Pastikan daemon aktif dan registry image, modul Go, npm serta PyPI dapat diakses saat build. Perintah dijalankan di root checkout. Pada Windows gunakan `py -3.12` jika `python` tidak tersedia.

**Uji penerimaan dari checkout bersih.** Perintah ini tidak memerlukan file `.env`. Jalankan [uji penerimaan T01](docs/testing.md#penerimaan-t01) dan simpan hasilnya bersama SHA kandidat. Uji Docker ini masih menunggu verifikasi.

```sh
git rev-parse HEAD
python scripts/check_t01.py
```

**Menjalankan stack untuk pengembangan.** Jalankan dari root checkout. Baca [inisialisasi dan secret](docs/configuration.md#inisialisasi-dan-secret) bila pernah menjalankan versi lama.

```sh
python scripts/init_env.py
python scripts/check_t01.py --start
docker compose ps -a
docker compose logs migrate
```

Skrip memeriksa konflik port sebelum `docker compose up --build --wait`. Buka URL web yang dicetak skrip atau gunakan [alamat default](docs/configuration.md#port-dan-endpoint). Harus ada tujuh layanan sehat dan job migrasi dengan exit code 0. Untuk menghentikan stack jalankan `docker compose stop`. Jalankan kembali dengan `python scripts/check_t01.py --start`. Lihat [deployment](docs/deployment.md) untuk diagnosis dan restore.

## Pengujian dan pengembangan

```sh
python scripts/check_t01.py --static
python -B tests/baseline.py
python -B -m unittest tests.test_foundation
python scripts/verify_docs.py
```

Mode statis memerlukan Compose tanpa daemon. Untuk pengembangan lokal gunakan Go 1.26, Node 24 dan uv. Jalankan `go -C services test ./...`, `npm --prefix frontend ci`, `npm --prefix frontend test` dan `npm --prefix frontend run build`. Backend FastAPI tetap tersedia untuk kompatibilitas. Instalasi penuhnya memakai `uv sync --locked --no-dev` serta akses ke revisi Git Deep Agents yang dipatok. Job migrasi hanya memasang grup `migration`. Lihat [matriks tes](docs/testing.md).

[Codex HTTP Bridge](docs/subscription-gateway.md#codex-http-bridge) tetap terpisah dan opsional. Tes offline memakai CLI palsu. [Empat benchmark](docs/benchmark.md) mengikuti T18–T21.

## Berkontribusi

Baca [AGENTS.md](AGENTS.md) serta [roadmap](docs/roadmap.md). Gunakan satu worktree dan branch `feature/Txx-...` dari `develop` per task. Sertakan hasil tes dan rollback dalam PR ke `develop`. Rilis ke `main` memerlukan review dan persetujuan owner.

**[Indeks dokumentasi](docs/README.md)** · [Struktur folder](docs/folder-structure.md) · [Panduan pengembangan](docs/development-guide.md) · [Migrasi T00](docs/migration.md)
