# Local preflight Nusa

Gunakan saat GitHub-hosted runner tidak tersedia. Runner ini memberi bukti
lokal per SHA; tidak mengubah check GitHub, aturan merge, workflow yang
sudah ada, atau status required check. Laporkan hasil hosted secara terpisah.

## Checkout dan perintah

Kedua mode hanya untuk VM Linux disposable tanpa credential, data nyata,
akses ke layanan luar, atau stack Nusa lain. Putuskan akses jaringan keluar
VM/daemon sebelum tes. Runner ini bukan sandbox: Cargo offline hanya
menutup akses Cargo ke registry, bukan akses jaringan build script atau tes.
Jalankan hanya source yang sudah direview dan boleh diuji.

Siapkan Bash 4.4+, GNU timeout, Python 3.9+ dan cache terlebih dahulu.
Gunakan worktree detached baru pada **SHA yang akan diuji**. Sebelum dan
setelah cek, runner menolak perubahan, file untracked/ignored, serta index
flag seperti assume-unchanged dan skip-worktree. Ia mencocokkan SHA-1 blob
Git dengan byte file mentah dan executable bit di disk, bukan hasil filter
Git. Symlink, Git submodule, serta entry khusus lain ditolak. Tidak melindungi
dari penulisan bersamaan; jangan gunakan checkout yang sedang diedit atau
dibagi dengan proses lain.

Untuk menguji PR lama yang belum memiliki runner, pakai path absolut menuju
runner dari checkout tepercaya lain (script dan helper Python harus tetap
bersebelahan). Tetap jalankan dari root checkout PR.
Jika ingin mencocokkan checkout merge GitHub, uji **SHA merge yang tepat**
secara terpisah; hasil pada PR head tidak otomatis berlaku padanya.

```sh
bash /path/to/trusted/scripts/local-preflight.sh rust <exact-40-char-sha>
```

Mode Rust memakai Bash 4.4+, Rust 1.90.0 beserta rustfmt dan Clippy, dan
cache Cargo lokal. Scope-nya sama dengan matriks Rust preflight: manifest
tracked, lockfile tracked, format check, locked workspace tests, dan
Clippy all-targets dengan warning ditolak. Batas 20 menit per workspace;
Cargo dijalankan offline.
Cache yang tidak lengkap membuat perintah gagal; runner tidak mengunduhnya.
Tes ignored tetap ignored, sama seperti workflow. Gate lain, termasuk tes
driver PostgreSQL tersendiri, tidak dicakup oleh mode ini.

```sh
export PLAYWRIGHT_BROWSERS_PATH=/absolute/path/to/preinstalled/playwright-browsers
bash /path/to/trusted/scripts/local-preflight.sh t25 <exact-40-char-sha> --isolated-disposable-docker
```

Untuk T25, siapkan Python 3.12 + Playwright + dependencies
Chromium, Docker dan Compose yang terpasang sistem, dan cache build/image.
**Putuskan akses jaringan keluar VM/daemon** sebelum menjalankan tes.
Runner tidak bisa memverifikasi isolasi jaringan. Fixture memakai
`docker compose up --build`, jadi tanpa isolasi daemon bisa mencoba
mengunduh image/dependency. Port fixture harus kosong. Socket Docker harus
lokal di `/var/run/docker.sock`, bukan socket yang diteruskan ke host lain.
Jangan jalankan di Docker Desktop yang sedang menampung project penting.

Mode itu menjalankan perintah tes yang sama dengan job browser:
`python -m tests.e2e.offline_worker`, dengan batas 30 menit. Ia mulai dengan environment kosong
dan konfigurasi Docker baru; fixture membuat credentials sintetis dan
project Compose sementara sendiri. Tidak menginstal dependencies, tidak
mengambil kredensial lokal, dan tidak memberi izin atas provider/aksi nyata.

## Bukti dan batas

- **PASS (0):** semua perintah untuk mode tersebut berhasil, checkout tetap
  bersih dan SHA sama. Bukan PASS untuk mode/pengujian lain.
- **FAIL (nonzero, biasanya 1):** perintah gate gagal, timeout, atau
  checkout berubah saat tes. Interupsi dapat keluar 130/143. Setelah T25
  gagal/interupsi, buang VM disposable; jangan pakai untuk run lain.
- **BLOCKED (2):** SHA, alat/prasyarat, atau kontrak workflow tidak cocok.
  Tidak mendapat PASS jika tidak ada manifest Rust atau jika T25 tidak jalan.
- Sebelum mulai, runner membandingkan blob workflow pada SHA dengan definisi
  yang direview. Jika berbeda, tinjau ulang pemetaan command dan pin blob.
- Simpan SHA, mode, detail toolchain dan status dari `evidence.log`. File log
  privat ada di folder sementara yang dicetak runner, di luar checkout.
  Simpan hanya log yang sudah direview dan disanitasi. Bersihkan artefak
  build di folder sementara setelah bukti disimpan. Set
  `NUSA_PREFLIGHT_SCRATCH=/path/absolut/di/disk` ke folder yang sudah ada
  di luar checkout jika `/tmp` menggunakan tmpfs kecil.

Untuk uji guard tanpa Cargo/Docker, jalankan `bash scripts/test-local-preflight-checkout.sh`.
