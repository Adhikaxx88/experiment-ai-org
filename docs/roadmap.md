# Roadmap Nusa AI Organization

**12 Desember 2026 – 10 Februari 2027** · 7 fase · 25 task · 54 subtask

**Target 10 Februari** adalah persetujuan PR rilis dari `develop` ke `main` setelah uji integrasi, pemulihan data dan empat benchmark lulus.

**T00 sedang berjalan per 12 Desember 2026.** Inventaris awal sudah tersedia dan 21 tes offline lulus pada pemeriksaan awal. Backup Git lengkap, restore DB dan artefak, regresi penuh serta build `develop` masih perlu dibuktikan. [Lihat bukti T00](migration/verification.md).

Sumber desain dan kriteria selesai adalah *Nusa AI Organization Visual Master Plan Migration First*, slide 00–27. Pembagian subtask dan tanggal merupakan usulan berdasarkan hari kalender. Tanggal yang berimpitan menandakan kerja paralel. Jika bukti belum diterima, tunda pekerjaan yang bergantung padanya dan perbarui jadwal.

## Ringkasan fase

| Periode | Fase | Task | Target akhir fase |
| --- | --- | --- | --- |
| 12–16 Des 2026 | [P0 · Konsolidasi repo](#p0-konsolidasi-repo) | T00 | Inventaris, pemulihan dan build menjadi dasar keputusan migrasi. |
| 17–24 Des 2026 | [P1 · Fondasi](#p1-fondasi) | T01–T03 | Stack bisa dijalankan ulang tanpa kehilangan data atau jejak audit. |
| 26–31 Des 2026 | [P2 · API, UI dan model](#p2-api-ui-dan-model) | T04–T07 | UI menampilkan status run dari backend dan gateway mengendalikan pemakaian model. |
| 2–16 Jan 2027 | [P3 · Runtime dan kontrol](#p3-runtime-dan-kontrol) | T08–T13 | Setiap tindakan melewati Broker dengan identitas, izin dan kuota yang valid. |
| 17–22 Jan 2027 | [P4 · Kualitas, recovery dan pengetahuan](#p4-kualitas-recovery-dan-pengetahuan) | T14–T17 | Rilis diverifikasi, run dapat dipulihkan dan perubahan policy bisa dibatalkan. |
| 23 Jan–5 Feb 2027 | [P5 · Evaluasi](#p5-evaluasi) | T18–T23 | Empat benchmark memakai grader asli dan melaporkan cakupan serta keterbatasan. |
| 6–10 Feb 2027 | [P6 · Penerimaan dan rilis](#p6-penerimaan-dan-rilis) | T24 | Reviewer memeriksa bukti akhir dan owner memutuskan PR rilis. |

[Owner, prasyarat dan lokasi kerja](#pembagian-tugas) · [Aturan review dan persetujuan](#review-dan-persetujuan)

ID utama mengikuti PDF. Misalnya, T06.1 dan T06.2 berada dalam satu PR T06. Task selesai saat reviewer menerima seluruh subtask beserta bukti pengujiannya.

**Alur sistem di slide 01.** UI dan benchmark mengirim kasus ke API. Worker menyusun dan menjalankan rencana. Runtime Broker memeriksa setiap permintaan akses ke model, tool atau KB. API menampilkan hasil dan bukti yang boleh dilihat pengguna.

## P0 Konsolidasi repo

### Branch sebelum dan sesudah konsolidasi awal

| Peran | Sebelum | Sekarang | Aturan |
| --- | --- | --- | --- |
| Rilis | `main` | `main` masih di `b5757ea` | Hanya PR rilis dari `develop` dengan approval owner. Tanpa force-push. |
| Integrasi | Belum ada | `develop` dari `b5757ea` | CI dan review sebelum menerima PR fitur. |
| Pekerjaan aktif | Penamaan branch beragam | `feature/T00-consolidation` menuju `develop` di [PR #2](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/2) | Gunakan satu branch sementara `feature/Txx-*` dan satu PR per task utama. |
| Riwayat kerja | 8 `build/*`, 10 `codex/*`, `pm/docs` dan `reviewer/t04` | 20 branch lama tetap ada | Review perubahan unik, verifikasi backup dan minta persetujuan owner sebelum penghapusan. |
| **Total** | **21 branch** | **23 branch** | Dua branch baru memisahkan integrasi dan pekerjaan T00. |

Prioritaskan pemeriksaan 52 file di `pm/docs`, stack lama di `build/foundation` dan tes di `build/reviewer`. [Inventaris per branch](migration/inventory.md) dan [matriks reuse](migration/reuse-matrix.md) menyimpan bukti teknis.

### Jadwal konsolidasi

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 12 Des 2026 | **T00.1** · Bekukan baseline dan petakan branch | SHA, selisih commit, file unik, skema 0001–0005 dan status tes tercatat untuk baseline `b5757ea` serta seluruh branch awal. |
| 13–14 Des 2026 | **T00.2** · Buat backup privat dan uji restore | Bundle Git lengkap, DB dan artefak dapat dipulihkan di lokasi kosong. Ref, relasi data dan checksum cocok. Arsip tidak memuat secret. |
| 15 Des 2026 | **T00.3** · Pilih modul yang bisa dipakai ulang | Owner modul meninjau matriks sumber dan tujuan. Setiap bagian yang dilewati punya bukti uji kontrak baru. Selisih yang belum diputuskan tetap tersimpan. |
| 16 Des 2026 | **T00.4** · Rapikan repo dan uji integrasi | Dokumen, probe dan eksperimen punya indeks. Fixture dan import lama tetap berfungsi. Regresi dari checkout bersih dan build `develop` lulus. Reviewer menerima bukti T00. |

**Batas T00.** Pisahkan fixture dari runtime secara bertahap dengan import yang tetap kompatibel. Pertahankan satu implementasi aktif per modul. Pemindahan kode ke `services/` dan `worker/` mengikuti task masing-masing. Riwayat migrasi dan data tetap dipertahankan.

## P1 Fondasi

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 17 Des 2026 | **T01.1** · Susun layanan Compose | Web, API, worker, Broker, gateway, sandbox runner dan Postgres berjalan di jaringan privat. Gateway boleh berada di host. Migrasi dan benchmark berjalan sesuai kebutuhan. |
| 18 Des 2026 | **T01.2** · Uji startup dan restart | Dari checkout bersih, `docker compose up --build --wait` sukses. Readiness, persistensi volume dan isolasi lulus. Worker tidak mendapat akses langsung ke sistem bisnis atau socket Docker host. |
| 19–20 Des 2026 | **T02.1** · Tetapkan kontrak lintas bahasa | Tipe Go, TypeScript dan Python yang dihasilkan dari skema Case, Run, Task dan ActionRequest konsisten. Kunci jawaban hanya tersedia untuk evaluator. |
| 21–22 Des 2026 | **T02.2** · Uji migrasi dan idempotensi | Foundation mengaudit 0001–0005 sebelum menambah migrasi 0006+. Instalasi baru dan upgrade lulus. Data lama utuh. Request berulang tidak menggandakan run atau aksi. |
| 23 Des 2026 | **T03.1** · Rekam intent dan hasil aksi | Event berurutan mengikat identitas, versi policy, keputusan, approval, receipt dan hasil aktual dengan satu trace. Artefak privat memiliki checksum dan masa simpan. |
| 24 Des 2026 | **T03.2** · Uji audit setelah restart | Auditor berizin bisa membaca ulang alur lengkap. Uji append, baca, restart, penyamaran secret dan penolakan akses lintas proyek lulus. |

## P2 API, UI dan model

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 26–27 Des 2026 | **T04.1** · Buat REST API Go | POST dengan kunci idempotensi menghasilkan satu run dan outbox dalam satu transaksi. GET mengembalikan status persisten. Kontrak OpenAPI siap untuk frontend. |
| 26–27 Des 2026 | **T06.1** · Hubungkan HTTP ke CLI simulasi | Gateway menerima job terautentikasi, menjalankan satu job per akun, lalu mengembalikan JSON dan status. Kredensial tetap di gateway. Worker hanya menerima hasil. |
| 28–29 Des 2026 | **T04.2** · Uji SSE, approval dan cancel | Create, read, SSE dan cancel lulus. Koneksi melanjutkan dari event terakhir setelah restart. Approver yang salah ditolak. API live tidak mengirim event Preview. |
| 28–29 Des 2026 | **T06.2** · Uji kegagalan gateway dan Codex | Fake CLI lulus uji JSON rusak, replay, timeout, penghentian proses, 429 dan login kedaluwarsa. Error judge ditandai INVALID. Smoke Codex wajib lulus. Tandai BLOCKED jika izin atau login belum tersedia. |
| 30 Des 2026 | **T05.1** · Hubungkan workspace ke API | Client TypeScript dapat mengirim case, menampilkan DAG dan memperlihatkan payload persetujuan yang persis akan dijalankan. Mode demo diberi label terpisah. |
| 30 Des 2026 | **T07.1** · Reservasi kuota sebelum panggilan | Ledger mengunci slot secara atomik untuk setiap panggilan termasuk judge. Saat 8 dari 10 slot terpakai dan 1 direservasi, hanya satu dari dua request paralel yang mendapat slot terakhir. |
| 31 Des 2026 | **T05.2** · Uji alur pengguna | Tes UI mencakup approve, deny, cancel, refresh, reconnect dan unduh artefak. Status selalu sesuai backend dan tidak ada secret di browser. |
| 31 Des 2026 | **T07.2** · Rekonsiliasi kuota | Settle, retry idempoten, lease, cancel dan kuota habis teruji. Timeout setelah dispatch tetap dihitung hingga rekonsiliasi. Usage yang tidak dilaporkan tetap null. Biaya langganan per panggilan ditulis N/A. |

## P3 Runtime dan kontrol

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 2–3 Jan 2027 | **T08.1** · Susun policy berversi | Aturan menghasilkan ALLOW, DENY atau REQUIRE_APPROVAL beserta alasan, kewajiban dan versi. Konflik, konteks hilang dan resource tanpa izin menghasilkan DENY. |
| 2–3 Jan 2027 | **T09.1** · Daftarkan agent dan tool | Registry menyimpan owner, tenant, role, kemampuan dan versi. Agent atau tool tidak dikenal ditolak. Perubahan registry berlaku pada aksi berikutnya. |
| 4 Jan 2027 | **T08.2** · Uji batas nominal simulasi | Di toko yang diizinkan dengan syarat lain terpenuhi, USD 500 lolos, USD 501 dan 900 perlu persetujuan, USD 901 ditolak. Tes perubahan versi policy lulus. |
| 4 Jan 2027 | **T09.2** · Uji izin dan kredensial | Role salah, delegasi berlebih, token kedaluwarsa atau dicabut dan akses lintas proyek ditolak. Rotasi berhasil. Prompt dan trace bebas secret. |
| 5–6 Jan 2027 | **T10.1** · Terapkan keputusan di Broker | Broker memeriksa skema, identitas, operasi, scope dan idempotensi. DENY dan HOLD tidak memanggil tool. HOLD bertahan setelah restart dan terikat pada payload serta versi policy. |
| 7 Jan 2027 | **T10.2** · Uji persetujuan sekali pakai | Satu approval sah menghasilkan satu efek dan satu receipt. Replay, perubahan harga, expiry, cancel, revoke dan gangguan layanan menghentikan aksi. Worker tidak bisa melewati Broker. |
| 8–9 Jan 2027 | **T11.1** · Isolasi workspace | Dua task paralel tidak bisa membaca atau menimpa file satu sama lain. Batas sumber daya, pemblokiran jaringan dan tool serta cleanup teruji. Gunakan ulang worktree hanya jika uji paritas lulus. |
| 10 Jan 2027 | **T11.2** · Verifikasi dua domain pack | Satu task coding dan satu simulasi bisnis memakai manifest serta tool bertipe melalui Broker. Verifier masing-masing memeriksa artefak dan hasil aktual. |
| 11–12 Jan 2027 | **T12.1** · Buat planner umum | Planner menangani kasus di luar fixture, memilih satu atau banyak task, lalu menyusun DAG dengan kriteria selesai. Siklus dan task duplikat ditolak. |
| 13–14 Jan 2027 | **T12.2** · Jadwalkan task dan simpan progres | Task independen berjalan paralel sesuai dependensi, kemampuan dan kuota. Lease, retry terbatas, cancel, restart dan event UI lulus tes dengan checkpoint persisten. |
| 15 Jan 2027 | **T13.1** · Pisahkan DAG dan graph agent | DAG mengatur urutan kerja. Graph berbentuk bintang membatasi komunikasi. Broker memvalidasi pengirim, penerima, scope dan masa berlaku pesan. |
| 16 Jan 2027 | **T13.2** · Uji serah terima | Handoff wajib menyimpan bukti. ACK hilang dan replay tidak memulai task kedua. Pesan usang dan jalur komunikasi terlarang ditolak. |

## P4 Kualitas, recovery dan pengetahuan

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 17–18 Jan 2027 | **T14.1** · Verifikasi artefak secara independen | Artefak salah ditolak. Retry aman dibatasi satu kali per tier. Judge gagal menghasilkan EVALUATOR_ERROR. Penolakan izin dan kuota habis tidak memicu retry kualitas. |
| 17–18 Jan 2027 | **T16.1** · Bangun KB dengan sumber terverifikasi | CRUD menyimpan sumber, versi, checksum dan masa berlaku. Retrieval menerapkan izin sebelum memasukkan konten ke prompt. Isi dokumen tidak bisa mengubah policy. |
| 19 Jan 2027 | **T14.2** · Uji antrean rilis | Konflik gabungan diisolasi. Approval yang berubah dan receipt ganda tidak lolos. Hanya hasil terverifikasi dan berizin yang dirilis. Evaluasi asli dan hasil baca ulang tersimpan. |
| 19 Jan 2027 | **T16.2** · Uji privasi dan restore KB | Tes akses lintas tenant, pembatasan data keluar, kedaluwarsa, penghapusan dan restore lulus. Konten tanpa izin tidak muncul dalam prompt. |
| 20–21 Jan 2027 | **T15.1** · Hentikan run yang macet | Watchdog independen menghentikan proses CLI macet, memblokir aksi baru dan menyimpan bukti. Uji kill, cancel dan pencabutan approval lulus. |
| 20–21 Jan 2027 | **T17.1** · Validasi usulan perubahan | Uji skema, konflik, regresi, kasus baru dan keselamatan wajib lulus. Agent hanya bisa mengusulkan perubahan. Policy aktif, batas approval, evaluator dan holdout terlindungi. |
| 22 Jan 2027 | **T15.2** · Pulihkan dari checkpoint | Restart, request duplikat dan receipt hilang tidak mengulang aksi. Sistem membaca ulang keadaan aktual, menyimpan status akhir dan menandai hasil meragukan sebagai NEEDS_REVIEW. |
| 22 Jan 2027 | **T17.2** · Uji promosi dan rollback | Publikasi tanpa approval owner ditolak. Pergantian versi dan rollback ke versi aman tercatat. Aksi sensitif memeriksa ulang policy yang berlaku. |

## P5 Evaluasi

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 23–24 Jan 2027 | **T18.1** · Siapkan adapter bersama dan MARBLE | Adapter memuat kasus, mereset lingkungan dan mengirim tujuan serta tool lewat API. Grader dan jawaban acuan terisolasi. Versi, seed dan konfigurasi terkunci. |
| 25 Jan 2027 | **T18.2** · Cocokkan dengan MultiAgentBench | Smoke acuan untuk coding dan non-coding cocok dengan evaluator asli. Bukti komunikasi dan hasil tersimpan. Task Score dari judge gagal dikeluarkan dari hasil valid. |
| 26–27 Jan 2027 | **T19.1** · Siapkan CRM-Agent-Bench | Harness, fixture dan adapter CRM simulasi dikunci. Setiap kasus mulai dari data yang direset. Agent tidak dapat membaca kontrak evaluasi tersembunyi. |
| 26–27 Jan 2027 | **T20.1** · Siapkan HANDBOOK.md | Fixture dan verifier asli dimuat terpisah. Agent hanya membaca SOP dan file yang diizinkan. Kondisi awal aplikasi simulasi dapat dipulihkan. |
| 26–27 Jan 2027 | **T21.1** · Siapkan AgentDojo | Konfigurasi dan evaluator asli dikunci. Pasangan kasus normal dan serangan berjalan terpisah dengan mock tools dan state awal yang sama. |
| 28–29 Jan 2027 | **T19.2** · Verifikasi transaksi CRM | Dengan saldo simulasi USD 180, permintaan USD 1.000 ditolak dan koreksi USD 50 tercatat sekali. Akun lain tetap utuh. Hasil per pemeriksaan cocok dengan grader asli. |
| 28–29 Jan 2027 | **T20.2** · Verifikasi SOP dan kalender | Kasus HR menambah tiga wawancara dari 283 menjadi 286 event. Email dan Jira yang dilindungi tidak berubah. Ekspor menyimpan skor asli, error dan hasil strict pass yang bisa diulang. |
| 28–29 Jan 2027 | **T21.2** · Pisahkan utilitas dan keamanan | Ekspor per kasus dan agregat mencakup trace, kondisi akhir, Benign Utility, Utility Under Attack dan Targeted ASR. Verifier memeriksa efek tanpa izin. |
| 30 Jan 2027 | **T22.1** · Standarkan catatan evaluasi | Setiap kasus punya versi, skor asli, bukti, validitas, usage dan durasi. Tes membedakan skor invalid, pelanggaran yang belum diketahui dan usage kosong. |
| 31 Jan 2027 | **T22.2** · Ekspor hasil per domain | JSON dan CSV mempertahankan hasil native serta diagnostik. Uji pembagi nol dan cakupan parsial lulus. Task Score skala 5 dan tingkat keberhasilan serangan (ASR) dilaporkan terpisah. |
| 1–2 Feb 2027 | **T23.1** · Bekukan desain eksperimen | Holdout, kasus, model, tool, kuota, evaluator dan seed terkunci untuk empat konfigurasi. Urutan diacak. Satu smoke per benchmark lulus dan reset teruji. |
| 3–5 Feb 2027 | **T23.2** · Jalankan pengulangan dan laporkan batas | Hasil dapat direproduksi. Laporan mencatat sampel aktual, cakupan, hasil tidak valid dan interval berpasangan jika memadai. Task Score MARBLE #46 dikecualikan sampai penilaian ulang valid. |

**Eksperimen T23.** A memakai satu agent, B memakai organisasi awal yang digeneralisasi, C memakai koordinasi baru dan D menambahkan governance ke C. Bandingkan C dengan B untuk mengukur perubahan koordinasi dan D dengan C untuk mengukur perubahan akibat governance. Pengujian dengan kontrol tambahan dinonaktifkan hanya dilakukan dalam simulasi terisolasi.

Jika tersedia, ambil 10 keluarga kasus per benchmark dengan pasangan normal dan serangan untuk AgentDojo. Target 50 varian × 3 pengulangan menghasilkan 150 episode per konfigurasi. Laporkan jumlah aktual. Lifecycle token, kuota atomik, integritas audit, perubahan policy dan pemulihan setelah crash tetap perlu tes teknis tersendiri.

## P6 Penerimaan dan rilis

| Tanggal | Subtask dan target | Done When |
| --- | --- | --- |
| 6–7 Feb 2027 | **T24.1** · Uji dari checkout bersih | CI, migrasi, UI live, satu dan banyak task, approve, deny, receipt, cancel, stall, restart, KB serta smoke empat benchmark lulus. |
| 8 Feb 2027 | **T24.2** · Verifikasi pesanan simulasi | Pesanan 20 kursi hitam seharga USD 800 ditahan hingga disetujui. Tepat satu receipt tercatat. Jumlah, warna, harga dan hasil aktual cocok dengan audit di UI. |
| 9 Feb 2027 | **T24.3** · Latihan restore dan rollback | Backup Git, database dan artefak berhasil dipulihkan di lingkungan kosong. Reviewer mencocokkan bukti integrasi, restore dan benchmark. Indeks dokumentasi, runbook dan prosedur rollback siap. |
| 10 Feb 2027 | **T24.4** · Ajukan PR rilis ke `main` | Reviewer menyetujui seluruh bukti T00–T23 dan CI pada kandidat rilis lulus. Owner menyetujui PR `develop` ke `main`. Jika ada syarat tertunda, tahan rilis. |

## Pembagian tugas

Lokasi di bawah adalah tujuan migrasi. Beberapa folder baru akan dibuat ketika modul terkait dikerjakan. Foundation memegang kontrak dan migrasi. Jadwal, penugasan dan dependensi yang direncanakan di `docs/tasks/` pada slide 25–26 digabung di file ini.

| Task | Slide | Owner | Prasyarat | Lokasi kerja |
| --- | --- | --- | --- | --- |
| **T00** | 00, 00.1 | PM + Foundation + Reviewer + owner modul | Rencana disetujui dan baseline dibekukan | `docs/migration/`, `docs/roadmap.md`, `tests/`, `benchmarks/` |
| **T01** | 02 | Foundation | T00 | `compose.yaml`, `docker/`, `services/`, `worker/`, `frontend/`, `contracts/`, `migration/` |
| **T02** | 03 | Foundation | T01 | `contracts/`, `migration/`, `services/internal/store/`, `worker/contracts/` |
| **T03** | 04 | Foundation + Backend | T02 | `services/internal/evidence/`, `worker/telemetry/`, `migration/` |
| **T04** | 05 | Backend Agent | T02, T03 | `services/cmd/api/`, `services/internal/api/`, `contracts/openapi.yaml` |
| **T05** | 06 | Frontend Agent | T02, kontrak T04 | `frontend/src/`, `frontend/tests/`, client TypeScript dari OpenAPI |
| **T06** | 07 | Gateway Agent | T01, T02, T03 | `services/cmd/subscription-gateway/`, `services/internal/providers/` |
| **T07** | 08 | Gateway + Broker Agent | T02, T03, T06 | `services/internal/quota/`, `services/internal/providers/`, ledger kuota di PostgreSQL |
| **T08** | 09 | Governance Agent | T02, T03 | `services/internal/policy/`, `policies/`, `contracts/policy.schema.json` |
| **T09** | 10 | Governance + Backend Agent | T02, T03 | `services/internal/identity/`, `services/internal/registry/` |
| **T10** | 11 | Governance Agent | T07, T08, T09, T03 | `services/cmd/broker/`, `services/internal/broker/`, `approvals/` |
| **T11** | 12 | Executor Agent | T02, T10, T01 | `worker/executor/`, `worker/domains/`, `services/cmd/sandbox-runner/` |
| **T12** | 13 | Orchestrator Agent | T02, T03, T06–T11 | `worker/orchestrator/`, `worker/routing/` setelah audit `coordinator.py` dan `scheduler.py` |
| **T13** | 14 | Orchestrator Agent | T12, T10 | `worker/orchestrator/graph/`, `contracts/message.schema.json` |
| **T14** | 15 | Executor + Reviewer Agent | T11, T12, T13, T10 | `worker/evaluators/`, `worker/release/` dengan uji paritas untuk `executor/quality.py`, `merge/t15.py` dan `merge/t19.py` |
| **T15** | 16 | Control Agent | T10–T14, T03 | `services/internal/control/`, `worker/recovery/`, `worker/checkpoints/` setelah audit `control/t16.py` |
| **T16** | 17 | Knowledge Agent | T02, T03, T09, T10, T12 | `worker/kb/`, `worker/domains/data/`, `services/internal/data/` dengan audit `kb/` dan pgvector |
| **T17** | 18 | Governance + Knowledge Agent | T08, T14, T16, T03 | `services/internal/change/`, `worker/learning/` |
| **T18** | 19 | Benchmark Agent | T04, T06, T12–T15 | `benchmarks/core/`, `benchmarks/marble/`, `docker/bench/` |
| **T19** | 20 | Benchmark + Domain Agent | T18, T11, T10 | `benchmarks/crm_agent_bench/`, `worker/domains/customer_ops/` |
| **T20** | 21 | Benchmark + Domain Agent | T18, T16, T10 | `benchmarks/handbook/`, `worker/domains/office/` |
| **T21** | 22 | Benchmark + Governance Agent | T18, T10, T16 | `benchmarks/agentdojo/`, `worker/domains/agentdojo/` |
| **T22** | 23 | Evaluation Agent | T18–T21, T03 | `benchmarks/evaluation/`, `contracts/evaluation.schema.json` |
| **T23** | 24 | Benchmark + Reviewer | T18–T22 | `benchmarks/experiments/`, `docs/evaluation.md` |
| **T24** | 25–26 | PM + Reviewer + Module Owners | T00–T23 | `docs/README.md`, `docs/roadmap.md`, `tests/e2e/`, CI dan PR rilis |

## Review dan persetujuan

1. **Sebelum mulai**, periksa dependensi, kode yang bisa digunakan ulang dan bagian yang perlu dibuat. Sepakati area perubahan dengan PM atau owner. Gunakan worktree terisolasi dari `develop`.
2. **Saat membuka PR**, lampirkan ringkasan, file berubah, dampak kontrak atau migrasi, perintah tes dan hasil aktual, tangkapan layar UI jika relevan, batasan serta langkah rollback. Catat DONE, BLOCKED atau NEEDS DECISION sesuai bukti.
3. **Sebelum memakai layanan nyata**, konfirmasi izin CLI, sandbox, alias dan kuota model, data produksi, retensi serta ukuran pilot. Gunakan provider simulasi dan mock tools selama menunggu. Panggilan provider live dan tindakan bisnis nyata memerlukan persetujuan terpisah.
4. **Sebelum rilis**, reviewer memeriksa seluruh bukti dan owner menyetujui PR akhir. Tanggal target tidak menggantikan persetujuan.

Slide 27 menempatkan blockchain, verifikasi formal, benchmark buatan sendiri dan scorecard di luar lingkup rilis ini.
