# Panduan development lokal

Jalankan perintah dari checkout kerja milik subagent. Bukti fixture mengacu pada revisi yang diuji. [Legenda status](README.md#legenda-status)

## Persiapan

1. **implemented.** Periksa revisi dan perubahan lokal dengan `git rev-parse HEAD` dan `git status --short --branch`. Bandingkan klaim baseline dengan `git show HEAD:<path>`.
2. **implemented.** Agent memakai Python 3.12 dan `uv sync --locked` di image. Frontend memakai lockfile npm. Pakai dependency dari image/proyek yang sudah ada. Host Python yang tidak memuat Deep Agents bukan environment yang dipakai untuk menerima hasil Orchestrator. [Dockerfile](../Dockerfile) · [Verifikasi Orchestrator](../AGENTS.md#orchestrator-verification)
3. **fixture.** Gunakan proyek Compose disposable, env lokal placeholder, cached images dan provider fake. Pertahankan jaringan internal; jika browser diperlukan, publikasi frontend cukup ke loopback. Audit menjalankan pemeriksaan tersebut pada snapshot pin yang dibaca saja. [Anggaran dan kontrol](budget-and-control.md)

## Jalur yang tersedia

| Status | Tujuan | Cara menjalankan pada checkout berkode lengkap |
| --- | --- | --- |
| implemented / stubbed | Stack root dan Preview | Untuk stack lokal yang diizinkan, `docker compose up --wait` setelah image dan konfigurasi siap. Periksa `docker compose ps` dan buka frontend pada port 1729 dari Compose root. Workspace default tetap Preview. |
| fixture | T17-a | `python -B kb/check_fixture.py` menguji embedding, scope proyek dan artifact kalkulator dengan snapshot fixture. |
| fixture | T18 web | `python -B kb/check_web_fixture.py up`, buka frontend loopback port 24188 dengan `?fixture=t18`. |
| fixture | T19 web | `python -B kb/check_web_fixture.py up t19`, buka frontend loopback port 24189 dengan `?fixture=t19`. |
| fixture | T25-a | `python -B docker/fixtures/check_t25_a.py` memakai overlay `docker/fixtures/t25-a.compose.yaml`. Tes mencakup registry, persistensi checkout setelah stop/start dan recreate, ekspor bundle offline, serta root alternatif. [Launcher](../docker/fixtures/check_t25_a.py) |
| fixture | Orchestrator | `python -B -m orchestrator.check_runtime --unit-only` memakai image agent cache. `python -B orchestrator/check_coordinator.py` menjalankan probe T14 yang terhubung dan test coordinator. |
| implemented | Test dan build UI | Dari `frontend/` dengan dependency terpasang, `npm test` dan `npm run build` menjalankan tests, TypeScript dan Vite. Untuk offline, pakai image cache sesuai checkpoint. |

**fixture.** Launcher web mengarsipkan dependensi yang dipin. Jalankan dari checkout Git yang dapat membaca object untuk pin. Buat ulang proyek fixture yang bersih untuk rerun. Audit T19 menemukan restart agent pada database fixture lama gagal dengan `DuplicateTable`. Untuk mengakhiri proyek disposable milik launcher, gunakan `python -B kb/check_web_fixture.py down` atau `down t19` sesuai mode. Launcher menghapus volume proyek fixture itu. Untuk menghentikan stack yang datanya harus dipertahankan, gunakan `docker compose stop` pada proyek yang tepat. [Launcher](../kb/check_web_fixture.py) · [Dampak stop dan reset](database.md#uji-restore-pgvector)

## Volume dan job startup

Compose mendefinisikan `postgres_pgvector_data` untuk Postgres dan `product_repos` untuk checkout Git. Job `project-repos-init` menyiapkan izin tulis pada root repo sebelum agent mulai. [Compose](../compose.yaml) dan [arsitektur](arsitektur.md#service-yang-berjalan).

## Bukti yang dicatat

- **fixture.** Catat command, exit code, SHA, image/versi, case yang diuji, cleanup dan spend aktual. Untuk hasil run, sertakan branch/SHA, source payload yang aman, ledger serta status akhir bila relevan.
- **planned.** T40-a memakai audit yang dikomit pada `861167f` sebagai baseline dan menguji integrated pin setelah dependensinya diterima.
- **live-only.** Provider dan LangSmith cloud menunggu izin #44. Jangan memasukkan key, `.env` nyata, dump atau secret ke Git. [Roadmap dan keputusan](roadmap.md#perlu-keputusan)
