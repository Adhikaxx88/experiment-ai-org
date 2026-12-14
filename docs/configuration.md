# Konfigurasi T01

[Mulai dari checkout baru](../README.md#mulai-dari-checkout-baru) · [Diagnosis dan restore](deployment.md) · [Uji penerimaan](testing.md#penerimaan-t01)

[.env.example](../.env.example) menjadi sumber nilai awal. [Compose](../compose.yaml) membentuk alamat internal dari nama service dan port container. [Validator dokumen](../scripts/verify_docs.py) membandingkan tabel di bawah dengan template. Nama service hanya berlaku di jaringan Docker terkait.

## Mode default dan development

[Compose default](../compose.yaml) menggunakan image hasil build tanpa bind mount source. [Overlay dev](../compose.dev.yaml) hanya berlaku jika dipilih bersama file default. Kedua mode menggunakan registry port, urutan startup, pemisahan jaringan dan probe kesiapan yang sama. Gunakan [perintah deployment](deployment.md#mode-development) untuk berpindah mode.

| Komponen | Default berorientasi produksi | Development |
| --- | --- | --- |
| Web | Nginx dan build statis React | Vite HMR dengan polling pada `frontend/src/` dan `frontend/index.html`. Cache Vite di tmpfs. `PORT` dan `API_ADDRESS` berasal dari Compose |
| Empat service Go | Binary statis pada image scratch | Setiap service hanya memasang `services/cmd/<nama-service>/` dan `services/internal/health/`. Toolchain lokal mengompilasi ulang tanpa mengunduh modul saat runtime. Binary dan cache di tmpfs terpisah per container |
| Worker Python | Modul dalam image | Satu file `worker/service.py`. Proses dimulai ulang setelah file berubah |
| PostgreSQL dan migrate | Project `nusa-t01` | Project `nusa-t01-dev`. Definisi volume dan job diwarisi dari file default. Masing-masing project memiliki volume terpisah |

Semua bind mount di dev bersifat read-only. [Pemantau dev](../docker/dev-watch.sh) memeriksa perubahan isi setiap detik. Jika kompilasi Go gagal, binary terakhir tetap berjalan sampai perbaikan berhasil. Perubahan dependency, Dockerfile dan konfigurasi build memerlukan build ulang. File yang disimpan dengan penggantian inode oleh editor tertentu dapat memerlukan pembuatan ulang container untuk bind satu file. Jangan menyimpan rahasia di direktori source yang dipasang.

## Port dan endpoint

| Service | Variabel port container | Port | Alamat internal | Akses host default |
| --- | --- | ---: | --- | --- |
| `web` | `NUSA_WEB_PORT` | 3179 | `http://web:3179` | [Buka web](http://127.0.0.1:3179/) |
| `api` | `NUSA_API_PORT` | 1379 | `http://api:1379` | [Cek API](http://127.0.0.1:1379/ready) |
| `worker` | `NUSA_WORKER_PORT` | 1437 | `http://127.0.0.1:1437` di dalam worker | Privat |
| `broker` | `NUSA_BROKER_PORT` | 1483 | `http://broker:1483` | Privat |
| `subscription-gateway` | `NUSA_GATEWAY_PORT` | 1589 | `http://subscription-gateway:1589` | Privat |
| `sandbox-runner` | `NUSA_RUNNER_PORT` | 1673 | `http://sandbox-runner:1673` | Privat |
| `postgres` | `NUSA_POSTGRES_PORT` | 5432 | `postgres:5432` melalui TCP | Privat |

`NUSA_WEB_HOST_PORT` dan `NUSA_API_HOST_PORT` kosong secara default sehingga port host mengikuti port container. Hanya kedua variabel ini yang perlu diubah jika port localhost terpakai. Misalnya, `NUSA_WEB_HOST_PORT=3190` mengubah URL browser tanpa mengubah koneksi internal. Binding tetap di IPv4 `127.0.0.1`. Job `migrate` tidak membuka port.

## Inisialisasi dan secret

- [Generator](../scripts/init_env.py) memvalidasi template dan membuat `.env` satu kali dengan dua nilai acak independen. Pada POSIX mode file 0600. File yang sudah ada tidak ditimpa. Jangan commit `.env`, log berisi password atau hasil lengkap `docker compose config`.
- `POSTGRES_PASSWORD` digunakan oleh Postgres dan migrasi sebagai admin. `NUSA_POSTGRES_PASSWORD` digunakan oleh migrasi dan API untuk role aplikasi. Nilai template keduanya kosong dan wajib diisi saat startup. Simpan password asli saat menggunakan ulang volume.
- Perintah `--start` dan `--preflight` pada [skrip T01](../scripts/check_t01.py) membaca pengaturan port dari shell, lalu `.env` lokal, lalu default template, dalam urutan prioritas tersebut. Bila memakai `.env` lama, pertahankan kredensial dan tambahkan hanya variabel port yang hilang sebelum memakai Compose langsung. Skrip dapat memakai default template tanpa menyunting file lama.
- Stack ini tidak membutuhkan API key provider, akun CLI, konfigurasi tracing atau token proxy. Fixture lama memasok pengaturan LiteLLM dan repo produknya sendiri. [Bridge opt-in](subscription-gateway.md#codex-http-bridge) memiliki siklus login terpisah. Nilai lama di `.env` tidak diteruskan ke worker.

## Koneksi dan health check

Compose mengisi `PORT` pada tiap service HTTP. `GET /health` memeriksa proses. `GET /ready` mengembalikan HTTP 200 dan `{"status":"ok"}` bila siap, atau 503 jika dependensi gagal. Probe Compose berjalan setiap 5 detik dengan timeout 5 detik, 12 percobaan dan masa awal 5 detik. Di dev, service Go memiliki masa awal 90 detik untuk kompilasi pertama. Kebijakan restart tujuh service adalah `unless-stopped`.

| Service | Konfigurasi dan syarat siap |
| --- | --- |
| postgres | `POSTGRES_USER` dan `POSTGRES_DB` tetap `litellm` untuk kompatibilitas cluster. `PGPORT` mengikuti registry. `pg_isready` memeriksa koneksi TCP |
| migrate | Menunggu Postgres sehat. `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD`, `NUSA_POSTGRES_PASSWORD` dan `NUSA_POSTGRES_PORT` dipakai untuk [upgrade](../migration/upgrade.py) pada host `postgres`. Job harus keluar 0 |
| api | `PGHOST=postgres`, `PGDATABASE=nusa`, `PGUSER=nusa`, `PGPORT` dan `PGPASSWORD` menghubungkan API dengan database aplikasi. [Query readiness](../backend/schema_ready.sql) memeriksa revisi 0007, extension dan objek skema |
| subscription-gateway dan sandbox-runner | Menunggu migrasi selesai. Probe hanya menguji proses, tanpa login CLI atau pembuatan workspace |
| broker | Menunggu kedua service sehat dan memeriksa `/ready` melalui `GATEWAY_URL` dan `RUNNER_URL` |
| worker | Memeriksa `BROKER_ADDRESS` lewat HTTP. Health server hanya mendengarkan loopback di dalam container |
| web | Menunggu API dan worker sehat. Server web menyajikan React di `/` dan meneruskan `/api/health` serta `/api/ready` ke `API_ADDRESS` tanpa awalan `/api`. Probe memakai `/api/ready` |

Untuk pengembangan dengan Vite, `npm --prefix frontend start` memakai port web dan menghubungi API melalui host. Hentikan web Compose terlebih dahulu bila memakai port yang sama. `NUSA_DEV_API_URL` hanya untuk override proxy Vite ke API loopback tepercaya saat pengujian. Untuk HMR dengan Docker pilih overlay dev.

## Jaringan dan volume

| Jaringan | Anggota | Batas |
| --- | --- | --- |
| `edge` | web, api | Bridge untuk kedua port loopback |
| `database` | postgres, migrate, api | Internal |
| `dispatch` | worker, broker | Internal |
| `provider` | broker, subscription-gateway | Internal |
| `sandbox` | broker, sandbox-runner | Internal |

Volume `postgres_pgvector_data` terikat pada project dan terpasang di `/var/lib/postgresql/data`. Mengganti project memilih volume lain. Hentikan stack tanpa menghapus volume untuk mempertahankan data. Web memiliki tmpfs sementara 16 MiB di `/tmp`. Service aplikasi menggunakan UID/GID 65532, filesystem read-only, seluruh capability dilepas dan `no-new-privileges`. Worker tidak mendapat mount di mode default. Kedua mode melarang socket Docker, secret host dan akses langsung ke database, gateway, runner maupun jaringan bisnis.

## Pemeriksaan sebelum startup

`python scripts/check_t01.py --preflight` memeriksa hasil render Compose, port valid dan unik, pemetaan host, URL, dependency, volume dan jaringan. Skrip mencoba bind kedua port publik dan langsung melepaskannya. Hentikan stack yang masih aktif atau pilih override host bila terpakai. Mode `--start` mengulang pemeriksaan sebelum build. Docker memeriksa binding lagi ketika membuat container. Mode `--static` memeriksa kedua konfigurasi, termasuk daftar bind mount dan target build. Tambahkan `--dev` pada startup, preflight atau uji penerimaan untuk memilih overlay.

Uji penerimaan tanpa argumen membuat `.env` sementara dari template dan menggunakan project acak. Untuk menghindari benturan tanpa mengubah registry, atur kedua override host melalui shell bila perlu. Pengujian ini tidak membaca kredensial `.env` pengembangan.

## Observability lokal T03

- Hanya API memakai volume Compose `evidence_private` pada `/evidence`. Direktori `NUSA_ARTIFACT_DIR=/evidence/data` dibuat dalam image untuk UID 65532 dengan mode 0700. API menguji tulis saat startup. Untuk tes lokal gunakan direktori sementara privat. File memakai UUID acak, mode 0600, penulisan eksklusif, fsync dan checksum SHA-256.
- `NUSA_RETENTION_DAYS` opsional di shell Compose, default lokal 30 hari, rentang 1–3650. Perubahan berlaku pada bukti baru. Pembaca menolak akses yang kedaluwarsa. Pembersihan fisik memerlukan rekonsiliasi operator sesuai kebijakan retensi. Tentukan kebijakan produksi sebelum rilis.
- [Go](../services/internal/telemetry/) dan [Python](../worker/telemetry/) meneruskan traceparent W3C versi 00. Header cacat mendapat trace baru. Log JSON ke stderr hanya berisi metadata terpilih. Periksa `docker compose logs --tail 30 worker broker subscription-gateway`. Jangan menyalin log mentah ke laporan. Tidak ada exporter atau API key LangSmith. Modul telemetry dalam image perlu rebuild setelah perubahan.
- Jangan masukkan secret dalam ID. Payload, prompt, alasan bebas, header otorisasi dan argumen tidak disalin ke audit. Label berformat tidak biasa atau mirip kredensial diganti digest. Artefak hanya menerima proyeksi hasil yang bertipe.

## Akses API T04

[Grant API lokal](api-contracts.md#akses-lokal) memakai `NUSA_API_GRANTS` khusus proses API. Compose standar tidak memasang grant. Gunakan override privat seperti [tes Docker API](../services/internal/api/docker_smoke.py) untuk memberikan digest SHA-256 dan scope, tanpa token mentah atau perubahan .env. Akses hanya melalui loopback. Gunakan satu replika. Perubahan pada services/internal/api memerlukan rebuild image termasuk di mode dev. Draf KB dan policy memakai nama berawalan draft- pada volume privat, terpisah dari file bukti UUID. Sertakan draf saat mencadangkan volume dan hapus lewat API ketika tidak diperlukan.

## Workspace T05

Buka URL web pada tabel port. Halaman utama memakai [sesi lokal T04](api-contracts.md#akses-lokal). Gunakan grant milik sendiri melalui loopback. Compose standar tidak membuat akun. Untuk percobaan terisolasi tanpa menyiapkan grant sendiri, jalankan [tes browser](testing.md#penerimaan-t05) atau [uji Docker web](manual-verification.md#t05--proxy-web).

1. Siapkan digest grant admin dan owner dengan UUID project yang sama hanya pada proses API. Pada project baru, login sebagai admin, buka Configuration dan pilih Create project. Keluar lalu login sebagai owner. Jangan mengirim grant lewat URL, menyimpan token di web storage atau memasukkan rahasia ke brief.
2. Isi New run. Gunakan ID file yang sudah dikenal sistem, dipisahkan dengan koma. Tidak ada unggahan biner. Limit bisnis memakai sen USD. Kuota adalah batas yang diminta. T05 hanya mengantrekan case. Worker produk dan penerapan kuota belum aktif. Jika respons hilang, kirim ulang form yang sama tanpa mengganti isinya atau periksa Run monitor sebelum membuat case baru.
3. Run monitor mengambil daftar terbaru atau membuka UUID. Cache hanya berlaku pada tampilan aktif. Setelah reload, login kembali untuk membuka UUID di fragment. SSE melanjutkan dari seq terakhir selama tampilan terbuka. Snapshot dan task dibaca ulang saat event masuk dan tiap delapan detik untuk perubahan tanpa event. Jika offline, periksa indikator koneksi sebelum bertindak. Cancel meminta STOPPING dan tidak mengarang status akhir.
4. Approver memakai grant terpisah. Cocokkan seluruh payload, versi dan expiry sebelum memilih Approve atau Deny. Hanya keputusan dengan binding yang sama diterima. Owner dan auditor berizin dapat membaca timeline, receipt dan hasil verifikasi. Download JSON meminta ulang artefak lewat API. Hanya ringkasan publik yang boleh muncul saat gagal.
5. Preview di `/preview` hanya memakai simulasi lokal untuk run. Navigasi KB, governance, pengaturan provider dan runner benchmark menyatakan bagian yang belum tersedia. Detail benchmark yang sudah disimpan terlihat pada run terkait.

## T06 · Subscription Gateway

Default Compose `NUSA_CODEX_ENABLED=0` tanpa token, volume auth, atau egress. Gateway melayani probe; protected route 503. Port tetap 1589 internal. Development memakai binary Go yang dapat reload, tanpa CLI live. [Image default](../docker/subscription-gateway.Dockerfile) mematok CLI 0.172.0. [Overlay opt-in](../compose.codex.yaml) hanya dipakai setelah izin penggunaan live dan egress allowlist diverifikasi.

| Variabel opt-in | Makna |
| --- | --- |
| `NUSA_CODEX_ENABLED` | 1 hanya pada overlay live atau fake acceptance terisolasi |
| `NUSA_CODEX_MODELS` | JSON object alias model ke slug yang disetujui operator; bukan bukti entitlement |
| `NUSA_GATEWAY_TOKEN_PATH` | File bearer service di luar repo; Compose memasang read-only sebagai `NUSA_GATEWAY_TOKEN_FILE` |
| `NUSA_CODEX_EGRESS_NETWORK` | Network eksternal khusus gateway, wajib punya kontrol egress independen |
| `NUSA_CODEX_HOME` | Direktori auth khusus `/gateway-private/codex-home` |
| `NUSA_GATEWAY_STATE_DIR` | Direktori journal privat `/gateway-private/jobs`, jangan dihapus untuk retry |
| `NUSA_CODEX_BINARY` | Default /usr/local/bin/codex; override fake binary hanya dari operator untuk test offline |

Volume gateway_private hanya pada gateway di overlay live, tidak dipasang worker atau Broker. Service token hanya gateway/Broker; credential ChatGPT tetap di profil privat gateway. Broker tidak mendapat jalur egress. Tidak ada API key provider. Jangan expose port gateway ke host atau worker. `GET /ready` menunjukkan mode konfigurasi, bukan login aktual. Lihat [setup T06](subscription-gateway.md#setup-live-t06-izin-terpisah) dan [manual verification](manual-verification.md).


## Konfigurasi T07

Default tetap offline. Dalam overlay Codex yang diotorisasi, Broker memakai `NUSA_QUOTA_ENABLED=1`, konfigurasi PG role aplikasi dan token service privat; gateway memakai `NUSA_QUOTA_URL` ke Broker. Gateway aktif tanpa quota endpoint gagal startup; outage ledger menolak admission. Jangan expose port internal, beri akses DB ke worker/gateway, atau commit secret. Provisioning limit run/agent hanya melalui control-plane Go ledger tepercaya. Untuk penerimaan gunakan fake CLI dan cluster sementara (lihat [tes T07](testing.md#penerimaan-t07)).
