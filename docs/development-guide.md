# Panduan pengembangan

Slide 00, 25 dan 26 · [Aturan agent](../AGENTS.md) · [Area per task](roadmap.md#pembagian-tugas)

## Ambil satu task

Baca roadmap, status dan syarat fase. Tentukan satu pemilik, kontrak, file yang boleh diubah, dependensi dan bukti Done When. Bandingkan dengan [matriks reuse](migration.md). Dapatkan persetujuan owner atau PM atas rencana sebelum coding. Contoh untuk T01 setelah T00 diterima, dari clone penuh yang mempunyai remote origin.

```sh
git fetch origin
git worktree add -b feature/T01-foundation ../nusa-t01 origin/develop
cd ../nusa-t01
python scripts/init_env.py
python scripts/check_t01.py --static
python -B tests/baseline.py
python scripts/verify_docs.py
```

## Pembagian tanggung jawab

Foundation memegang migrasi, kontrak, Compose dan store bersama Backend. Backend mengelola REST, Frontend mengelola UI, Gateway mengelola adapter dan kuota bersama Broker. Governance memegang policy dan identitas. Orchestrator, Executor, Control dan Knowledge masing-masing memegang perencanaan, eksekusi, pemulihan dan KB. Benchmark dan Reviewer memeriksa grader secara independen. PM menjaga roadmap dan keputusan. Koordinasikan perubahan lintas area lebih dulu.

## Standar dan perintah

- Pertahankan dependency terkunci. Gunakan `uv sync --locked --no-dev` untuk environment Python dan `npm --prefix frontend ci` untuk frontend. Jangan mengganti revisi Git ketika akses dependency gagal.
- Gunakan tipe yang jelas pada batas modul, error terstruktur, trace yang disaring dan kunci idempoten. Untuk Go gunakan gofmt dan go test setelah module Go tersedia. Frontend memakai TypeScript dan client hasil generate setelah kontrak disepakati.
- Jalankan `python -m compileall -q backend worker`, `uv build --wheel` untuk paket FastAPI, `npm --prefix frontend test` dan `npm --prefix frontend run build` sesuai perubahan. Ikuti [matriks tes](testing.md). Perbarui dokumentasi dengan kontrak dan lokasi aktual.
- Ikuti [pemeriksaan konfigurasi](configuration.md#pemeriksaan-sebelum-startup) dan gunakan project terpisah untuk tes. Gunakan fake provider dan mock tools kecuali ada persetujuan live.

## Serah terima

Setiap agent memperbarui [checklist manual bersama](manual-verification.md) untuk skenario task-nya sebelum review. Gunakan ID yang sudah ada untuk skenario yang sama. Status PENDING MANUAL VERIFICATION mengikuti ketentuan di checklist dan tidak menggantikan approval.

Periksa `git diff --check` serta `git diff --cached --check`. Push branch fitur dan ajukan satu PR ke `develop`. Sertakan task dan owner, ringkasan, SHA, file, perubahan kontrak atau migrasi, perintah dan hasil nyata, screenshot bila perlu, batasan, rollback serta status DONE, PENDING MANUAL VERIFICATION, BLOCKED atau NEEDS DECISION. Reviewer memeriksa semua dependensi. Setelah merge dan backup terverifikasi, branch sementara yang sudah tidak diperlukan boleh dipensiunkan sesuai keputusan owner. [Rilis](deployment.md) mengikuti jalur develop ke main.

## T28 · Validasi plan Rust secara lokal

Dari root repo, masuk ke `rust/`. Gunakan rustup dengan toolchain yang dipatok di `rust/rust-toolchain.toml`.
Build pertama perlu mengunduh dependency. Setelah itu tambahkan `--offline` pada perintah Cargo yang memakai dependency.

```sh
cd rust
cargo test --locked --workspace
cargo fmt --all -- --check
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -- check nusa/tests/data/join.json
cargo run --locked -- check nusa/tests/data/cycle.json
```

Perintah terakhir **sengaja gagal**. Binary `nusa check <plan.json>` mencetak `valid tasks=3` untuk join (exit 0), atau kode seperti `cycle` untuk plan tidak valid (exit 1). Cara panggil salah atau file tidak terbaca memberi exit 2. Gunakan file JSON lokal biasa, bukan stream tanpa akhir.

**Cakupan.** `rust/nusa/src/lib.rs` memeriksa bentuk JSON `Plan` dari `worker/orchestrator/task_plan.py`: 1–128 task, key dan capability, objective, 1–16 kriteria done_when, maksimal 64 dependency per task, referensi, duplikasi dan siklus. Contoh join mengikuti `tests/test_t12_plan.py`. CLI menolak field berulang serta input di atas 16 MiB. Batas transport ini khusus CLI. Keluaran tidak mencetak isi plan.

Ini pemeriksaan lokal sebelum eksekusi, bukan izin untuk menjalankan task. Tidak ada assignment, dispatch, akses model, DB atau perubahan Compose. Worker Python tetap otoritatif. Sebelum mengganti jalur produksi, bandingkan lagi kontrak di kedua implementasi dan uji integrasi pada stack aktual.

## Preflight saat GitHub-hosted runner tidak tersedia

Gunakan saat GitHub-hosted runner tidak tersedia. Runner ini memberi bukti
lokal per SHA; tidak mengubah check GitHub, aturan merge, atau status required
check. Workflow aktif dihapus dari tree ini, tetapi definisi Rust, T06, T22, T23, dan T25 yang
menjadi rujukan runner disimpan byte-identik di `scripts/preflight-reference/`.
Hasil lokal bukan pengganti status required check.

### Checkout dan perintah

Semua mode hanya untuk VM Linux disposable tanpa credential, data nyata,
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

Mode T22 dan T23 menjalankan modul unittest yang sama dengan job historis,
tanpa Docker, database, provider, atau instalasi dependency. Perlu Python
3.10+; runtime dibatasi 5 menit per mode. PASS mensyaratkan minimal dua tes di
setiap modul yang diwajibkan. Semua tes yang ditemukan harus benar-benar jalan,
tanpa skip atau expected failure. T23 memuat
modul T22 juga, tetapi bukti tetap dilabeli sesuai mode yang dijalankan.

```sh
bash /path/to/trusted/scripts/local-preflight.sh t22 <exact-40-char-sha>
bash /path/to/trusted/scripts/local-preflight.sh t23 <exact-40-char-sha>
```

Mode `t06-gateway-unit` hanya menjalankan bagian unit/offline dari langkah
`Gateway unit, race and reusable offline tests` pada snapshot T06.
Siapkan Go 1.26+, GCC, Python 3.12, loopback privat dan cache modul Go
disposable di luar checkout. Runner tidak mengunduh modul, mewariskan
credential pengguna, melakukan panggilan provider, atau memulai Docker.
Ini bukan PASS untuk job `gateway`, job lain atau T06 acceptance penuh.

```sh
export NUSA_PREFLIGHT_GOMODCACHE=/absolute/path/to/disposable/go-modcache
bash /path/to/trusted/scripts/local-preflight.sh t06-gateway-unit <exact-40-char-sha>
```

Runner merekam hasil race per paket, Go vet, kedua modul unittest fake
gateway, kompilasi tiga script Python, dan checker docs. Hanya empat tes
kuota yang membutuhkan PostgreSQL boleh tercatat sebagai `GO_DB_EXCLUDED`:
`TestQuotaLedger`, `TestQuotaPersistentWrite`, `TestQuotaPersistentRead`
dan `TestQuotaGatewaySeed`. Tes itu bukan PASS. Tanpa prasyarat atau cache
yang lengkap, jangan laporkan unit subset sebagai PASS. Gate Docker/Compose,
PostgreSQL, isolasi stack, dan job T06 lain tetap terpisah.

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

### Bukti dan batas

- **PASS (0):** semua perintah untuk mode tersebut berhasil, checkout tetap
  bersih dan SHA sama. Bukan PASS untuk mode/pengujian lain.
- **FAIL (nonzero, biasanya 1):** perintah gate gagal, timeout, atau
  checkout berubah saat tes. Interupsi dapat keluar 130/143. Setelah T25
  gagal/interupsi, buang VM disposable; jangan pakai untuk run lain.
- **BLOCKED (2):** SHA, alat/prasyarat, atau kontrak referensi gate tidak cocok.
  Tidak mendapat PASS jika tidak ada manifest Rust atau jika T25 tidak jalan.
- Sebelum mulai, runner memeriksa hash snapshot referensi pada SHA yang diuji.
  Checkout historis tanpa snapshot memakai path workflow lama. Snapshot yang
  ada tetapi hash-nya berbeda tidak boleh fallback. Jika referensi berubah,
  tinjau ulang pemetaan command dan pin blob.
- Simpan SHA, mode, detail toolchain dan status dari `evidence.log`. File log
  privat ada di folder sementara yang dicetak runner, di luar checkout.
  Simpan hanya log yang sudah direview dan disanitasi. Bersihkan artefak
  build di folder sementara setelah bukti disimpan. Set
  `NUSA_PREFLIGHT_SCRATCH=/path/absolut/di/disk` ke folder yang sudah ada
  di luar checkout jika `/tmp` menggunakan tmpfs kecil.

Untuk uji guard tanpa Cargo/Docker, jalankan `bash scripts/test-local-preflight-checkout.sh`.
