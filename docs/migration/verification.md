# Bukti T00 · 12 Desember 2026

## Source dan pemulihan terbatas

Clone HTTPS privat tidak terautentikasi di workspace. GitHub API menyediakan daftar branch, Compare, tree dan blob. Source direkonstruksi dalam repo lokal terisolasi. Hasil git write-tree cocok dengan tree GitHub untuk b5757ea. Snapshot lokal memakai commit sintetis.

Bundle sementara dari ref lokal baseline diperiksa dengan git bundle verify lalu di-clone ke direktori kosong. Hasil git rev-parse HEAD^{tree} sama dengan sumber, `8ce736f45bdf671e0a02d178cd6034bd48ba6b00`, 188 file. Uji ini tidak menyediakan backup permanen atau history lengkap. Objek kontrak historis 0d11e3b untuk fixture disediakan terpisah melalui Git object store.

## Regresi offline

Jalankan `python tests/baseline.py` dari root kandidat. Untuk pembanding gunakan runner yang sama dengan ROOT mengarah ke checkout baseline. Python 3.12.16, Git 2.56.1.

| Area | Baseline | Kandidat |
| --- | ---: | ---: |
| Executor, 4 suite | 12/12 | 12/12 |
| KB, 3 suite | 5/5 | 5/5 |
| Planner fixture | 4/4 | 4/4 |
| Total | 21/21 | 21/21 |

## Gate yang masih terbuka

- Control dan merge gagal membaca objek Git historis. GitHub tidak menemukan 631c8a1, 6ba0fa2, 8d96e2b, 88eabba dan 70d1861 melalui lookup SHA pendek. Cari objek di clone pemilik sebelum mengganti pin.
- Backend, scheduler dan runtime dispatch gagal import SQLAlchemy, LangGraph dan Deep Agents. Coordinator dan runtime memerlukan image sesuai AGENTS.md. Docker tidak tersedia di workspace.
- Di frontend, npm ci --offline gagal ENOTCACHED untuk Vite. npm test tidak menemukan React dan npm run build tidak menemukan tsc. Build develop dan regression lengkap belum lulus.
- Database aktif dan direktori artefak host tidak tersedia. Belum ada bukti restore data, pengujian Compose atau CI. Tidak ada panggilan provider live.

## Drill lengkap di host pemilik

1. Cocokkan tip terhadap [inventaris](inventory.md). Periksa history untuk secret sebelum membuat bundle. Jika ada temuan, hentikan pengarsipan dan tangani bersama owner.
2. Pada media privat terenkripsi, buat mirror baru dari remote yang disetujui. Jalankan git bundle create dengan --branches --tags dari mirror, verifikasi bundle dan clone --mirror ke lokasi kosong. Bandingkan git for-each-ref untuk heads dan tags dengan mirror sumber, lalu jalankan git fsck --full. Periksa pin lokal secara terpisah.
3. Ikuti [spesifikasi backup](../specs/T38-a-backup-restore-spec.md) untuk proyeksi DB, KB, repo proyek dan artefak. Hindari dump penuh LiteLLM, .env, key, role dan kredensial. Uji restore di volume baru tanpa akses provider.
4. Catat ID backup privat, hash, jumlah ref, hasil cek relasi dan artefak, status build dan regression. Jangan commit data backup. Tahan rilis jika ada selisih.
