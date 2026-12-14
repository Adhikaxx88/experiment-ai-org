# Nusa AI Organization

Nusa mengoordinasikan pekerjaan beberapa agent dan menyimpan bukti yang menghubungkan permintaan, izin, eksekusi dan hasil. **T04 menyediakan [API Go lokal](docs/api-contracts.md) untuk Case, Run, approval dan SSE dengan [audit persisten](docs/database.md#audit-t03).** Akses memerlukan grant lokal. Lihat [OpenAPI](contracts/openapi.yaml) dan [uji penerimaan](docs/testing.md#penerimaan-t04). Buka [workspace T05](docs/configuration.md#workspace-t05) di halaman utama untuk mengirim case, mengikuti task dan meninjau approval. Demo lokal terpisah di `/preview`. Belum ada eksekusi model, tool bisnis atau benchmark dari stack ini.

## Arsitektur T01

```mermaid
flowchart TD
    Browser["Browser"] --> Web["Web · React dan Nginx"]
    Browser --> API["API · Go"]
    Web -->|/api/| API
    API -->|State dan audit| DB[("PostgreSQL dan pgvector")]
    API -->|Bukti privat| Storage[("Volume evidence_private")]
    Migration["Job migrasi"] --> DB
    Worker["Worker · Python"] -->|Readiness| Broker["Broker · Go"]
    Broker --> Gateway["Subscription Gateway · Go"]
    Broker --> Runner["Sandbox Runner · Go"]
```

Lihat [referensi konfigurasi](docs/configuration.md) untuk alamat, port, jaringan, volume, secret dan health check tujuh layanan serta job migrasi. [Arsitektur target](docs/architecture.md) menjelaskan integrasi tahap berikutnya.

## Mulai dari checkout baru

Siapkan Git, Python 3.10+ untuk skrip setup dan Docker Desktop dengan Linux containers atau Docker Engine dengan Compose v2. Pastikan daemon aktif dan registry image, modul Go, npm serta PyPI dapat diakses saat build. Perintah dijalankan di root checkout. Pada Windows dengan Python 3.13, ganti `python` dengan `py -3.13`. Runtime worker dalam image tetap Python 3.12.

**Uji penerimaan dari checkout bersih.** Perintah ini tidak memerlukan file `.env`. Jalankan [uji penerimaan T01](docs/testing.md#penerimaan-t01) dan simpan hasilnya bersama SHA kandidat. Lihat [hasil dan tes manual yang tersisa](docs/manual-verification.md).

```sh
git rev-parse HEAD
python scripts/check_t01.py
```

## Menjalankan stack

Jalankan `python scripts/init_env.py` satu kali. Baca [inisialisasi dan secret](docs/configuration.md#inisialisasi-dan-secret) untuk volume lama. Pilih satu mode dari root repo.

| Mode | Command | Kegunaan |
| --- | --- | --- |
| Default berorientasi produksi | `python scripts/check_t01.py --start` | Menjalankan image hasil build |
| Development | `python scripts/check_t01.py --dev --start` | Mengembangkan React, Go dan Python dengan reload otomatis |

Buka URL yang dicetak skrip. Lihat [perbedaan konfigurasi](docs/configuration.md#mode-default-dan-development) dan [cara melihat log, menghentikan atau mengganti mode](docs/deployment.md#startup-dan-diagnosis). Mode default masih memerlukan verifikasi rilis sebelum digunakan untuk produksi.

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

### T06 — kandidat integrasi

Follow-up T06 memasang satu HTTP gateway Go privat port 1589 dengan CLI Codex resmi terpin, auth service, journal replay, structured output dan client internal. Default tanpa credential dan tanpa provider access. [Setup opt-in dan batas](docs/subscription-gateway.md), [kontrak](docs/api-contracts.md#draft-kontrak-internal-t06) dan [checklist](docs/manual-verification.md). Jalankan `python scripts/check_t06.py` dengan Docker lokal untuk fake CLI acceptance tanpa network; full regression dan live smoke belum dibuktikan pada kandidat follow-up. Tidak ada live call atau perubahan release.
