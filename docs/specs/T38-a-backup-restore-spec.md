# T38-a: spesifikasi backup dan restore

Snapshot sumber: main pada `0143737`. Semua langkah di bawah adalah kontrak implementasi dan uji T38-a, bukan hasil pelaksanaan.

## Inventaris

| Data | Bukti di repo | Yang harus disimpan |
| --- | --- | --- |
| Database Nusagent `nusa` | `backend/database.py::database_url`; `migration/versions/0001_create_runs.up.sql` sampai `migration/versions/0004_create_merge_batches.up.sql` | Proyeksi app yang diizinkan dan diaudit. Mencakup `alembic_version`, project, run, subtask/dependency/attempt, batch/item, schema dan sequence yang tersedia. |
| Database `litellm` | `compose.yaml` (service `litellm` dan `postgres`); `docs/database.md` (uji restore pgvector); `gateway/transport.py::read_native_spend` | Proyeksi read-only spend dan korelasi yang diizinkan dan diaudit. Keluarkan konfigurasi proxy dan virtual key dari cakupan backup. |
| KB, hasil dan data fixture | `kb/fixture.py::initialize` membuat `kb_runs` dan `kb_chunks`; `kb/web_fixture.py::Fixture.__init__` membuat `web_queue`; `kb/runtime_web.py::RuntimeWeb.__init__` membuat `web_runtime_results` dan `gateway_t09.coordinator_links`; `gateway/cost_trace.py` mendefinisikan ledger fixture. DDL core 0001–0004 tidak membuat tabel itu. | Jika ada pada DB yang dicakup, allowlist app memasukkannya dan manifest mencatat owner, schema, jumlah baris dan ekstensi. Jika fixture memakai DB/volume lain, backup sebagai cakupan terpisah hanya bila diminta. Catat ketidakadaan secara eksplisit. |
| Repo produk | `compose.yaml` memasang `product_repos` pada agent dan `project-repos-init`. `backend/project_repos.py::resolve_project_repo` memeriksa `projects.repo_path`, checkout root, dan metadata Git. | Bundle lokal mandiri per project. Rekam UUID project, path relatif volume, branch default registry, symbolic HEAD dan refs/SHA. Pertahankan semua ref yang tercakup, termasuk branch retained. Registry tanpa repo valid memblokir backup lengkap. |
| Konfigurasi dan ownership DB | `compose.yaml` (image, mount, volume dan role DB); `backend/database.py::database_url`; `docs/database.md` (restore role); `.gitignore` (`.env`, `/backups/`). | Manifest menyimpan commit, revisi Alembic, versi image/Postgres/pgvector, mapping volume/port, nama role dan owner DB; kredensial diprovisikan terpisah di tujuan. Role hanya sebagai nama dan ownership tanpa verifier. |

`docs/database.md` mencatat latihan migrasi/restore historis untuk dua DB, bukan bukti backup terjadwal atau bundle repo telah dipulihkan. `README.md` menyebut volume Postgres lama; `compose.yaml` mendefinisikan `postgres_pgvector_data` dan `product_repos`.

## Snapshot konsisten

1. Ambil maintenance lock tunggal. Tutup admission dan dispatch, fence writer DB dan Git, lalu validasi semua claim terhadap fence durable yang sama. Hentikan writer serta pengirim eksternal secara tertib. Pertahankan fence selama capture kedua database dan repo. Jika writer belum berhenti atau state belum committed dan tidak dapat dibuktikan, status blocked dan tidak ada marker complete.
2. Bedakan hold unresolved yang sudah committed dari write yang masih berjalan atau tidak fenced. Hold committed boleh ikut backup jika identitas reservation, call, key hash, scope/window, state, dan bukti yang ada konsisten. Receipt yang belum terlihat tidak mengizinkan release atau resend. Simpan windows, reservations, ledger, audit release/write-off, opening receipts, scope block, dan referensi korelasi berdasarkan [T41-a](../../kb/T26-a-schema-spec.md).
3. Gunakan daftar schema, relasi, kolom dan struktur nested yang diaudit untuk proyeksi app dan native. Allowlist native meliputi request ID, litellm_call_id, hash run key, model/jenis pemanggilan, usage, spend dan waktu yang dibutuhkan untuk bukti otoritatif. Validasi asal tabel native, versi, scope, identitas dan provenance, serta nilai yang diambil. DB native pemulihan menerima proyeksi bukti terisolasi tanpa DDL pada sumber. Data campuran atau field tak dikenal memblokir backup sampai pemisahan terverifikasi. Jangan membuat dump penuh native yang membawa key atau config, ataupun dump role dengan password verifier, meski terenkripsi. Saring sebelum staging, log, manifest dan artefak. Provisikan credential secara terpisah.
4. Verifikasi identitas project Compose, DB dan volume yang diharapkan. Catat allowlist, revisi, type, constraints, jejak provenance, digest nilai yang tervalidasi, serta last_value dan is_called tiap sequence. Validasi referensi project ke repo. Count membantu diagnosis, tetapi bukan bukti kesetaraan.
5. Untuk setiap repo, verifikasi ref, object reachable dan provenance, symbolic HEAD atau detached SHA, path relatif, branch default, dan riwayat Git sebelum bundle. Scan nilai canary dan kredensial pada object yang akan dibundel, riwayat, serta file kerja. Bundle berisi ref committed yang terverifikasi. Sesuai D108, simpan dirty worktree, untracked yang perlu dipertahankan, Git index termasuk stage konflik, detached commit serta bukti merge dalam representasi backup terpisah yang terbukti bisa direstore ke volume project. Jika representasi tidak didukung, rahasia terdeteksi, atau verifikasi gagal, catat blocked untuk backup lengkap. Jangan bersihkan, reset, atau ubah artefak terlindungi.
6. Manifest mencatat ID snapshot, DB/volume yang diharapkan, exact artifact set dengan path relatif aman, ukuran dan SHA-256, identitas project/ref, dan versi schema/provenance. Tolak path absolut, escape, link di luar root, file tak terdaftar atau hilang. Jangan simpan rahasia atau nilai row pada manifest/log. Enkripsi set yang lolos filter dan verifikasi autentikasi. Publish marker complete secara atomik setelah drill restore dan pembandingan. Set parsial tetap gagal dan set complete sebelumnya dipertahankan.

## Restore dan verifikasi

| Langkah | Kontrak |
| --- | --- |
| 1. Isolasi | Pakai nama Compose disposable, volume kosong, port dan root repo terpisah, serta jaringan fixture tanpa provider live. Tolak jika inspeksi menemukan resource utama. Jangan menjalankan `down -v` di stack utama. |
| 2. Validasi artefak | Pilih set `complete` atau staging yang sedang menjalani drill. Verifikasi autentikasi/integritas, dekripsi privat, periksa exact artifact set, path relatif, checksum dan manifest proyeksi, dan cocokkan versi DB/pgvector. Sediakan image ber-extension kompatibel sebelum restore. Jangan memakai `--clean` terhadap cluster berisi data. |
| 3. Restore database | Jalankan hanya Postgres disposable. Verifikasi target DB/volume kosong. Provisikan role dan credential disposable terpisah. Restore schema app dan proyeksi yang disetujui dengan FK, owner, ekstensi dan sequence. Muat bukti native sebagai proyeksi read-only dengan provenance tervalidasi. Jika proses berhenti setelah DB pertama, jangan aktifkan layanan atau lanjut dengan keadaan campuran. Retry ke target disposable baru dan pertahankan set complete terakhir. |
| 4. Restore repo | Gunakan path relatif checkout baru di volume disposable. Pilih branch sentinel yang tidak ada di manifest; `git init --initial-branch=<sentinel> <checkout>`, lalu `git -C <checkout> fetch --no-tags <bundle-lokal> '+refs/*:refs/*'`. Gunakan kembali symbolic HEAD/branch default dari manifest dan checkout, tanpa menambah remote/kredensial. Cocokkan ref dan SHA, lalu restore dan verifikasi detached object, worktree dirty, index dan bukti merge dari representasi yang disetujui. Jalankan `git fsck --full`; validasi registry dan lokasi metadata. |
| 5. Bandingkan sebelum startup | Bandingkan schema, owner, extension, revisi, nilai baris dan provenance native, last_value dan is_called, serta refs/SHA/HEAD dan artefak project. Cocokkan exposure, scope block dan audit. Ketidaksesuaian memblokir startup. |
| 6. Rekonsiliasi terisolasi | Admission dan dispatch eksternal tetap tertutup. Reconciler yang sah membaca bukti native yang direstore dan memproses hanya receipt otoritatif dengan dedup. Missing row tidak melepas hold dan tidak memicu resend. Write-off terkoreksi sekali pada window asal dan seumur run. Receipt lebih tinggi mempertahankan blok scope tanpa kebocoran biaya atau kredit pada window berjalan. Smoke hanya fake offline setelah pembandingan. |

## Dampak lifecycle

| Aksi pada stack utama | Yang hilang/bertahan | Backup yang relevan |
| --- | --- | --- |
| `docker compose stop` | Proses berhenti; state yang hanya di memori tidak dipulihkan oleh backup. Container dan named volume tetap tersedia. Sumber topologi: `README.md`, mount `compose.yaml`. | Proyeksi dan artefak repo memulihkan state durable ke tempat lain, bukan heap proses. |
| `docker compose down` | Container/jaringan Compose dilepas. Named volume tidak dihapus tanpa `-v`; jangan mengandalkan writable layer container. `compose.yaml` membedakan dua named volume dari bind mount source. | Proyeksi DB dan mapping ownership serta bundle dan representasi artefak repo. |
| `docker compose down -v` | Terlarang pada stack utama. Bisa menghapus `postgres_pgvector_data` (kedua DB) dan `product_repos` yang dideklarasikan di `compose.yaml`. | Pulihkan proyeksi app dan native, mapping ownership dan artefak repo yang lolos verifikasi. State yang tidak dipin atau tidak tercakup tidak dijanjikan pulih. |

## Rahasia, retensi, dan jadwal

- `backups/` diabaikan oleh `.gitignore`. Jangan buka hanya untuk audit, tambah ke Git, atau cetak dump, bundle, verifier, row atau key. Bundle sensitif karena membawa riwayat Git. Log ops akses terbatas hanya menyebut ID, status generik dan hitungan agregat. Manifest lengkap tetap privat.
- Enkripsi dump/bundle/manifest saat disimpan dan autentikasi integritas. Simpan key pemulihan di luar volume/media backup dengan akses least privilege; uji recovery key pada salinan disposable. Hindari credential pada argumen, debug echo dan staging yang dapat dibaca umum. Jangan catat nilai rahasia saat gagal.
- Usulan retensi: 7 set harian dan 4 mingguan, minimal dua set terverifikasi di media/lokasi berbeda, serta snapshot pre-change sampai restore pengganti lulus. Jangan hapus salinan valid terakhir. Hapus secara aman setelah validasi pengganti. Ukur RPO/RTO lewat drill, bukan asumsi.
- Backup manual wajib sebelum perubahan volume/schema yang disetujui. Scheduler kelak menggunakan prosedur dan lock sama, misalnya harian saat idle. Jika fence gagal, batalkan dan laporkan; jangan meninggalkan hasil parsial sebagai lengkap. Lakukan restore drill berkala. Tidak ada scheduler yang diaktifkan oleh spec.

## Test matrix T38-a (future, local fake only)

| Kasus | Acceptance |
| --- | --- |
| Rahasia dan asal bukti | Seed canary pada config, key/verifier, field campuran, log, dan commit Git lama. Field tak dikenal dan sejarah yang mengandung rahasia memblokir complete. Nilai canary absen dari staging, manifest, log dan artefak. Bukti native yang diizinkan mempertahankan provenance dan nilai tepat. |
| Fence dan state campuran | Writer tak fenced atau write belum committed memblokir complete. Hold unresolved yang sudah committed pulih dengan UUID, scope, window, key hash, native correlation, audit dan ledger konsisten. Restart tidak resend, melepas missing receipt, atau membuka external dispatch. |
| Restore tepat dan guard target | Bandingkan nilai, schema, sequence last_value dan is_called, relasi project/ref, serta exact artifact set dari manifest. Tolak DB/volume lain, salah hash, path escape dan artefak ekstra. |
| Artefak D108 | Restore dirty worktree, konflik index, detached commit, dan bukti merge. Representasi unsupported, rahasia, atau unverifiable memberi status blocked tanpa cleanup. |
| Restore putus | Crash setelah DB pertama, retry ke target fresh. Tidak ada startup pada target parsial dan set complete terakhir tetap tersedia. |
| Write-off dan rollover | Restore write-off dengan receipt absent, lalu uji receipt lebih rendah, nol, lebih tinggi, duplikat, dan konflik. Charge efektif terkoreksi sekali di window asal dan seumur run. Receipt lebih tinggi memblokir scope. Tidak ada charge atau kredit tambahan pada window berjalan. |
| Jadwal dan retensi | Contoh planned. Fake clock menguji lock, dan hanya set complete yang eligible untuk retensi. Salinan complete terakhir tetap ada. |

## Open questions

Jadwal dan retensi tetap usulan untuk rollout. Ukur RPO/RTO pada drill. Validasi representasi artefak dan proyeksi native sebelum mendukung complete. Tidak ada keputusan kebijakan baru pada revisi ini.

## Unverified

- Isi, jumlah dump, umur dan integritas nyata di `backups/` tidak diperiksa. Audit menyebut dua dump; `docs/database.md` adalah catatan historis, bukan pengamatan folder saat ini.
- Tidak ditemukan script bernama backup/restore pada tracked tree `0143737` di luar folder terlarang. Scheduler, SOP eksternal, dan drill restore Git di luar repo: unverified.
- `backend/project_repos.py` membuktikan resolver, bukan bundle/export. Isi volume, tabel native, key material, lokasi tabel fixture aktual dan keberhasilan restore lengkap: unverified. Tidak ada perintah operasional yang dijalankan.
