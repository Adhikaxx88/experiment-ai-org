# Panduan development lokal

Jalankan perintah dari checkout kerja milik subagent. Bukti fixture mengacu pada revisi yang diuji. [Legenda status](README.md#legenda-status)

## Persiapan

1. **implemented.** Periksa revisi dan perubahan lokal dengan `git rev-parse HEAD` dan `git status --short --branch`. Bandingkan klaim baseline dengan `git show HEAD:<path>`.
2. **implemented.** Agent memakai Python 3.12 dan `uv sync --locked` di image. Frontend memakai lockfile npm. Pakai dependency dari image/proyek yang sudah ada. Host Python yang tidak memuat Deep Agents bukan environment yang dipakai untuk menerima hasil Orchestrator. [Dockerfile](../Dockerfile) · [Verifikasi Orchestrator](../AGENTS.md#orchestrator-verification)
3. **fixture.** Gunakan proyek Compose disposable, env lokal placeholder, cached images dan provider fake. Pertahankan jaringan internal; jika browser diperlukan, publikasi frontend cukup ke loopback. Audit menjalankan pemeriksaan tersebut pada snapshot pin yang dibaca saja. [Anggaran dan kontrol](budget-and-control.md)

## Healthcheck stack root

| Service | Port host dan tanda siap |
| --- | --- |
| `postgres` | `127.0.0.1:1029`. Image `pgvector/pgvector:pg16`. `pg_isready` mengecek database awal LiteLLM. |
| `litellm` | `127.0.0.1:1234`. Image v1.110.2 menunggu Postgres sehat. `GET /health/readiness` harus melaporkan `db=connected`. |
| `migrate` | Job satu kali setelah Postgres sehat. Siapkan role dan database aplikasi, verifikasi extension sebelum DDL, lalu upgrade ke head tunggal `0005`. Agent menunggu exit 0. Langkah Compose memeriksa kembali extension vector sesudah upgrade. |
| `project-repos-init` | Job satu kali tanpa jaringan. Atur ownership mount `product_repos` agar agent dapat menulis. Agent menunggu exit 0. |
| `agent` | `127.0.0.1:4675`. Tunggu LiteLLM sehat dan kedua job selesai sukses. `GET /health` mengecek proses. `GET /ready` mengecek head `0005`, tabel wajib, extension `vector` dan `btree_gist` di `public`, `vector(3)`, serta empat trigger linkage reservation yang aktif dan deferred. Database atau schema yang belum siap memberi 503. |
| `frontend` | `127.0.0.1:1729`. Tunggu agent sehat. Probe `GET /api/health` diteruskan tanpa prefix `/api` lewat Vite. |

Stack root menyediakan health dan readiness. Workspace default tetap Preview, sedangkan route T18 dan T19 dijalankan oleh fixture. Readiness T26-a memeriksa schema yang telah dipasang. Admission Gateway dan recovery durable tetap pekerjaan consumer. [Compose](../compose.yaml) / [Agent](../backend/agent.py) / [Pemeriksaan schema](../backend/schema_readiness.py) / [T26-a](../migration/T26-a.md)

## Jalur yang tersedia

Jalankan fixture dari root checkout dengan provider fake lokal, konfigurasi placeholder, dan image cache yang disebut oleh source. Sediakan objek Git untuk pin launcher. Gunakan nama proyek disposable dan jaringan internal. Hanya frontend browser yang boleh diterbitkan ke loopback. Set `COMPOSE_DISABLE_ENV_FILE=1` sebelum perintah Compose fixture. Gunakan hanya konfigurasi placeholder. Perintah di bawah diverifikasi dari source dan tidak dijalankan untuk revisi panduan ini. Startup stack root memerlukan izin operasional tersendiri. Tabel healthcheck tadi menjelaskan stack root. Perintah fixture di bawah memakai cakupan terisolasi.

| Status | Tujuan | Cara menjalankan pada checkout berkode lengkap |
| --- | --- | --- |
| fixture | T17-a | `python -B kb/check_fixture.py` menguji embedding, scope proyek dan artifact kalkulator dengan snapshot fixture. |
| fixture | T18 web | `python -B kb/check_web_fixture.py up`, buka `http://127.0.0.1:24188/?fixture=t18`, lalu `python -B kb/check_web_fixture.py down`. |
| fixture | T19 web | `python -B kb/check_web_fixture.py up t19`, buka `http://127.0.0.1:24189/?fixture=t19`, lalu `python -B kb/check_web_fixture.py down t19`. Mode ini menghubungkan runtime fixture, DB, LiteLLM, dan trace receiver lokal. |
| fixture | T25-a | `python -B docker/fixtures/check_t25_a.py` memakai overlay `docker/fixtures/t25-a.compose.yaml`. Agent fixture memakai probe izin mount dengan jaringan dimatikan. Tes mencakup registry, persistensi checkout setelah stop/start dan recreate, ekspor bundle offline, serta root alternatif. Launcher menghapus named volume proyek fixture miliknya di akhir. [Launcher](../docker/fixtures/check_t25_a.py) |
| fixture | T26-a | `python -B migration/check_t26_a.py` menjalankan Postgres dan agent lokal tanpa LiteLLM. Cakup upgrade kosong, adopsi dari 0004, penolakan schema tidak cocok, serta dua restart. Launcher melaporkan volume fixture yang dipertahankan. [Prosedur](../migration/T26-a.md) |
| fixture | Orchestrator | `python -B -m orchestrator.check_runtime` menjalankan fixture T19 yang terhubung. Tambahkan `--case watchdog` untuk kasus itu saja. `--unit-only` menjalankan test runtime dan dispatch di container cache tanpa jaringan atau layanan Compose. `python -B orchestrator/check_coordinator.py` menjalankan probe dan test T14. `--unit-only` pada launcher coordinator juga tanpa layanan Compose. Mode terhubung kedua launcher menghapus volume proyek fixture milik masing-masing. [Runtime](../orchestrator/check_runtime.py) / [Coordinator](../orchestrator/check_coordinator.py) |
| implemented | Test dan build UI | Dari `frontend/` dengan dependency terpasang, `npm test` dan `npm run build` menjalankan tests, TypeScript dan Vite. Untuk offline, pakai image cache sesuai checkpoint. |

**fixture.** Launcher web mengarsipkan dependensi yang dipin. Jalankan dari checkout Git yang dapat membaca object untuk pin. Buat ulang proyek fixture yang bersih untuk rerun. Audit T19 menemukan `DuplicateTable` saat restart pada database overlay fixture lama. Temuan itu berlaku untuk initializer fixture. Readiness stack root T26-a memakai schema Alembic. Untuk mengakhiri proyek disposable milik launcher, gunakan `python -B kb/check_web_fixture.py down` atau `down t19` sesuai mode. Launcher menghapus volume proyek fixture itu. Untuk menghentikan stack yang datanya harus dipertahankan, gunakan `docker compose stop` pada proyek yang tepat. [Launcher](../kb/check_web_fixture.py) · [Dampak stop dan reset](database.md#uji-restore-pgvector)

## Probe Gateway, Executor, dan Foundation

| Jalur | Perintah dan cakupan |
| --- | --- |
| Gateway budget | PowerShell: `./gateway/check-budget.ps1` mengecek refusal dan stop. `-EarlySlice` menambah jalur strict dan probe budget. Pilih `-ExpandedScenario roles` atau `-ExpandedScenario window` untuk cakupan tambahan. `-NearBoundary` hanya dapat dipakai bersama `-ExpandedScenario window`. [Launcher](../gateway/check-budget.ps1) |
| Gateway cost dan trace | PowerShell: `./gateway/check-cost-trace.ps1` untuk cost dan trace lokal, atau tambah `-Transport` untuk probe transport dan receipt. [Launcher](../gateway/check-cost-trace.ps1) |
| Executor | Gunakan urutan di bawah. File dasar menjalankan `executor.fixture_probe`. Tambah overlay quality untuk `executor.quality_probe` dan Postgres. Tambah overlay integration setelah quality untuk `executor.integration_probe`. [Dasar](../executor/fixture.compose.yaml) / [Quality](../executor/quality.compose.yaml) / [Integration](../executor/integration.compose.yaml) |
| Foundation T01 dan T02 | Ikuti urutan fake di [SPIKES.md](archive/SPIKES.md). T01 memakai harness Deep Agents lokal. T02 memakai Compose budget dan membedakan konfigurasi native default dari strict. |
| Foundation T05-a dan T06-a | Ikuti [fixture alias](../docker/fixtures/T05.md#fixture-run) atau [fixture kalkulator](../docker/fixtures/T06.md). Jalankan tier probe atau calculator probe dari dalam container proxy seperti didokumentasikan, sesudah dependensi fixture siap. |

Untuk Executor, periksa checkout dependensi yang ditunjuk mount relatif sebelum mulai. Dari direktori Compose Executor, path mount menunjuk checkout sibling untuk `foundation/contracts`, `gateway/gateway`, dan `orchestrator/orchestrator` sesuai overlay. Gunakan checkout disposable karena mount Executor di container probe dapat ditulis. Jika layout atau image cache tidak cocok, jangan jalankan snippet ini.

```powershell
$env:COMPOSE_DISABLE_ENV_FILE = '1'
$project = 'nusa-executor-' + [guid]::NewGuid().ToString('N')
$opts = @('-p', $project, '-f', 'executor/fixture.compose.yaml')
# Quality: tambahkan '-f', 'executor/quality.compose.yaml' ke $opts.
# Integration: setelah quality, tambahkan '-f', 'executor/integration.compose.yaml'.
docker compose @opts up -d --no-build --pull never --wait fake proxy
docker compose @opts run --rm --no-deps --pull never probe
docker compose @opts down
```

Periksa exit code setiap tahap dan hentikan probe bila startup gagal. Pakai opsi proyek dan overlay yang sama saat teardown.

## Volume dan job startup

Compose mendefinisikan `postgres_pgvector_data` untuk Postgres dan `product_repos` untuk checkout Git. Job `project-repos-init` menyiapkan izin tulis pada root repo sebelum agent mulai. Job `migrate` memegang lock startup melalui pemeriksaan extension, upgrade, dan verifikasi head/schema. Database aplikasi dan database native LiteLLM terpisah. Gunakan `docker compose stop` bila perlu menjeda stack berdata dan jangan gunakan opsi penghapusan volume. Jalankan launcher yang menghapus volume hanya pada proyek disposable yang memang boleh dibuang. Launcher T26-a mempertahankan volume fixture. Stack dengan data yang harus disimpan memakai `docker compose stop`. [Compose](../compose.yaml) dan [arsitektur](arsitektur.md#service-yang-berjalan).

## Bukti yang dicatat

- **fixture.** Catat command, exit code, SHA, image/versi, case yang diuji, cleanup dan spend aktual. Untuk hasil run, sertakan branch/SHA, source payload yang aman, ledger serta status akhir bila relevan.
- **planned.** T40-a memakai audit yang dikomit pada `861167f` sebagai baseline dan menguji integrated pin setelah dependensinya diterima.
- **live-only.** Provider dan LangSmith cloud menunggu izin #44. Jangan memasukkan key, `.env` nyata, dump atau secret ke Git. [Roadmap dan keputusan](archive/roadmap-14-step.md#perlu-keputusan)
