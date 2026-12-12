# Verifikasi manual Nusa

Gunakan satu baris per skenario. Mulai dari task paling awal yang masih menunggu. Catat hasil pada revisi yang benar-benar diuji. Jika satu perintah memeriksa beberapa skenario, jalankan sekali dan gunakan output yang sama untuk menilai setiap baris.

## T01 · Docker lokal

Gunakan checkout bersih kandidat T01, Python 3.12 dan Docker Desktop dengan Linux containers atau Docker Engine dengan Compose v2. Jalankan dari root repo. Pastikan port web dan API tersedia sesuai [konfigurasi](configuration.md#pemeriksaan-sebelum-startup). Skrip membuat project dan volume uji terpisah dengan data sintetis. Tidak perlu mengubah `.env` lokal.

Di Windows PowerShell, jalankan blok berikut sekali. Di Linux gunakan `python3.12` sebagai pengganti `py -3.12` dan `echo $?` untuk melihat exit code.

```powershell
git rev-parse HEAD
docker version
docker compose version
py -3.12 scripts/check_t01.py
$LASTEXITCODE
```

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status |
| --- | --- | --- | --- | --- | --- | --- |
| T01 | T01-M01 | Startup, migrasi dan readiness | Jalankan blok di atas. Periksa build, job migrasi dan pemeriksaan HTTP pertama. | Migrasi keluar dengan kode 0. Tujuh layanan sehat. UI, health dan readiness API langsung maupun via Nginx merespons 200. | | PENDING MANUAL VERIFICATION |
| T01 | T01-M02 | Isolasi worker | Cari pesan `PASS seven healthy services, migration, loopback UI/API, worker isolation` pada output yang sama. | Worker non-root menjangkau Broker. Akses langsung ke lima layanan lain lewat DNS dan IP ditolak. Tidak ada secret atau socket Docker pada worker. | | PENDING MANUAL VERIFICATION |
| T01 | T01-M03 | Persistensi PostgreSQL | Periksa kedua pesan `PASS persistence` sesudah siklus stop/up dan down/up. | Baris sintetis tetap sama dan pemeriksaan kesehatan serta isolasi tetap lulus pada kedua siklus. | | PENDING MANUAL VERIFICATION |
| T01 | T01-M04 | Pembersihan project uji | Periksa nama `Temporary Compose project`, pesan terakhir dan exit code. Cocokkan nama dengan `docker compose ls -a` dan `docker volume ls`. | Pesan `PASS T01 Docker acceptance`, exit code 0. Project acak dan volumenya sudah hilang. Volume lain tetap utuh. | | PENDING MANUAL VERIFICATION |

## Cara mencatat hasil

- Setiap agent menambahkan tes manual milik task-nya dalam PR terkait. Baca versi terbaru sebelum mengedit. Cari ID dan skenario yang sama. Perbarui baris yang ada, pertahankan ID, hasil sebelumnya dan catatan task lain. Untuk skenario baru, gunakan ID berikutnya dalam format `Txx-Mnn`.
- Biarkan **Actual result** kosong sampai diuji. Setelah pengujian, catat SHA, waktu, versi lingkungan, hasil yang teramati dan exit code atau bukti yang sudah disamarkan. Jangan menyimpan token, isi `.env` atau data pribadi. Gunakan `PASS` atau `FAIL` sesuai hasil. Jika skrip berhenti lebih awal, jangan meluluskan langkah yang belum tercapai.
- Gunakan `PENDING MANUAL VERIFICATION` hanya untuk pemeriksaan yang menunggu daemon Docker lokal atau interaksi pengujian owner. Kegagalan, masalah keamanan, kontrak yang tidak kompatibel atau implementasi yang kurang menghentikan kelanjutan task. Laporkan penyebab dan perbarui hasil setelah perbaikan diuji.
- Sampai T05, pekerjaan lanjutan boleh dimulai setelah PR dependency masuk ke `develop`, tes otomatis lulus dan kontrak tersedia serta kompatibel. Seluruh persetujuan dan review tetap wajib. Verifikasi yang ditunda tetap terbuka sampai ada bukti. Rilis ke `main` menunggu seluruh verifikasi wajib lulus.
