# Verifikasi manual Nusa

[Roadmap](roadmap.md) · [Konfigurasi](configuration.md) · [Deployment](deployment.md) · [Pengujian otomatis](testing.md)

Gunakan satu baris per skenario. Mulai dari task paling awal yang masih menunggu. Catat hasil pada revisi yang benar-benar diuji. Jika satu perintah memeriksa beberapa skenario, jalankan sekali dan gunakan output yang sama untuk menilai setiap baris.

## T01 · Docker lokal

**Stack default, M01–M04.** Satu pengujian sudah lulus di laptop pemilik sebelum penambahan overlay. Bukti berupa tangkapan layar hasil akhir. SHA dan versi Docker tidak terlihat. Tidak perlu mengulangi pengujian tersebut untuk memeriksa dev.

**Development, M05–M08.** Gunakan checkout bersih yang sudah memuat [overlay](../compose.dev.yaml) dan Docker Desktop Linux containers. Di CMD Windows jalankan dari root repo. Pastikan [port tersedia](configuration.md#pemeriksaan-sebelum-startup). Catat hasil `git rev-parse HEAD`, `docker version` dan `docker compose version`. M05 menguji project sementara tanpa mengubah `.env`. Periksa `echo %ERRORLEVEL%` segera setelah skrip selesai. Untuk M06–M08 jalankan `py -3.13 scripts/init_env.py` sekali, lalu gunakan satu stack dev bersama. Ikuti [langkah deployment](deployment.md#mode-development) dengan `py -3.13` sebagai pengganti `python`.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T01 | T01-M01 | Startup, migrasi dan readiness | Jalankan `py -3.13 scripts/check_t01.py` sekali untuk M01–M04. Periksa build, job migrasi dan pemeriksaan HTTP pertama. | Migrasi keluar dengan kode 0. Tujuh layanan sehat. UI, health dan readiness API langsung maupun via Nginx merespons 200. | Skrip mencapai pemeriksaan tujuh service sehat, migrasi dan UI/API loopback lalu mencetak PASS akhir. | PASS | Tidak tercatat pada bukti historis |
| T01 | T01-M02 | Isolasi worker | Cari pesan `PASS seven healthy services, migration, loopback UI/API, worker isolation` pada output yang sama. | Worker non-root menjangkau Broker. Akses langsung ke lima layanan lain lewat DNS dan IP ditolak. Tidak ada secret atau socket Docker pada worker. | Output pemilik menunjukkan `PASS seven healthy services, migration, loopback UI/API, worker isolation`. | PASS | Tidak tercatat pada bukti historis |
| T01 | T01-M03 | Persistensi PostgreSQL | Periksa kedua pesan `PASS persistence` sesudah siklus stop/up dan down/up. | Baris sintetis tetap sama dan pemeriksaan kesehatan serta isolasi tetap lulus pada kedua siklus. | Terlihat `PASS persistence after down and up` dan PASS akhir, yang dicapai setelah kedua siklus sukses. | PASS | Tidak tercatat pada bukti historis |
| T01 | T01-M04 | Pembersihan project uji | Periksa nama `Temporary Compose project`, pesan terakhir dan exit code. Periksa nama volume dan container yang dihapus. | Pesan `PASS T01 Docker acceptance`, exit code 0. Project acak dan volumenya sudah hilang. Volume lain tetap utuh. | Terlihat penghapusan container, jaringan dan volume project uji diikuti `PASS T01 Docker acceptance`. | PASS | Tidak tercatat pada bukti historis |
| T01 | T01-M05 | Penerimaan overlay dev | `py -3.13 scripts/check_t01.py --dev` | Exit 0 dan `PASS T01 development Docker acceptance`. Vite aktif, tujuh service sehat, isolasi dan persistensi lulus, volume uji dibersihkan. | | PENDING MANUAL VERIFICATION | |
| T01 | T01-M06 | React dan TypeScript | Mulai [stack dev](deployment.md#mode-development). Buka URL web yang dicetak. Ubah sementara satu teks yang terlihat di `frontend/src/main.tsx`, simpan lalu Undo dan simpan. | Teks berubah lalu kembali di browser tanpa rebuild image atau refresh manual. | | PENDING MANUAL VERIFICATION | |
| T01 | T01-M07 | Kompilasi otomatis Go | Di stack dev yang sama, tambahkan komentar sementara pada `services/internal/health/health.go`, simpan dan periksa log dev. Undo dan simpan lagi. | API, Broker, gateway dan runner masing-masing mencetak `rebuilt and started` dan kembali healthy. | | PENDING MANUAL VERIFICATION | |
| T01 | T01-M08 | Reload Python | Tambahkan komentar sementara pada `worker/service.py` lalu simpan. Periksa log dev, Undo dan simpan lagi. | Log `dev: worker started` muncul dengan PID baru. Worker healthy dan tetap hanya terhubung ke Broker. | | PENDING MANUAL VERIFICATION | |

Setelah M06–M08, periksa `git diff --check` dan `git status --short` agar tidak ada edit uji tertinggal. [Hentikan stack dev](deployment.md#mode-development) tanpa menghapus volume.

## T02 · Kontrak dan migrasi

Gunakan checkout bersih dengan Docker Desktop Linux containers. Catat SHA, versi Docker dan exit code. Gunakan project uji terpisah dan data sintetis. Hentikan bila hasil aktual berbeda.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T02 | T02-M01 | Kontrak dalam image worker | Dari root repo jalankan `docker build -f docker/python.Dockerfile --target worker -t nusa-t02-contract-test .` lalu `docker run --rm --network none --entrypoint python nusa-t02-contract-test -c "from worker.contracts import validate, generated; validate('Version','1.0'); print(generated.Case.__name__)"` | Exit 0 dan Case tercetak tanpa mount, jaringan atau kredensial. | | PENDING MANUAL VERIFICATION | |
| T02 | T02-M02 | Migrasi 0006 dan readiness dalam stack Docker | Dari checkout yang sama jalankan `py -3.12 scripts/check_t01.py` pada Windows atau `python3 scripts/check_t01.py` pada Linux. | Job migrasi selesai, API siap pada 0006, marker bertahan sesudah restart, project uji dibersihkan dan muncul PASS T01 Docker acceptance dengan exit 0. | | PENDING MANUAL VERIFICATION | |

## T03 · Volume dan tracing

Catat SHA dan versi Docker. Gunakan checkout bersih, Docker Linux containers dan port kosong. Skrip memakai project sementara dengan data sintetis dan membersihkannya sesudah pengujian.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T03 | T03-M01 | Volume bukti privat dan trace pada image default | Jalankan `python scripts/check_t01.py` dari root repo. Periksa keluaran awal serta setelah stop/up dan down/up. | Exit 0. Tiga kali muncul PASS T03 private volume and local trace. Hanya API memasang volume bukti dan berhasil menulis sebagai non-root. Trace worker sampai di Broker, gateway dan runner. | | PENDING MANUAL VERIFICATION | |
| T03 | T03-M02 | Isolasi bukti dan trace pada overlay development | Jalankan `python scripts/check_t01.py --dev` dari root repo. Periksa keluaran setelah kedua siklus restart. | Exit 0. Tiga kali muncul PASS T03 private volume and local trace. Bind mount dev tidak menutupi volume privat atau memutus propagasi trace. | | PENDING MANUAL VERIFICATION | |

## T04 · API dalam Compose

Catat SHA dan versi Docker. Jalankan dari checkout bersih tanpa grant produksi pada port kosong.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T04 | T04-M01 | Sesi lokal, idempotensi dan pembatalan setelah restart container API | Jalankan `python scripts/init_env.py` lalu `python services/internal/api/docker_smoke.py`. Pakai daemon lokal dan project acak yang dibuat skrip. | Exit 0 dan PASS T04 Docker. Sesi lama ditolak setelah restart, replay mengembalikan ID yang sama, status STOPPING terbaca dan volume uji dibersihkan. | | PENDING MANUAL VERIFICATION | |

## T05 · Proxy web

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T05 | T05-M01 | Nginx dan SSE pada image web | Dari checkout bersih dengan Docker Desktop Linux containers dan port host kosong, jalankan `python scripts/init_env.py` lalu `python services/internal/api/docker_smoke.py --web`. | Exit 0 dan PASS T05 Docker web. Login, daftar run, task kosong dan frame SSE terbaca lewat Nginx. Restart API menolak sesi lama, replay mempertahankan ID dan cancel menghasilkan STOPPING. Volume uji dibersihkan. | | PENDING MANUAL VERIFICATION | |

## T06 · Subscription Gateway

Catat SHA aktual checkout yang diuji. Jangan masukkan secret. Jalankan M01 dengan fake CLI sebelum live; M02 hanya dengan izin terpisah setelah semua gate otomatis lulus. Bukti otomatis T06: PR #17 merged ke `develop` pada 13 Desember 2026, 10:21 WIB (`b08e0f7ff16b03ba0a95752b7a24c46a86ccd3a5`). [CI 49059559217](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49059559217) SUCCESS pada head `3adaa70fd9414c428a9282a18858c96d62f1df63`, dengan checkout merge PR `64b27ea` terhadap base `f41e04c12d750717ad26de67d49ec8d564b94061`. GitHub compare head → merge commit: 0 file berbeda; merge commit merupakan ancestor develop. M01 telah lulus di runner CI Linux, bukan di laptop owner; M02 belum dijalankan. Kedua entri di bawah tetap pending dengan actual result kosong.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T06 | T06-M01 | Image gateway dan isolasi worker | Jalankan `python scripts/check_t06.py` dan `python scripts/check_t01.py` dari checkout bersih, daemon Docker lokal. Periksa hasil isolation worker dan probe port 1589. | Fake CLI bekerja dalam satu gateway; worker tidak mendapat credential atau direct provider access; child cleanup terbukti; tidak ada fallback key. | | PENDING MANUAL VERIFICATION | |
| T06 | T06-M02 | Official Codex login dan inference | Hanya setelah izin live terpisah: ikuti [setup live T06](subscription-gateway.md#setup-live-t06-izin-terpisah), verifikasi egress resmi, owner login sendiri; kirim satu smoke job non-sensitif dari Broker tepercaya dengan token service dan model yang diizinkan, cek structured output. | Login resmi dan entitlement terverifikasi, satu job selesai dengan output valid; tidak ada kredensial dalam response/log/worker. | | PENDING MANUAL VERIFICATION | |

## T07 · Quota Control

Kandidat implementasi dan acceptance pada SHA 57143a7f9921d748c2d0a8dcdcb2e9285d0bed23. Catat SHA final checkout yang benar-benar diuji. Pemeriksaan lingkungan laptop ini tambahan atas CI wajib, bukan pengganti gate otomatis.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T07 | T07-M01 | Isolasi kuota dan persistensi pada Docker Desktop lokal | Dari checkout bersih jalankan `git rev-parse HEAD`, `docker version`, lalu `python scripts/check_t06.py`. Gunakan daemon lokal dan data sintetis saja. | Exit 0, PASS T07 PostgreSQL dan PASS T06/T07 Docker acceptance; gateway tidak memiliki akses DB, kuota bertahan setelah restart, outage ditolak tanpa dispatch baru, resource sementara dibersihkan. | | PENDING MANUAL VERIFICATION | |

## T08 · Policy Engine

Tidak ada uji manual khusus T08 yang wajib ditunda: evaluator murni Go, tanpa service, Docker atau login baru. Seluruh acceptance policy dan regression wajib otomatis; tidak ada actual result manual yang dapat dianggap PASS. Checklist task sebelumnya tetap berlaku. Lihat [penerimaan T08](testing.md#penerimaan-t08).


## T09 · Identity dan Registry

Source kandidat sebelum final review: `5713c272d9e538165d8ab65760af539c487c176e`. Catat SHA checkout final saat diuji, bukan menganggap source SHA ini bukti PASS. Automated acceptance IAM di runner Linux tetap wajib; pengulangan khusus lingkungan Docker Desktop owner tidak menggantikan CI.

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T09 | T09-M01 | Upgrade dan isolasi IAM pada Docker lokal | Dari checkout develop bersih setelah gate, catat `git rev-parse HEAD` dan `docker version`, jalankan `python scripts/check_t09.py`. Jangan memakai data atau credential nyata. | Exit 0, PASS T09 0008 upgrade, isolated PostgreSQL IAM acceptance and restart; unknown/cross-scope dan credential lama ditolak, tidak ada secret atau efek bisnis, fixture dibersihkan. | | PENDING MANUAL VERIFICATION | |

## T10 · Runtime Broker

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T10 | T10-M01 | Penerimaan Broker pada Docker Desktop owner | Dari checkout bersih, catat `git rev-parse HEAD` dan `docker version`, jalankan `python scripts/check_t10.py`. | Migrasi berhasil. HOLD bertahan setelah restart, nol efek sebelum approval, satu pesanan dan satu receipt sesudahnya. Tes race, penolakan dan isolasi scope lulus. | | PENDING MANUAL VERIFICATION | |

## Cara mencatat hasil

- Setiap agent menambahkan tes manual milik task-nya dalam PR terkait. Baca versi terbaru sebelum mengedit. Cari ID dan skenario yang sama. Perbarui baris yang ada, pertahankan ID, hasil sebelumnya dan catatan task lain. Untuk skenario baru, gunakan ID berikutnya dalam format `Txx-Mnn`.
- Biarkan **Actual result** kosong sampai diuji. Setelah pengujian, catat SHA, waktu, versi lingkungan, hasil yang teramati dan exit code atau bukti yang sudah disamarkan. Jangan menyimpan token, isi `.env` atau data pribadi. Gunakan `PASS` atau `FAIL` sesuai hasil. Jika skrip berhenti lebih awal, jangan meluluskan langkah yang belum tercapai.
- Gunakan `PENDING MANUAL VERIFICATION` hanya untuk pemeriksaan yang menunggu daemon Docker lokal atau interaksi pengujian owner. Kegagalan, masalah keamanan, kontrak yang tidak kompatibel atau implementasi yang kurang menghentikan kelanjutan task. Laporkan penyebab dan perbarui hasil setelah perbaikan diuji.
- Sampai T05, pekerjaan lanjutan boleh dimulai setelah PR dependency masuk ke `develop`, tes otomatis lulus dan kontrak tersedia serta kompatibel. Seluruh persetujuan dan review tetap wajib. Verifikasi yang ditunda tetap terbuka sampai ada bukti. Rilis ke `main` menunggu seluruh verifikasi wajib lulus.

## T11 · Sandbox offline

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T11 | T11-M01 | Sandbox pada Docker Desktop pemilik | Pada checkout bersih catat SHA, jalankan `py -3.13 scripts/check_t10.py`. | Kedua domain selesai melalui Broker, penolakan grant dan batas guest lulus, workspace uji dibersihkan. |  | PENDING MANUAL VERIFICATION |  |

## T12 · Worker pada perangkat pemilik

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T12 | T12-M01 | Restart checkpoint pada volume worker lokal | Pada checkout bersih jalankan tes CLI di [panduan pengujian](testing.md) lalu catat SHA. | Pemanggilan kedua mengembalikan event yang sama tanpa memanggil planner atau tool lagi. | | PENDING MANUAL VERIFICATION | |

## T13 · Handoff pada Docker Desktop

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T13 | T13-M01 | Handoff dan ACK dari identitas berbeda | Jalankan `py -3.13 scripts/check_t10.py` pada checkout bersih dan catat SHA. | TestCommunication lulus dengan tepat satu pesan, satu ACK dan jumlah task tetap satu. | | PENDING MANUAL VERIFICATION | |

## T14 · Quality dan controlled release

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T14 | T14-M01 | Rilis artefak simulasi pada Docker Desktop | Jalankan `py -3.13 scripts/check_t10.py` pada checkout bersih dan catat SHA. | Reviewer independen menolak checksum yang salah. Rilis dari verdict sah memiliki satu receipt dan konten sama dengan artefak asli. | | PENDING MANUAL VERIFICATION | |

## T15 · Watchdog dan recovery

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T15 | T15-M01 | Supervisor pada Docker Desktop pemilik | Pada checkout bersih jalankan `py -3.13 scripts/check_t10.py`. | Watchdog menghentikan CLI palsu untuk stall, cancel, deadline dan revocation. Setelah restart tidak muncul receipt baru atau dispatch ulang. | | PENDING MANUAL VERIFICATION | |

## T16 · KB dan restore lokal

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T16 | T16-M01 | Retrieval, deletion dan restore pada Docker Desktop | Jalankan `py -3.12 scripts/check_t16.py` pada checkout bersih dengan Docker Desktop dan catat SHA. | Model diperiksa checksum-nya, hasil versi aktif cocok sesudah restore, hasil terhapus dan scope lain tetap tidak muncul. | | PENDING MANUAL VERIFICATION | |

## T17 · Owner review

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T17 | T17-M01 | Owner review | On a disposable project follow the T17 procedure in docs/testing.md and record the revision. | The owner sees the evidence and evaluates the proposal before deciding whether to promote or roll back. | | PENDING MANUAL VERIFICATION | |
| T18 | T18-M01 | Pemisahan evaluator | Pada deployment lokal baca konfigurasi volume evaluator dan worker, lalu jalankan smoke case coding dan bargaining dari docs/testing.md. | Worker hanya memperoleh data yang diotorisasi. Evidence memuat revisi, run dan hasil native atau INVALID. | | PENDING MANUAL VERIFICATION | |

## T19 · Simulasi retail

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T19 | T19-M01 | CRM lokal | Jalankan smoke retail di Docker Desktop sesuai docs/testing.md. Catat SHA dan cocokkan receipt dan saldo cart. | Produk ditambahkan sekali dan cart pelanggan lain tetap sama. | | PENDING MANUAL VERIFICATION | |

## T20 · Workspace lokal

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T20 | T20-M01 | Pemisahan volume operator | Periksa mount workspace pada deployment lokal sesuai docs/testing.md. | Volume worker tidak memuat rubric atau verifier, dan hanya evaluator dapat membaca data acuan. | | PENDING MANUAL VERIFICATION | |

## T24 · Penerimaan pemilik

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T24 | T24-M01 | Penerimaan release candidate | Dari checkout bersih kandidat, ikuti runbook T24 di deployment.md. Periksa evidence pembelian, isolasi worker, restore, rollback dan seluruh baris checklist sebelumnya. Catat hasil dan SHA. | Pembelian simulasi hanya berjalan setelah approval, satu receipt dapat diaudit dan evidence hasil restore cocok. Owner memutuskan release setelah seluruh required gate terpenuhi. | | PENDING MANUAL VERIFICATION | |

## T25 · Worker offline

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T25 | T25-M01 | Docker Desktop dan persetujuan lokal | Dari profil T25 di deployment.md, kirim kasus pengadaan, hentikan Worker saat HOLD, setujui dari sesi approver dan mulai kembali Worker. Periksa receipt dan artefak. | Tepat satu order simulasi dan receipt; workspace menampilkan read-back 20 kursi hitam dengan USD 800. | | PENDING MANUAL VERIFICATION | |

## T28 · Pemeriksa plan lokal Rust

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T28 | T28-M01 | CLI lokal Windows | Dari rust/ di PowerShell, jalankan dua perintah cargo run pada bagian T28 panduan pengembangan. Cek $LASTEXITCODE setelah masing-masing. | Join: valid tasks=3 dan exit 0. Cycle: cycle dan exit 1. Isi task tidak dicetak. | | PENDING MANUAL VERIFICATION | |

## T29 · Cloud · Profil VM offline

| Task ID | ID uji | Fitur | Command atau langkah pengujian | Expected result | Actual result | Status | Tested revision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T29 | T29-M01 | CLI PowerShell | Dari rust/components/cloud-preflight, jalankan dua contoh PowerShell di README komponen. | Profil GCP valid: exit 0. Bind API publik: exit 1, tanpa nilai input. | | PENDING MANUAL VERIFICATION | |
