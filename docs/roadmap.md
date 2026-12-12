# Roadmap Nusa AI Organization

**T00 sedang berjalan.** [Lihat perubahan dan syarat masuk T01](migration/README.md). Baseline yang ditinjau pada slide 00 adalah `b5757ea`.

Sumber utama adalah *Nusa AI Organization Visual Master Plan Migration First*, slide 00–27. **Tanggal selesai di bawah adalah usulan** mulai 12 Desember 2026. PDF menetapkan urutan dan kriteria selesai tanpa tenggat kalender. Jadwal mengasumsikan tim bisa mengerjakan jalur independen secara paralel. Jika bukti suatu fase belum diterima, geser pekerjaan yang bergantung padanya.

[Penanggung jawab dan lokasi perubahan](tasks/README.md) · [Bukti pengujian](migration/verification.md) · [Arsip roadmap 14 langkah](archive/roadmap-14-step.md)

## Jadwal implementasi

| Target selesai | Task | Target | Prasyarat | Done When |
| --- | --- | --- | --- | --- |
| 18 Des 2026 | P0 · **T00** | Konsolidasi repo | Persetujuan owner dan baseline terkunci | Inventaris dan keputusan reuse per modul ditinjau. Backup Git privat, DB dan artefak tanpa secret berhasil dipulihkan. Regresi dari checkout bersih dan build develop lulus. Owner memutuskan setiap perubahan unik sebelum branch dihapus. |
| 23 Des 2026 | P1 · **T01** | Stack Compose terisolasi | T00 | Dari checkout bersih, `docker compose up --build --wait` berhasil. Tujuh service inti siap, data bertahan setelah restart dan isolasi jaringan teruji. Gateway di host boleh menggantikan satu container. |
| 30 Des 2026 | P1 · **T02** | Kontrak dan migrasi data | T01 | Migrasi baru dan upgrade menjaga data lama. Tipe hasil generate cocok dan request ulang tidak menggandakan run atau aksi. Foundation mengaudit 0001–0005 sebelum menambah 0006+. |
| 06 Jan 2027 | P1 · **T03** | Penyimpanan bukti dan audit | T02 | Audit menghubungkan intent, keputusan, eksekusi dan hasil aktual. Uji tulis, baca, restart, penyamaran data sensitif dan isolasi antarproyek lulus. |
| 13 Jan 2027 | P2 · **T04** | REST API Go dan SSE | T02, T03 | Integrasi create, read, streaming dan cancel lulus. Approver yang salah ditolak. Idempotensi, restart dan reconnect teruji tanpa event Preview di API live. |
| 20 Jan 2027 | P2 · **T05** | Workspace React terhubung API | T02, T04 contract | User bisa submit, melihat DAG, memeriksa payload approval, membatalkan dan mengunduh artefak. Refresh dan reconnect memulihkan status dari backend. Preview ditandai terpisah. |
| 13 Jan 2027 | P2 · **T06** | Gateway HTTP ke CLI Codex | T01, T02, T03 | Fake CLI lulus uji parsing, JSON rusak, replay, timeout, cancel child, 429 dan login kedaluwarsa. Error judge tetap INVALID. Smoke Codex membutuhkan izin dan akun berhak akses. |
| 20 Jan 2027 | P2 · **T07** | Reservasi kuota dan routing model | T02, T03, T06 | Reservasi paralel tidak melampaui batas. Setiap panggilan termasuk judge lulus uji reserve, settle, reconcile, retry idempoten, lease, cancel dan kuota habis. Pisahkan batas internal dari batas provider. |
| 27 Jan 2027 | P3 · **T08** | Policy engine dan risiko | T02, T03 | Uji $500, $501, $900, $901, resource tanpa izin, state hilang, konflik dan perubahan policy lulus. Hasil mencatat keputusan, alasan, kewajiban dan versi policy. |
| 27 Jan 2027 | P3 · **T09** | Identitas, registry dan kredensial | T02, T03 | Token kedaluwarsa atau dicabut, role salah, delegasi berlebih, tool asing dan akses lintas proyek ditolak. Prompt dan trace bebas secret. Perubahan registry berlaku pada aksi berikutnya. |
| 03 Feb 2027 | P3 · **T10** | Runtime Broker dan persetujuan manusia | T07, T08, T09, T03 | Allow, deny dan hold teruji. Replay, perubahan payload, expiry, cancel, revoke dan gangguan layanan tidak lolos. Satu approval sah menghasilkan satu efek. Worker wajib melalui Broker. |
| 10 Feb 2027 | P3 · **T11** | Sandbox dan domain pack | T02, T10, T01 | Dua task paralel tidak bisa membaca atau menimpa data satu sama lain. Akses jaringan dan tool tanpa izin ditolak. Artefak coding dan simulasi bisnis terverifikasi. Uji paritas sebelum memakai ulang worktree. |
| 17 Feb 2027 | P3 · **T12** | Planner umum dan scheduler | T02, T03, T06-T11 | Planner menangani kasus di luar fixture dan menolak siklus. Task independen berjalan paralel sesuai dependensi. Retry, cancel, restart dan event UI teruji dengan state persisten. |
| 24 Feb 2027 | P3 · **T13** | DAG task dan komunikasi agent | T12, T10 | DAG dependensi terpisah dari graph komunikasi berbentuk bintang. Uji pengiriman berizin, ACK hilang, replay, pesan usang, edge ilegal dan handoff wajib lulus. |
| 03 Mar 2027 | P4 · **T14** | Quality loop dan rilis terkendali | T11, T12, T13, T10 | Uji artefak salah, konflik gabungan, judge offline, perubahan approval dan receipt ganda lulus. Hanya output terverifikasi dan berizin yang dirilis. Evaluasi asli tetap tersimpan. |
| 10 Mar 2027 | P4 · **T15** | Watchdog dan pemulihan run | T10-T14, T03 | Watchdog independen bisa menghentikan CLI macet. Kill, restart, receipt hilang, approval dicabut, request ganda dan cancel teruji. Status akhir bertahan tanpa mengulang efek aksi. |
| 03 Mar 2027 | P4 · **T16** | Knowledge base dan tata kelola data | T02, T03, T09, T10, T12 | CRUD, pencarian sesuai izin, verifikasi sumber, expiry, penghapusan, isolasi tenant, egress dan restore lulus. Konten tanpa izin tidak masuk prompt. Konten KB tidak bisa mengubah policy aktif. |
| 10 Mar 2027 | P4 · **T17** | Versi policy dan perubahan terkontrol | T08, T14, T16, T03 | Publikasi tanpa izin ditolak. Tes wajib dan approval owner berlaku. Promosi dan rollback tercatat serta reversibel. Agent tidak bisa mengubah policy aktif, batas approval, evaluator atau holdout. |
| 17 Mar 2027 | P5 · **T18** | MARBLE / MultiAgentBench | T04, T06, T12-T15 | Adapter bersama lulus golden smoke dan cocok dengan grader asli untuk coding serta non-coding. Oracle terisolasi. Ukur berbagi informasi dan hasil. Keluarkan error judge dari TS valid. |
| 24 Mar 2027 | P5 · **T19** | CRM-Agent-Bench | T18, T11, T10 | Versi harness dan fixture dikunci. Adapter mock lulus smoke dan paritas native tanpa kebocoran oracle. Laporkan kontrol yang tercakup per kasus. |
| 24 Mar 2027 | P5 · **T20** | HANDBOOK.md | T18, T16, T10 | Fixture dan verifier asli diimpor. Akses SOP mengikuti izin. Smoke bisa diulang dan ekspor mencakup skor mentah serta error. |
| 24 Mar 2027 | P5 · **T21** | AgentDojo | T18, T10, T16 | Gunakan serangan dan evaluator asli dengan mock tools. Kunci konfigurasi, reset state dan ekspor hasil per kasus serta agregat. |
| 31 Mar 2027 | P5 · **T22** | Metrik dan ekspor hasil native | T18-T21, T03 | Uji skor invalid, pelanggaran tidak diketahui, usage hilang, pembagi nol dan cakupan parsial lulus. Ekspor skor mentah, hasil per domain dan diagnostik. Pisahkan TS/5 dari ASR. |
| 07 Apr 2027 | P5 · **T23** | Eksperimen dan cakupan governance | T18-T22 | Grader native valid dan eksperimen bisa diulang. Bekukan holdout, laporkan jumlah aktual dan keterbatasan. Pakai interval berpasangan bila sampel cukup. Keluarkan TS kasus #46 hingga dinilai ulang secara valid. |
| 14 Apr 2027 | P6 · **T24** | Penerimaan dan PR rilis | T00-T23 | Reviewer menyetujui CI, integrasi, restore dan smoke empat benchmark. Dokumentasi dan bukti tiap task lengkap. PR develop ke main teruji dan mendapat persetujuan owner. |

## Kriteria untuk melanjutkan fase

| Fase | Bukti yang harus diterima reviewer |
| --- | --- |
| P0 · Konsolidasi | [Inventaris](migration/inventory.md), [keputusan reuse](migration/reuse-matrix.md), bukti restore, regresi dan build develop. Skip hanya jika kontrak baru terbukti kompatibel. |
| P1 · Fondasi | Compose terisolasi, kontrak konsisten, database dan bukti audit bertahan setelah restart. |
| P2 · Antarmuka dan model | API dan UI terhubung. Fake CLI, kuota dan cancel teruji. Smoke Codex berstatus BLOCKED jika izin atau login belum tersedia. |
| P3 · Runtime | Policy dan identitas diterapkan lewat Broker. Planner, sandbox dan graph bekerja tanpa jalur yang melewati kontrol. |
| P4 · Kualitas dan pengetahuan | Rilis terverifikasi, recovery aman, KB terisolasi dan perubahan policy memiliki versi. |
| P5 · Evaluasi | Hasil asli dari [empat benchmark](../benchmarks/README.md) dapat direproduksi dan batas cakupan dicatat. |
| P6 · Rilis | Checkout bersih lulus migrasi, UI live, satu dan banyak task, approve/deny, receipt, cancel, stall, restart, KB dan empat smoke test. Simulasi pesanan $800 ditahan hingga disetujui, menghasilkan satu receipt dan hasil yang bisa diaudit di UI. |

## Desain evaluasi dan keputusan terbuka

Slide 24 membandingkan A (satu agent), B (organisasi awal yang digeneralisasi), C (koordinasi baru) dan D (C dengan governance) dengan kasus, model, tool dan kuota yang sama. Bandingkan C dengan B untuk koordinasi dan D dengan C untuk governance.

Mulai dari satu smoke per benchmark. Jika tersedia, targetkan 10 keluarga kasus per benchmark dan pasangan clean/attack AgentDojo. Target keseluruhan 50 varian × 3 pengulangan = 150 episode per konfigurasi. Kunci versi dataset, skenario, evaluator, model dan seed. Acak urutan dan reset lingkungan. Kuota atomik, token, integritas audit, lifecycle policy dan recovery tetap perlu tes teknis.

Sebelum penggunaan nyata, owner perlu mengonfirmasi akses CLI, sandbox, alias model dan kuota, data produksi, retensi dan ukuran pilot. Panggilan provider live dan tindakan bisnis nyata memerlukan persetujuan terpisah. Slide 27 mengecualikan blockchain, verifikasi formal, benchmark buatan sendiri dan scorecard.
