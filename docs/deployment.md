# Deployment dan pemulihan

Slide 00, 02, 26 · [Setup dari nol](../README.md) · [Arsitektur](architecture.md)

## Startup dan diagnosis

[Setup checkout](../README.md#mulai-dari-checkout-baru) · [Konfigurasi dan urutan startup](configuration.md#koneksi-dan-health-check) · [Bukti penerimaan](testing.md#penerimaan-t01)

1. Gunakan `python scripts/check_t01.py --preflight` untuk diagnosis sebelum startup. Bila port bentrok, ikuti [pengaturan host](configuration.md#port-dan-endpoint).
2. Periksa `docker compose ps -a` dan `docker compose logs --tail 60 migrate api`. Jika migrasi gagal, periksa password awal, owner extension, revisi Alembic dan volume yang dipilih sebelum mencoba lagi. Hindari reset volume.
3. Jika worker belum siap, lihat `docker compose logs --tail 60 worker broker subscription-gateway sandbox-runner`. Cocokkan dengan [dependensi probe](configuration.md#koneksi-dan-health-check).
4. Untuk menguji pemulihan, gunakan [project uji terpisah](testing.md#penerimaan-t01). Jangan menjalankan fixture pada database pengguna.

## Backup dan restore

1. Hentikan penulisan dengan membekukan dispatch dan catat run aktif. Simpan manifest commit, versi skema, snapshot, jumlah baris per scope, referensi repo dan checksum artefak. Jangan menyalin key, sesi, role rahasia atau volume autentikasi.
2. Pada mirror tepercaya yang riwayatnya telah diperiksa, buat `git bundle create nusa.bundle --branches --tags` di lokasi privat di luar checkout. Jalankan `git bundle verify nusa.bundle`. Clone dengan `git clone --mirror nusa.bundle restore.git`, jalankan `git --git-dir=restore.git fsck --full --strict` dan bandingkan semua nama ref serta SHA dengan sumber. Lakukan juga untuk tiap repo produk.
3. Operator DB mengekspor data aplikasi, KB, ledger dan bukti dari snapshot konsisten ke penyimpanan privat terenkripsi. Gunakan proyeksi yang telah ditinjau untuk data proxy. Pisahkan secret dari arsip. Sertakan artefak privat dan volume repo produk sesuai manifest. Jangan menyalin filesystem Postgres yang sedang ditulis sebagai pengganti dump konsisten.
4. Pulihkan ke volume baru di project terisolasi tanpa akses provider. Siapkan extension dan role yang sesuai, restore DB dan repo, verifikasi FK, indeks, nomor migrasi, checksum, scope, receipt dan hasil baca ulang. Tahan dispatch untuk efek yang belum pasti. Uji aplikasi sebelum mengalihkan trafik.
5. Jika verifikasi gagal, pertahankan sumber asli, batalkan pergantian dan laporkan selisih. [Status drill](migration.md) memisahkan bukti Git dan status pemulihan data. Untuk T00 owner mengonfirmasi seluruh data dummy sehingga restore operasional N/A.

## Rilis

T01 memakai image hasil build. Bukti Docker dari checkout bersih masih diperlukan. T24 memerlukan checkout bersih, CI, integrasi, restore, UI live dan empat smoke benchmark. Reviewer memeriksa bukti kandidat, lalu Adhika menyetujui PR dari `develop` ke `main`. Jika rilis gagal, hentikan dispatch, kembalikan versi aplikasi yang kompatibel, lakukan revert lewat PR dan gunakan snapshot tervalidasi bila perlu.
