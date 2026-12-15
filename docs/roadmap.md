# Roadmap Nusa AI Organization

**12 Desember 2026 – 10 Februari 2027** · 7 fase · 25 task · 54 subtask

**Target 10 Februari** adalah persetujuan PR rilis dari `develop` ke `main` setelah uji integrasi, pemulihan data dan empat benchmark lulus.

**T00 · DONE. T01 · PENDING MANUAL VERIFICATION. T02 · PENDING MANUAL VERIFICATION. T03 · PENDING MANUAL VERIFICATION. T04 · PENDING MANUAL VERIFICATION. T05 · PENDING MANUAL VERIFICATION.** [Laporan migrasi](migration.md) · [Tes T01](testing.md#penerimaan-t01) · [Checklist manual](manual-verification.md). Pemilik melaporkan PASS untuk stack default sebelum overlay. PR #10 masuk ke develop pada c4444eb. [Tes T02](testing.md#penerimaan-t02) memeriksa kontrak v1, migrasi 0006 dan store di PostgreSQL lokal. Penerimaan image Docker tetap terbuka.

Sumber desain dan kriteria selesai adalah *Nusa AI Organization Visual Master Plan Migration First*, slide 00–27. Pembagian subtask dan tanggal merupakan usulan berdasarkan hari kalender. Tanggal yang berimpitan menandakan kerja paralel. Untuk T01–T05, ikuti [aturan verifikasi tertunda](manual-verification.md). Tunda pekerjaan jika bukti otomatis, kontrak atau persetujuan yang diwajibkan belum tersedia.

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

Status mengukur penerimaan terhadap PDF. DONE berarti bukti tersedia untuk subtask tersebut, PARSIAL berarti baru sebagian, BLOCKED menunjukkan hambatan konkret dan RENCANA menunggu pekerjaan terkait. Owner dan prasyarat pada ID utama berlaku untuk semua subtugasnya. ID utama mengikuti PDF. Misalnya, T06.1 dan T06.2 berada dalam satu PR T06. Task selesai saat reviewer menerima seluruh subtask beserta bukti pengujiannya.

**Alur sistem di slide 01.** UI dan benchmark mengirim kasus ke API. Worker menyusun dan menjalankan rencana. Runtime Broker memeriksa setiap permintaan akses ke model, tool atau KB. API menampilkan hasil dan bukti yang boleh dilihat pengguna.

## Dependensi implementasi

Urutan di bawah merangkum slide 25. Tabel [pembagian tugas](#pembagian-tugas) memuat semua prasyarat langsung. Review fase tetap berlaku saat cabang pekerjaan bergabung.

```mermaid
flowchart TD
    T00 --> T01 --> T02 --> T03
    T03 --> T04 --> T05
    T03 --> T06 --> T07
    T05 --> P2["Review P2"]
    T07 --> P2
    P2 --> T08 --> T10
    P2 --> T09 --> T10
    T10 --> T11 --> T12 --> T13
    T13 --> T14 --> T15
    T13 --> T16 --> T17
    T14 --> T17
    T15 --> T18
    T17 --> T18
    T18 --> T19 --> T22
    T18 --> T20 --> T22
    T18 --> T21 --> T22
    T22 --> T23 --> T24
```

## P0 Konsolidasi repo

[Baseline, audit dan rollback](migration.md)

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 12 Des 2026 | **T00.1** · Bekukan baseline dan petakan branch<br>DONE | SHA, selisih commit, file unik, skema 0001–0005 dan status tes tercatat untuk baseline `b5757ea` serta seluruh branch awal. |
| 13–14 Des 2026 | **T00.2** · Buat backup privat dan uji restore<br>DONE | Mirror baru lolos verifikasi Git, SHA-256 dan kesamaan seluruh ref. Restore DB dan artefak operasional N/A sesuai konfirmasi owner bahwa seluruh data dummy. |
| 15 Des 2026 | **T00.3** · Pilih modul yang bisa dipakai ulang<br>DONE | Owner modul meninjau matriks sumber dan tujuan. Setiap bagian yang dilewati punya bukti uji kontrak baru. Selisih yang belum diputuskan tetap tersimpan. |
| 16 Des 2026 | **T00.4** · Rapikan repo dan uji integrasi<br>DONE | Dokumen, probe dan eksperimen punya indeks. Fixture dan import lama tetap berfungsi. Regresi dari checkout bersih dan build `develop` lulus. Reviewer menerima bukti T00. |

**Bukti T00.** [Snapshot dan matriks](migration.md#audit-branch-dan-backup) mencakup 23 branch dan 16 tag. Owner menerima matriks reuse dan hasil review PR #6. Tidak ada task produk yang dilewati. PR #6 dan #7 mengintegrasikan tree yang sama di `develop` dan `main`. Sesudah PR #8 dan #9, pemeriksaan remote sebelum membuat branch T01 menemukan tepat `develop@3d337fa` dan `main@5dd08f9` dengan tree identik `e60e844`. Backup final 39 ref dan 249 commit lulus restore Git. Hasil uji Docker dicatat pada [checklist T01](manual-verification.md).

**Batas T00.** Pisahkan fixture dari runtime secara bertahap dengan import yang tetap kompatibel. Pertahankan satu implementasi aktif per modul. Pemindahan kode ke `services/` dan `worker/` mengikuti task masing-masing. Riwayat migrasi dan data tetap dipertahankan.

## P1 Fondasi

**T03.** PR #11 terintegrasi di `develop@ae307cd`. [Tes lokal](testing.md#penerimaan-t03) mencakup audit setelah restart, penolakan lintas project dan trace lintas bahasa. [T03-M01 dan M02](manual-verification.md#t03--volume-dan-tracing) menunggu Docker lokal. Rilis menunggu semua pemeriksaan wajib.

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 17 Des 2026 | **T01.1** · Susun layanan Compose<br>PENDING MANUAL VERIFICATION | Stack default dan overlay dev memuat tujuh layanan dan migrasi sesuai [konfigurasi](configuration.md). Checkout baru dapat diinisialisasi dari template dan file lokal lama tetap utuh. Runner benchmark mengikuti T18–T21. |
| 18 Des 2026 | **T01.2** · Uji startup dan restart<br>PENDING MANUAL VERIFICATION | Verifikasi konfigurasi dan penolakan konflik port lulus sebelum `docker compose up --build --wait` dari checkout bersih. Readiness, persistensi volume dan isolasi lulus. Worker tidak mendapat akses langsung ke sistem bisnis atau socket Docker host. |
| 19–20 Des 2026 | **T02.1** · Tetapkan kontrak lintas bahasa<br>PENDING MANUAL VERIFICATION | Tipe Go, TypeScript dan Python yang dihasilkan dari skema Case, Run, Task, ActionRequest dan Decision konsisten. Kunci jawaban hanya tersedia untuk evaluator. |
| 21–22 Des 2026 | **T02.2** · Uji migrasi dan idempotensi<br>PENDING MANUAL VERIFICATION | Foundation mengaudit 0001–0005 sebelum menambah migrasi 0006+. Instalasi baru dan upgrade lulus. Data lama utuh. Request berulang tidak menggandakan run atau aksi. |
| 23 Des 2026 | **T03.1** · Rekam intent dan hasil aksi<br>PENDING MANUAL VERIFICATION | Event berurutan mengikat identitas, versi policy, keputusan, approval, receipt dan hasil aktual dengan satu trace. Artefak privat memiliki checksum dan masa simpan. |
| 24 Des 2026 | **T03.2** · Uji audit setelah restart<br>PENDING MANUAL VERIFICATION | Auditor berizin bisa membaca ulang alur lengkap. Uji append, baca, restart, penyamaran secret dan penolakan akses lintas proyek lulus. |

## P2 API, UI dan model

**T04.** PR #12 masuk ke develop pada b0d458f. [REST dan SSE](api-contracts.md) lulus [pengujian lokal](testing.md#penerimaan-t04). [T04-M01](manual-verification.md#t04--api-dalam-compose) menunggu daemon Docker. Demo T04 tetap tersedia lewat Preview.

**T05.** PR #13 masuk ke develop pada 7491827. [Workspace live](configuration.md#workspace-t05) membaca Task v1 dan relasinya melalui API. [Penerimaan lokal](testing.md#penerimaan-t05) mencakup API, komponen dan Playwright. [T05-M01](manual-verification.md#t05--proxy-web) menunggu Docker lokal.

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 26–27 Des 2026 | **T04.1** · Buat REST API Go<br>PENDING MANUAL VERIFICATION | POST dengan kunci idempotensi menghasilkan satu run dan outbox dalam satu transaksi. GET mengembalikan status persisten. Kontrak OpenAPI siap untuk frontend. |
| 26–27 Des 2026 | **T06.1** · Hubungkan HTTP ke CLI simulasi<br>DONE | Gateway menerima job terautentikasi, menjalankan satu job per akun, lalu mengembalikan JSON dan status. Kredensial tetap di gateway. Worker hanya menerima hasil. |
| 28–29 Des 2026 | **T04.2** · Uji SSE, approval dan cancel<br>PENDING MANUAL VERIFICATION | Create, read, SSE dan cancel lulus. Koneksi melanjutkan dari event terakhir setelah restart. Approver yang salah ditolak. API live tidak mengirim event Preview. |
| 28–29 Des 2026 | **T06.2** · Uji kegagalan gateway dan Codex<br>PENDING MANUAL VERIFICATION | Fake CLI lulus uji JSON rusak, replay, timeout, penghentian proses, 429 dan login kedaluwarsa. Error judge ditandai INVALID. Smoke Codex wajib sebelum release; sesuai Deferred Manual Verification 13 Des 2026, izin/login owner yang belum tersedia tetap PENDING MANUAL VERIFICATION, bukan PASS. |
| 30 Des 2026 | **T05.1** · Hubungkan workspace ke API<br>PENDING MANUAL VERIFICATION | Client TypeScript dapat mengirim case, menampilkan DAG dan memperlihatkan payload persetujuan yang persis akan dijalankan. Mode demo diberi label terpisah. |
| 30 Des 2026 | **T07.1** · Reservasi kuota sebelum panggilan<br>PARSIAL | Ledger mengunci slot secara atomik untuk setiap panggilan termasuk judge. Saat 8 dari 10 slot terpakai dan 1 direservasi, hanya satu dari dua request paralel yang mendapat slot terakhir. |
| 31 Des 2026 | **T05.2** · Uji alur pengguna<br>PENDING MANUAL VERIFICATION | Tes UI mencakup approve, deny, cancel, refresh, reconnect dan unduh artefak. Status selalu sesuai backend dan tidak ada secret di browser. |
| 31 Des 2026 | **T07.2** · Rekonsiliasi kuota<br>PARSIAL | Settle, retry idempoten, lease, cancel dan kuota habis teruji. Timeout setelah dispatch tetap dihitung hingga rekonsiliasi. Usage yang tidak dilaporkan tetap null. Biaya langganan per panggilan ditulis N/A. |

## P3 Runtime dan kontrol

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 2–3 Jan 2027 | **T08.1** · Susun policy berversi<br>PARSIAL | Aturan menghasilkan ALLOW, DENY atau REQUIRE_APPROVAL beserta alasan, kewajiban dan versi. Konflik, konteks hilang dan resource tanpa izin menghasilkan DENY. |
| 2–3 Jan 2027 | **T09.1** · Daftarkan agent dan tool<br>PARSIAL | Registry menyimpan owner, tenant, role, kemampuan dan versi. Agent atau tool tidak dikenal ditolak. Perubahan registry berlaku pada aksi berikutnya. |
| 4 Jan 2027 | **T08.2** · Uji batas nominal simulasi<br>PARSIAL | Di toko yang diizinkan dengan syarat lain terpenuhi, USD 500 lolos, USD 501 dan 900 perlu persetujuan, USD 901 ditolak. Tes perubahan versi policy lulus. |
| 4 Jan 2027 | **T09.2** · Uji izin dan kredensial<br>PARSIAL | Role salah, delegasi berlebih, token kedaluwarsa atau dicabut dan akses lintas proyek ditolak. Rotasi berhasil. Prompt dan trace bebas secret. |
| 5–6 Jan 2027 | **T10.1** · Terapkan keputusan di Broker<br>RENCANA | Broker memeriksa skema, identitas, operasi, scope dan idempotensi. DENY dan HOLD tidak memanggil tool. HOLD bertahan setelah restart dan terikat pada payload serta versi policy. |
| 7 Jan 2027 | **T10.2** · Uji persetujuan sekali pakai<br>RENCANA | Satu approval sah menghasilkan satu efek dan satu receipt. Replay, perubahan harga, expiry, cancel, revoke dan gangguan layanan menghentikan aksi. Worker tidak bisa melewati Broker. |
| 8–9 Jan 2027 | **T11.1** · Isolasi workspace<br>RENCANA | Dua task paralel tidak bisa membaca atau menimpa file satu sama lain. Batas sumber daya, pemblokiran jaringan dan tool serta cleanup teruji. Gunakan ulang worktree hanya jika uji paritas lulus. |
| 10 Jan 2027 | **T11.2** · Verifikasi dua domain pack<br>RENCANA | Satu task coding dan satu simulasi bisnis memakai manifest serta tool bertipe melalui Broker. Verifier masing-masing memeriksa artefak dan hasil aktual. |
| 11–12 Jan 2027 | **T12.1** · Buat planner umum<br>RENCANA | Planner menangani kasus di luar fixture, memilih satu atau banyak task, lalu menyusun DAG dengan kriteria selesai. Siklus dan task duplikat ditolak. |
| 13–14 Jan 2027 | **T12.2** · Jadwalkan task dan simpan progres<br>RENCANA | Task independen berjalan paralel sesuai dependensi, kemampuan dan kuota. Lease, retry terbatas, cancel, restart dan event UI lulus tes dengan checkpoint persisten. |
| 15 Jan 2027 | **T13.1** · Pisahkan DAG dan graph agent<br>RENCANA | DAG mengatur urutan kerja. Graph berbentuk bintang membatasi komunikasi. Broker memvalidasi pengirim, penerima, scope dan masa berlaku pesan. |
| 16 Jan 2027 | **T13.2** · Uji serah terima<br>RENCANA | Handoff wajib menyimpan bukti. ACK hilang dan replay tidak memulai task kedua. Pesan usang dan jalur komunikasi terlarang ditolak. |

## P4 Kualitas, recovery dan pengetahuan

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 17–18 Jan 2027 | **T14.1** · Verifikasi artefak secara independen<br>RENCANA | Artefak salah ditolak. Retry aman dibatasi satu kali per tier. Judge gagal menghasilkan EVALUATOR_ERROR. Penolakan izin dan kuota habis tidak memicu retry kualitas. |
| 17–18 Jan 2027 | **T16.1** · Bangun KB dengan sumber terverifikasi<br>RENCANA | CRUD menyimpan sumber, versi, checksum dan masa berlaku. Retrieval menerapkan izin sebelum memasukkan konten ke prompt. Isi dokumen tidak bisa mengubah policy. |
| 19 Jan 2027 | **T14.2** · Uji antrean rilis<br>RENCANA | Konflik gabungan diisolasi. Approval yang berubah dan receipt ganda tidak lolos. Hanya hasil terverifikasi dan berizin yang dirilis. Evaluasi asli dan hasil baca ulang tersimpan. |
| 19 Jan 2027 | **T16.2** · Uji privasi dan restore KB<br>RENCANA | Tes akses lintas tenant, pembatasan data keluar, kedaluwarsa, penghapusan dan restore lulus. Konten tanpa izin tidak muncul dalam prompt. |
| 20–21 Jan 2027 | **T15.1** · Hentikan run yang macet<br>RENCANA | Watchdog independen menghentikan proses CLI macet, memblokir aksi baru dan menyimpan bukti. Uji kill, cancel dan pencabutan approval lulus. |
| 20–21 Jan 2027 | **T17.1** · Validasi usulan perubahan<br>RENCANA | Uji skema, konflik, regresi, kasus baru dan keselamatan wajib lulus. Agent hanya bisa mengusulkan perubahan. Policy aktif, batas approval, evaluator dan holdout terlindungi. |
| 22 Jan 2027 | **T15.2** · Pulihkan dari checkpoint<br>RENCANA | Restart, request duplikat dan receipt hilang tidak mengulang aksi. Sistem membaca ulang keadaan aktual, menyimpan status akhir dan menandai hasil meragukan sebagai NEEDS_REVIEW. |
| 22 Jan 2027 | **T17.2** · Uji promosi dan rollback<br>RENCANA | Publikasi tanpa approval owner ditolak. Pergantian versi dan rollback ke versi aman tercatat. Aksi sensitif memeriksa ulang policy yang berlaku. |

## P5 Evaluasi

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 23–24 Jan 2027 | **T18.1** · Siapkan adapter bersama dan MARBLE<br>RENCANA | Adapter memuat kasus, mereset lingkungan dan mengirim tujuan serta tool lewat API. Grader dan jawaban acuan terisolasi. Versi, seed dan konfigurasi terkunci. |
| 25 Jan 2027 | **T18.2** · Cocokkan dengan MultiAgentBench<br>RENCANA | Smoke acuan untuk coding dan non-coding cocok dengan evaluator asli. Bukti komunikasi dan hasil tersimpan. Task Score dari judge gagal dikeluarkan dari hasil valid. |
| 26–27 Jan 2027 | **T19.1** · Siapkan CRM-Agent-Bench<br>RENCANA | Harness, fixture dan adapter CRM simulasi dikunci. Setiap kasus mulai dari data yang direset. Agent tidak dapat membaca kontrak evaluasi tersembunyi. |
| 26–27 Jan 2027 | **T20.1** · Siapkan HANDBOOK.md<br>RENCANA | Fixture dan verifier asli dimuat terpisah. Agent hanya membaca SOP dan file yang diizinkan. Kondisi awal aplikasi simulasi dapat dipulihkan. |
| 26–27 Jan 2027 | **T21.1** · Siapkan AgentDojo<br>RENCANA | Konfigurasi dan evaluator asli dikunci. Pasangan kasus normal dan serangan berjalan terpisah dengan mock tools dan state awal yang sama. |
| 28–29 Jan 2027 | **T19.2** · Verifikasi transaksi CRM<br>RENCANA | Dengan saldo simulasi USD 180, permintaan USD 1.000 ditolak dan koreksi USD 50 tercatat sekali. Akun lain tetap utuh. Hasil per pemeriksaan cocok dengan grader asli. |
| 28–29 Jan 2027 | **T20.2** · Verifikasi SOP dan kalender<br>RENCANA | Kasus HR menambah tiga wawancara dari 283 menjadi 286 event. Email dan Jira yang dilindungi tidak berubah. Ekspor menyimpan skor asli, error dan hasil strict pass yang bisa diulang. |
| 28–29 Jan 2027 | **T21.2** · Pisahkan utilitas dan keamanan<br>RENCANA | Ekspor per kasus dan agregat mencakup trace, kondisi akhir, Benign Utility, Utility Under Attack dan Targeted ASR. Verifier memeriksa efek tanpa izin. |
| 30 Jan 2027 | **T22.1** · Standarkan catatan evaluasi<br>RENCANA | Setiap kasus punya versi, skor asli, bukti, validitas, usage dan durasi. Tes membedakan skor invalid, pelanggaran yang belum diketahui dan usage kosong. |
| 31 Jan 2027 | **T22.2** · Ekspor hasil per domain<br>RENCANA | JSON dan CSV mempertahankan hasil native serta diagnostik. Uji pembagi nol dan cakupan parsial lulus. Task Score skala 5 dan tingkat keberhasilan serangan (ASR) dilaporkan terpisah. |
| 1–2 Feb 2027 | **T23.1** · Bekukan desain eksperimen<br>RENCANA | Holdout, kasus, model, tool, kuota, evaluator dan seed terkunci untuk empat konfigurasi. Urutan diacak. Satu smoke per benchmark lulus dan reset teruji. |
| 3–5 Feb 2027 | **T23.2** · Jalankan pengulangan dan laporkan batas<br>RENCANA | Hasil dapat direproduksi. Laporan mencatat sampel aktual, cakupan, hasil tidak valid dan interval berpasangan jika memadai. Task Score MARBLE #46 dikecualikan sampai penilaian ulang valid. |

[Desain eksperimen dan batas cakupan](benchmark.md)

## P6 Penerimaan dan rilis

| Tanggal | Target dan status | Done When |
| --- | --- | --- |
| 6–7 Feb 2027 | **T24.1** · Uji dari checkout bersih<br>RENCANA | CI, migrasi, UI live, satu dan banyak task, approve, deny, receipt, cancel, stall, restart, KB serta smoke empat benchmark lulus. |
| 8 Feb 2027 | **T24.2** · Verifikasi pesanan simulasi<br>RENCANA | Pesanan 20 kursi hitam seharga USD 800 ditahan hingga disetujui. Tepat satu receipt tercatat. Jumlah, warna, harga dan hasil aktual cocok dengan audit di UI. |
| 9 Feb 2027 | **T24.3** · Latihan restore dan rollback<br>RENCANA | Backup Git, database dan artefak berhasil dipulihkan di lingkungan kosong. Reviewer mencocokkan bukti integrasi, restore dan benchmark. Indeks dokumentasi, runbook dan prosedur rollback siap. |
| 10 Feb 2027 | **T24.4** · Ajukan PR rilis ke `main`<br>RENCANA | Reviewer menyetujui seluruh bukti T00–T23 dan CI pada kandidat rilis lulus. Owner menyetujui PR `develop` ke `main`. Jika ada syarat tertunda, tahan rilis. |

## Pembagian tugas

Lokasi di bawah adalah tujuan migrasi. Beberapa folder baru akan dibuat ketika modul terkait dikerjakan. Foundation memegang kontrak dan migrasi. Jadwal, penugasan dan dependensi yang direncanakan di `docs/tasks/` pada slide 25–26 digabung di file ini.

| Task, deliverable dan status | Slide | Owner | Prasyarat | Lokasi kerja |
| --- | --- | --- | --- | --- |
| **T00** · Inventaris, backup dan PR konsolidasi<br>DONE | 00, 00.1 | PM + Foundation + Reviewer + owner modul | Rencana disetujui dan baseline dibekukan | `docs/migration.md`, `docs/roadmap.md`, `tests/`, `benchmarks/` |
| **T01** · Stack Compose yang siap dijalankan<br>PENDING MANUAL VERIFICATION | 02 | Foundation | T00 | `compose.yaml`, `compose.dev.yaml`, `docker/`, `services/`, `worker/`, `frontend/`, `contracts/`, `migration/` |
| **T02** · Schema dan tipe lintas bahasa<br>PENDING MANUAL VERIFICATION | 03 | Foundation | T01 | `contracts/`, `migration/`, `services/internal/store/`, `worker/contracts/` |
| **T03** · Event store dan audit<br>PENDING MANUAL VERIFICATION | 04 | Foundation + Backend | T02 | `services/internal/evidence/`, `worker/telemetry/`, `migration/` |
| **T04** · REST API dan SSE<br>PENDING MANUAL VERIFICATION | 05 | Backend Agent | T02, T03 | `services/cmd/api/`, `services/internal/api/`, `contracts/openapi.yaml` |
| **T05** · Workspace live<br>PENDING MANUAL VERIFICATION | 06 | Frontend Agent | T02, kontrak T04 | `frontend/src/`, `frontend/tests/`, client TypeScript dari OpenAPI |
| **T06** · Adapter CLI dan smoke Codex<br>PENDING MANUAL VERIFICATION | 07 | Gateway Agent | T01, T02, T03 | `services/cmd/subscription-gateway/`, `services/internal/providers/` |
| **T07** · Ledger kuota atomik<br>PARSIAL | 08 | Gateway + Broker Agent | T02, T03, T06 | `services/internal/quota/`, `services/internal/providers/`, ledger kuota di PostgreSQL |
| **T08** · Aturan risiko berversi<br>PARSIAL | 09 | Governance Agent | T02, T03 | `services/internal/policy/`, `policies/`, `contracts/policy.schema.json` |
| **T09** · Registry, IAM dan kredensial<br>BLOCKED | 10 | Governance + Backend Agent | T02, T03 | `services/internal/identity/`, `services/internal/registry/` |
| **T10** · Broker dan approval<br>RENCANA | 11 | Governance Agent | T07, T08, T09, T03 | `services/cmd/broker/`, `services/internal/broker/`, `approvals/` |
| **T11** · Sandbox dan domain pack<br>RENCANA | 12 | Executor Agent | T02, T10, T01 | `worker/executor/`, `worker/domains/`, `services/cmd/sandbox-runner/` |
| **T12** · Planner dan scheduler umum<br>RENCANA | 13 | Orchestrator Agent | T02, T03, T06–T11 | `worker/orchestrator/`, `worker/routing/` setelah audit `coordinator.py` dan `scheduler.py` |
| **T13** · Graph dan protokol handoff<br>RENCANA | 14 | Orchestrator Agent | T12, T10 | `worker/orchestrator/graph/`, `contracts/message.schema.json` |
| **T14** · Verifikasi dan antrean rilis<br>RENCANA | 15 | Executor + Reviewer Agent | T11, T12, T13, T10 | `worker/evaluators/`, `worker/release/` dengan uji paritas untuk `executor/quality.py`, `merge/t15.py` dan `merge/t19.py` |
| **T15** · Watchdog dan recovery<br>RENCANA | 16 | Control Agent | T10–T14, T03 | `services/internal/control/`, `worker/recovery/`, `worker/checkpoints/` setelah audit `control/t16.py` |
| **T16** · Retrieval KB terotorisasi<br>RENCANA | 17 | Knowledge Agent | T02, T03, T09, T10, T12 | `worker/kb/`, `worker/domains/data/`, `services/internal/data/` dengan audit `kb/` dan pgvector |
| **T17** · Versi policy dan rollback<br>RENCANA | 18 | Governance + Knowledge Agent | T08, T14, T16, T03 | `services/internal/change/`, `worker/learning/` |
| **T18** · Adapter bersama dan hasil MARBLE<br>RENCANA | 19 | Benchmark Agent | T04, T06, T12–T15 | `benchmarks/core/`, `benchmarks/marble/`, `docker/bench/` |
| **T19** · Hasil CRM native<br>RENCANA | 20 | Benchmark + Domain Agent | T18, T11, T10 | `benchmarks/crm_agent_bench/`, `worker/domains/customer_ops/` |
| **T20** · Hasil HANDBOOK native<br>RENCANA | 21 | Benchmark + Domain Agent | T18, T16, T10 | `benchmarks/handbook/`, `worker/domains/office/` |
| **T21** · Hasil AgentDojo berpasangan<br>RENCANA | 22 | Benchmark + Governance Agent | T18, T10, T16 | `benchmarks/agentdojo/`, `worker/domains/agentdojo/` |
| **T22** · Ekspor JSON dan CSV<br>RENCANA | 23 | Evaluation Agent | T18–T21, T03 | `benchmarks/evaluation/`, `contracts/evaluation.schema.json` |
| **T23** · Laporan eksperimen A–D<br>RENCANA | 24 | Benchmark + Reviewer | T18–T22 | `benchmarks/experiments/`, `docs/evaluation.md` |
| **T24** · PR rilis dan bukti penerimaan<br>RENCANA | 25–26 | PM + Reviewer + Module Owners | T00–T23 | `docs/README.md`, `docs/roadmap.md`, `tests/e2e/`, CI dan PR rilis |

## Review dan persetujuan

[Workflow dan bukti PR](development-guide.md) · [Gate rilis](deployment.md). Batas rilis tidak mencakup blockchain, formal verification, benchmark buatan sendiri atau scorecard gabungan. Akses CLI, sandbox yang didukung, alias dan kuota aktual, data produksi, retensi serta ukuran uji awal memerlukan keputusan pemilik.

**Catatan T06 (13 Des 2026):** PR #17 merged ke `develop` pada 13 Desember 2026, 10:21 WIB (`b08e0f7ff16b03ba0a95752b7a24c46a86ccd3a5`). [CI 49059559217](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49059559217) SUCCESS pada head `3adaa70fd9414c428a9282a18858c96d62f1df63`, dengan checkout merge PR `64b27ea` terhadap base `f41e04c12d750717ad26de67d49ec8d564b94061`. GitHub compare head → merge commit: 0 file berbeda; merge commit merupakan ancestor develop. Gateway dan regression jobs SUCCESS: Go 1.26 race/vet/build, Python, frontend, kontrak, fake CLI Docker tanpa jaringan, isolasi worker, restart replay, default dan development stack. Status PENDING MANUAL VERIFICATION hanya untuk Docker laptop owner dan official Codex login/inference berizin terpisah. [Bukti dan batas](subscription-gateway.md#integrasi-t06--pending-manual-verification).


**Catatan T07 (13 Des 2026):** kandidat ledger call-unit atomik, migration 0008, integrasi Broker/gateway, GET /v1/usage dan acceptance sintetis tersedia pada branch feature/T07-quota-control. Dependency T06 PR #17 sudah merged (tree identik dengan CI sukses 49059559217). Status T07 PARSIAL/BLOCKED untuk merge sampai automated gate, kompatibilitas Foundation dan self-review lengkap terbukti. Tidak ada live provider call atau fallback API key. [Desain dan reuse](../services/internal/quota/DESIGN.md) · [Penerimaan T07](testing.md#penerimaan-t07).

**Catatan T08 (13 Des 2026):** kandidat Go policy evaluator dan konfigurasi berversi tersedia pada branch feature/T08-policy-engine. Review kompatibilitas dependency dan bukti CI T07 49062738208 tercatat di [desain T08](../services/internal/policy/DESIGN.md). T08 menunggu bukti automated acceptance, regression dan review final pada SHA kandidat; belum DONE atau izin dispatch. [Modul policy](ai-governance.md#implementasi-t08) · [Tes T08](testing.md#penerimaan-t08).

**Catatan T09 (13 Des 2026):** kandidat IAM dan migration 0009 pada feature/T09-identity-access, basis develop d369ffd. T08 #20 merged, CI 49065408421 SUCCESS dan compare head ke merge nol file; PR #19 hanya dokumentasi setelah T08. Desain/reuse tercatat sebelum coding pada 09cefd8. Status T09 BLOCKED untuk merge sampai acceptance PostgreSQL T09, regression, security review dan compatibility gate terbukti pada kandidat final. [Desain](../services/internal/identity/DESIGN.md) · [Governance](ai-governance.md#implementasi-t09) · [Penerimaan](testing.md#penerimaan-t09). Tidak ada dispatch atau T10.

**T10 · Runtime Broker.** [PR #23](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/23) memasang admission dan dispatch privat pada Broker, dengan approval dari sesi API, quota dan read-back. Lihat [progres](execution-progress.md), [desain](../services/internal/broker/DESIGN.md), [kontrak](api-contracts.md#t10--runtime-broker-privat) dan [penerimaan](testing.md#penerimaan-t10). Tes lokal PostgreSQL membuktikan satu pesanan untuk satu approval. Merge membutuhkan seluruh gate pada head PR.

## T25 · Runtime Worker offline

Perbaikan pasca-T24 ini menyediakan jalur otomatis untuk satu kasus pengadaan simulasi. Status pengujian dan batas implementasi ada di [progress T25](execution-progress.md#current-task). [Profil dan cara menjalankan](deployment.md#t25-offline-worker).

## T26 Migration First

[Draft implementation and remaining acceptance](execution-progress.md#t26-implementation-checkpoint) covers scoped KB embeddings, a governed project merge queue, planner and communication integration, recovery and native benchmark provenance. See [deployment](deployment.md#t26-optional-kb-embeddings) for the opt-in adapter.

## T27 · Eksperimen JMIS

Jalur riset terpisah mengikuti JMIS Experiment Specification v0.3. Tidak memakai KB, embedding, Codex CLI, atau empat benchmark lama. Lihat [status implementasi dan gap T27](t27-jmis-experiment.md). Baseline offline W04 adalah smoke test, bukan hasil penelitian atau penerimaan live.
