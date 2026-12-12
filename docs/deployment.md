# Deployment dan pemulihan

Slide 00, 02, 26 · [Setup dari nol](../README.md) · [Tujuh layanan target](architecture.md)

## Stack Compose yang tersedia

| Service | Dependency dan readiness | Persistensi atau akses |
| --- | --- | --- |
| postgres | pgvector/pgvector:pg16 dan pg_isready | Loopback 1029, volume postgres_pgvector_data |
| litellm | Postgres sehat, health/readiness melaporkan db connected | Loopback 1234, database litellm |
| migrate | Postgres sehat. Jalankan [upgrade](../migration/upgrade.py) sekali dan keluar 0 | Database nusa dan extension vector serta btree_gist |
| project-repos-init | Job tanpa jaringan, siapkan owner UID/GID 65532 | Volume product_repos |
| agent | LiteLLM sehat dan kedua job sukses. GET /ready memeriksa schema | Loopback 4675 dan mount repo |
| frontend | Agent sehat, proxy Vite dapat membaca /api/health | Loopback 1729 |

Gunakan [template](../.env.example). `POSTGRES_PASSWORD` untuk admin litellm dan `NUSA_POSTGRES_PASSWORD` untuk role nusa. Dua key LiteLLM melindungi proxy lokal. `NUSA_PROJECT_REPO_ROOT` harus berupa path absolut di container yang sesuai mount. Tracing dimatikan. Jangan menyimpan secret asli dalam repo atau menyalin konfigurasi ke trace. Jangan mengarahkan checkout uji ke volume produksi.

## Validasi dan diagnosis

Dari project uji, gunakan `docker compose -p nusa-t00 config --quiet` sebelum build. Jika startup gagal, periksa `docker compose -p nusa-t00 ps -a` dan log service yang gagal. Jangan mereset volume untuk mengatasi password salah. Cocokkan kredensial awal, revisi Alembic dan extension. Uji restart dengan `stop` lalu `up --wait` dan cek ulang data serta health. Hindari penghapusan volume.

## Backup dan restore

1. Hentikan penulisan dengan membekukan dispatch dan catat run aktif. Simpan manifest commit, versi skema, snapshot, jumlah baris per scope, referensi repo dan checksum artefak. Jangan menyalin key, sesi, role rahasia atau volume autentikasi.
2. Pada mirror tepercaya yang riwayatnya telah diperiksa, buat `git bundle create nusa.bundle --branches --tags` di lokasi privat di luar checkout. Jalankan `git bundle verify nusa.bundle`. Clone dengan `git clone --mirror nusa.bundle restore.git`, jalankan `git --git-dir=restore.git fsck --full --strict` dan bandingkan semua nama ref serta SHA dengan sumber. Lakukan juga untuk tiap repo produk.
3. Operator DB mengekspor data aplikasi, KB, ledger dan bukti dari snapshot konsisten ke penyimpanan privat terenkripsi. Gunakan proyeksi yang telah ditinjau untuk data proxy. Pisahkan secret dari arsip. Sertakan artefak privat dan volume repo produk sesuai manifest. Jangan menyalin filesystem Postgres yang sedang ditulis sebagai pengganti dump konsisten.
4. Pulihkan ke volume baru di project terisolasi tanpa akses provider. Siapkan extension dan role yang sesuai, restore DB dan repo, verifikasi FK, indeks, nomor migrasi, checksum, scope, receipt dan hasil baca ulang. Tahan dispatch untuk efek yang belum pasti. Uji aplikasi sebelum mengalihkan trafik.
5. Jika verifikasi gagal, pertahankan sumber asli, batalkan pergantian dan laporkan selisih. [Status drill](migration.md) memisahkan bukti Git dan status pemulihan data. Untuk T00 owner mengonfirmasi seluruh data dummy sehingga restore operasional N/A.

## Rilis

Compose lokal memakai reload dan bind mount untuk development. Deployment tujuh service belum tersedia. T24 memerlukan checkout bersih, CI, integrasi, restore, UI live dan empat smoke benchmark. Reviewer memeriksa bukti kandidat, lalu Adhika menyetujui PR dari `develop` ke `main`. Jika rilis gagal, hentikan dispatch, kembalikan versi aplikasi yang kompatibel, lakukan revert lewat PR dan gunakan snapshot tervalidasi bila perlu.
