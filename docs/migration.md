# Laporan konsolidasi T00

**T00 · DONE.** PR #4 mengintegrasikan restrukturisasi ke `develop@20ad95f`. PR #5 membawa tree yang sama ke `main@ae9dc32`. Owner menerima matriks reuse dan perubahan adapter CLI. PR #6 masuk ke `develop@f6468fd` dan PR #7 ke `main@489e0b9`. Kedua commit memiliki tree `594fe3e`. Lihat [status per subtask](roadmap.md#p0-konsolidasi-repo). Baseline PDF adalah `b5757ea`.

## Sebelum dan sesudah

| Area | Sebelum konsolidasi | Hasil T00 |
| --- | --- | --- |
| Branch | 23 termasuk 20 branch historis | Dua branch permanen setelah cleanup, diverifikasi sebelum T01 |
| Dokumentasi | 24 file di docs termasuk beberapa generasi roadmap, eksperimen, spesifikasi dan folder migrasi | 16 dokumen aktif dalam satu tingkat, [arsip berversi](../archive/README.md) dan satu roadmap |
| Implementasi | Modul Python dan harness berdampingan, beberapa import mengambil fixture sebagai sumber logic | Worker terpisah untuk scheduler, pengaturan, worktree, evaluasi, rilis dan validasi vektor. Adapter lama mengarah ke sumber yang sama |
| Backend dan tes | Handler fixture dan tes berada di backend | Handler di tests/fixtures/routes, tes repo di tests. Compose fixture me-mount handler terpisah |
| Gateway dan tes | Adapter dan tes bergantung pada runner satu kasus | `gateway/codex_bridge/` menerima teks saja. Compose di `docker/codex-bridge/`. Tes adapter di `tests/subscription_gateway/` dan tes reviewer di `tests/contracts/` |
| Dependency | Sejumlah pin mengacu ke commit yang tidak ada dalam clone | 14 pin dipetakan ke commit integrasi yang mencatat asalnya. Lockfile Python dan frontend dipertahankan |
| Konfigurasi | Template manual dan beberapa mount mengacu ke worktree saudara | Generator env sekali pakai, pola ignore dan jalur mount dalam satu repo |

## Audit branch dan backup

[Audit awal](../archive/README.md) memuat inventaris branch dan [150 commit di luar main](../archive/unique-commits.csv) pada freeze sebelumnya. Sesudah PR #4 dan #5 hanya tiga tip yang berubah. Dua puluh tip historis dan seluruh tag tetap identik. Tabel berikut mencatat keputusan pada snapshot sebelum PR final.

| Kelompok | Keputusan dan bukti |
| --- | --- |
| `main` dan `develop` | REUSE sebagai dua branch permanen. Integrasi melalui PR tanpa force-push |
| `feature/T00-consolidation` | REUSE sementara. Simpan tip terbaru dalam bundle, periksa hasil integrasi di kedua branch permanen lalu hapus terakhir |
| `build/*` | ARCHIVE enam handoff. REFACTOR tes kontrak dari build/reviewer. DROP stack lama dari build/foundation |
| `codex/*` | ARCHIVE sembilan branch dokumentasi dan spesifikasi. PR #1 terintegrasi. REFACTOR bridge dan tes HTTP, DROP runner lama |
| `pm/docs` dan `reviewer/t04` | ARCHIVE 52 perubahan PM termasuk catatan, screenshot dan stack usang. Simpan laporan reviewer di bundle |

Bundle privat dengan 243 commit, 23 branch dan 16 tag memuat baseline kedua PR. Verifikasi ulang setelah perubahan tip. Bandingkan seluruh SHA terhadap manifest privat terbaru, termasuk tip fitur setelah review. Jika ada selisih, hentikan penghapusan branch terkait, klasifikasikan delta dan perbarui backup. Owner menyetujui penghapusan branch usang setelah pemeriksaan tersebut. Jangan menghapus branch permanen.

**Hasil akhir T00.** PR #8 dan #9 mencatat penerimaan owner. Sebelum T01, GitHub hanya memuat `develop@3d337fa` dan `main@5dd08f9`. Kedua commit menunjuk tree `e60e844f708e6e323636e4e571d18e73ee28b353`. Restore bundle final sebelum cleanup memverifikasi 23 branch, 16 tag dan 249 commit. T01 tetap membutuhkan pengujian Docker tersendiri.

## Matriks reuse dan skip

| Area | Klasifikasi | Gap terhadap slide dan task |
| --- | --- | --- |
| Compose, frontend shell | REUSE | T01 dan T05 memerlukan tujuh layanan, UI live dan reconnect |
| Kontrak, SQL, Alembic, readiness | REUSE | T02–T03 memerlukan kontrak lintas bahasa, outbox, audit dan upgrade teruji |
| FastAPI, transport LiteLLM dan kontrol | REFACTOR | T04, T06–T10 dan T15 memerlukan API Go, adapter CLI, kuota sebelum dispatch, policy, identitas, Broker dan watchdog independen |
| Worktree, scheduler, quality dan release | REUSE | T11–T14 memerlukan sandbox, planner umum, graph dan rilis terverifikasi. Tes fixture terbatas |
| KB dan pembelajaran | REFACTOR | T16–T17 memerlukan scope, retensi, embedding target dan lifecycle policy |
| Codex HTTP Bridge | REFACTOR | Pertahankan batas sesi dan tes HTTP untuk T06. T18–T23 tetap memerlukan empat grader dan eksperimen resmi |
| Dokumen lama, probe dan laporan terdahulu | ARCHIVE | Simpan bukti di revisi lama. Probe yang masih dipakai tetap tersedia secara terisolasi |
| Stack duplikat, runner satu kasus, evaluator dengan socket host dan instruksi usang | DROP | Tidak dibawa ke jalur aktif. Snapshot tetap tersedia untuk audit |
| Integrasi dan rilis | REFACTOR | T00 memerlukan review dan build integrasi. T24 memerlukan bukti rilis tersendiri |

**Skip penuh 0 dari 25.** Jangan mengulang penulisan implementasi yang lulus paritas lokal. Semua syarat penerimaan produk tetap berlaku. [Roadmap](roadmap.md) memuat dependency dan tanggal per subtask.

## Hasil verifikasi

| Pemeriksaan | Hasil pada kandidat T00 |
| --- | --- |
| Clone Git dari mirror, history dan migrasi | Checkout terpisah, fsck dan diff terhadap migrasi 0001–0005 bersih |
| Backup Git | Bundle lengkap, verifikasi SHA-256, clone mirror baru, fsck strict, 39 ref identik dan 243 commit sebelum PR final |
| Dependency | uv lock dan uv sync terkunci lulus dengan Python 3.12.16. npm ci lulus dengan Node 24 |
| Python | 47 tes dalam 14 suite offline, 18 tes proyek/scheduler/dispatch dan 10 tes coordinator/runtime lulus pada host. Pemeriksaan input reviewer lulus |
| Build | Wheel FastAPI terisolasi berhasil. Delapan tes React dan build TypeScript/Vite berhasil |
| Compose | Validasi konfigurasi root dan Codex HTTP Bridge lulus dengan Compose standalone 2.39.4. Docker daemon tidak tersedia untuk build image atau startup stack |
| Database | PostgreSQL 16.2 lokal, pgvector dan btree_gist. Probe migrasi menjalankan DB kosong, berisi data, adopsi penuh dan parsial. Enam skema tidak kompatibel ditolak. Readiness lulus setelah restart dan sentinel LiteLLM tetap utuh |
| Drill sintetis saat PR #4 | pg_dump dan pg_restore ke DB baru, 21 tabel dengan 22 baris memiliki jumlah dan hash isi yang sama. Tidak mencakup data atau volume pengguna |
| Dokumentasi | Validasi lokal memeriksa 16 dokumen, 25 task, 54 subtask, tanggal, dependensi serta tautan. Sembilan diagram lulus parser Mermaid 11 |
| Restore operasional | N/A. Owner mengonfirmasi data dummy saja. Skema dan riwayat migrasi tetap wajib dipertahankan |
| Integrasi | Checkout bersih hasil merge PR #6 lulus 75 tes Python dan 8 tes frontend, kedua build, migrasi serta validasi Compose. PR #7 mempertahankan tree yang sama |
| Batas verifikasi | Tidak ada check run CI GitHub pada kandidat, daemon Docker atau panggilan provider live. Hasil cleanup ada di bagian audit branch. |

Simpan bundle dan manifest bernama sama dengan ekstensi `.bundle` dan `.json` di luar checkout. Cocokkan checksum dengan catatan tepercaya, lalu jalankan `python scripts/verify_backup.py ../Nusa-T00-final.bundle`. Pemeriksaan mencakup SHA-256, restore mirror kosong, fsck strict, ref dan jumlah commit. [Inventaris](../archive/README.md) mencatat sejarah keputusan. Untuk keputusan hapus gunakan manifest terbaru.

## Cakupan PDF

| Slide | Dokumen aktif | Batas |
| --- | --- | --- |
| 00–00.1 | [Migrasi](migration.md), [folder](folder-structure.md) | Restore Git lulus, data operasional N/A, cleanup remote terverifikasi |
| 01–02 | [Arsitektur](architecture.md), [deployment](deployment.md) | Empat layanan persisten di T00, tujuh pada konfigurasi T01 |
| 03–04 | [Database](database.md), [desain](system-design.md) | Skema 0006 dan audit 0007 |
| 05–06 | [API](api-contracts.md), [alur](system-flow.md) | FastAPI lokal dan Preview dibedakan dari target |
| 07–08 | [Gateway](subscription-gateway.md) | Bridge Python terpisah dari gateway Go |
| 09–11 | [Governance](ai-governance.md) | Policy, identitas, Broker dan approval |
| 12–16 | [Organisasi](ai-organization.md), [alur](system-flow.md) | Workspace, DAG, graph, quality dan recovery |
| 17–18 | [KB](ai-organization.md), [lifecycle](ai-governance.md) | Retensi dan perubahan versi belum aktif |
| 19–24 | [Benchmark](benchmark.md), [tes](testing.md) | Bukti historis dipisahkan dari hasil baru |
| 25–27 | [Roadmap](roadmap.md), [pengembangan](development-guide.md), [indeks](README.md) | Penerimaan, ownership dan keputusan terbuka |

## Rollback

Sebelum integrasi, tutup PR dan gunakan revisi dasar. Sesudah merge, ajukan revert commit konsolidasi melalui PR ke develop. Jika merge commit digunakan, pastikan parent integrasi sebelum memilih mainline. Tidak ada DDL atau volume produksi yang diubah T00. Untuk memulihkan branch yang diarsipkan, gunakan [drill](deployment.md#backup-dan-restore), periksa SHA manifest dan buat kembali hanya ref yang tidak ada. Jangan timpa branch yang bergerak.

## Audit T02

Basis `develop@c4444eb` setelah PR #10. Pertahankan 15 file versi 0001–0005, termasuk SQL, constraint, trigger reservasi, pgvector berdimensi 3 dan seluruh riwayat fixture. Tidak ada penggantian ledger. [0006](../migration/versions/0006_contract_state.up.sql) menambah relasi tanpa mengisi data fiktif untuk run lama. [Probe](../migration/t26_probe.py) membandingkan OID dan baris aplikasi setelah upgrade dari 0005. Jalur baru memakai kontrak v1. Dataclass Python lama tetap melayani fixture.

Sebelum upgrade database yang berisi data, hentikan penulisan dan uji restore backup 0005 ke database terpisah. Jika transaksi migrasi gagal, periksa revisi sebelum mencoba lagi. Sesudah commit, hentikan penulisan dan rekonsiliasi request, HOLD dan receipt yang lebih baru sebelum beralih ke restore terverifikasi dengan binary lama. Jangan memutar ulang aksi yang hasilnya belum pasti. Downgrade destruktif ditolak.

## Audit T03

Adhika menyetujui desain dan reuse T03 sesudah [PR #10](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/10) dan [PR #11](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/11) masuk ke develop. Basis `ae307cdb156b56c5a863ea4a952e89ef9c680650`. Pertahankan kontrak v1, Compose terisolasi, outbox dan riwayat 0001–0006. [0007](../migration/versions/0007_audit.up.sql) memperluas run_events dan menggunakan kembali receipts serta evidence_refs. Modul baru menangani [rekonstruksi](database.md#audit-t03), volume privat dan tracing.

Sebelum upgrade, hentikan penulisan, selesaikan atau rekonsiliasi run aktif pada 0006 dan uji restore terpisah. Riwayat lama dipertahankan tanpa membuat event v1 fiktif. Run tanpa run.created v1 tidak bisa menerbitkan aksi terverifikasi. Setelah upgrade gunakan binary dan readiness 0007 bersama-sama.

Untuk rollback, hentikan penulisan dan simpan snapshot DB dan volume bukti yang konsisten. Rekonsiliasi efek, receipt dan file tanpa referensi bila hasil commit tidak diketahui. Pulihkan backup 0006 teruji bersama aplikasi sebelumnya lewat PR revert. Jangan menghapus riwayat atau mengulangi aksi. Lihat [prosedur restore](deployment.md).

## Audit T04

Desain dan reuse sebelum implementasi, 13 Desember 2026. Basis develop b0d458f setelah PR #11 dan #12. Persetujuan Adhika mencakup desain, reuse dan merge lewat PR. Slide 00.1, 03–05, 25–26.

- Reuse port, image dan isolasi T01. Port kontrak GET health dan ready FastAPI ke satu listener Go. Pertahankan backend dan fixture historis, tanpa memasang handler fixture atau Preview.
- Reuse validasi Case dan transaksi CreateRun T02, batas project dari sesi, state_version, run_leases, status dan metrik PostgreSQL. Kunci run dan case saat claim atau menyelesaikan HOLD. Batasi approval pada human_owner aktif sesuai binding. Gunakan Snapshot dan Artifact T03 serta urutan audit DB untuk SSE.
- Backend menambah OpenAPI dan sesi lokal sementara. Project memakai tabel yang ada. Draf KB dan policy di ruang privat terpisah dari bukti, tanpa publikasi, embedding atau engine policy. Foundation tetap menguasai skema v1 dan migrasi. Tidak ada perubahan skema, akses worker ke DB, provider atau dispatcher. Uji batas worker dengan klien Python sintetis.
- Risiko utama berupa replay, kebocoran antarproject dan state usang saat restart. Uji konkurensi, pencabutan sesi, reconnect dan penolakan approval. Rollback dengan menghentikan penulis, merekonsiliasi lease, HOLD dan outbox, mencadangkan DB dan volume bersama lalu revert PR ke develop. Jangan mengulang aksi yang hasilnya belum diketahui.

## Audit T05

Adhika menyetujui desain, reuse dan perbaikan endpoint pada 13 Desember 2026. Frontend Agent mengerjakan satu PR dari develop 7491827 (T02 #11, T03 #12 dan T04 #13). Tree lokal b52c62d identik. Acuan slide 06, 25 dan 26.

1. Tambah pembacaan task per run dan daftar run terbaru di API Go. Gunakan akses T04, Task v1 dari T02 dan relasi PostgreSQL dalam satu snapshot. Tolak data yang tidak konsisten. Jangan kirim kolom hasil internal. Uji kontrak dan isolasi sebelum menyambungkan UI.
2. Pertahankan shell React, Tailwind, font, tema, Bot dan demo terpisah. Perbaiki proxy Vite dan Nginx. Buat client TypeScript dari OpenAPI. Gunakan sesi T04 hanya dalam memori, cache per tampilan, snapshot terotorisasi dan SSE dengan cursor. Pertahankan ID run di fragment untuk memuat ulang setelah autentikasi.
3. Gunakan audit T03 untuk timeline, receipt dan verifikasi. Ikat keputusan pada ETag payload. Jangan meniru worker atau memanggil provider. Uji komponen dan Playwright terhadap API serta cluster sementara, lalu regresi dari checkout bersih. Tunda hanya pemeriksaan container lokal.


## T07 · Migration 0008 (kandidat)

Upgrade additive dari 0007. Skema lama dan data lama dipertahankan; schema readiness harus mengenali tabel dan guard baru. Jalankan acceptance upgrade/restore pada cluster sintetis sebelum merge. Rollback: hentikan admission, drain job dan rekonsiliasi seluruh dispatch yang belum diketahui. Simpan backup dan bukti audit, lalu gunakan prosedur restore versi sebelumnya yang telah diuji; jangan downgrade/drop ledger aktif atau menjalankan kode gateway lama terhadap job yang masih berjalan. Koordinasi kompatibilitas dengan Foundation diperlukan.
