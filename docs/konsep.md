# Nusagent

Nusagent adalah nama produk web. Repo dan folder project bernama `Nusa`.

Dalam desain PDF terbaru, user mengirim dan menghentikan task, mengelola knowledge base (KB), serta membaca hasil melalui frontend web. Container `agent` menyediakan API. CLI dihapus dari desain antarmuka user. Eksekusi task dan **Stop run** di repo masih bekerja dalam mode Preview.

Setiap task menentukan project target saat masuk. Jika target belum jelas, orchestrator bertanya kepada user. Untuk task yang bisa dibagi, orchestrator menyusun rencana dan mendelegasikan bagian-bagiannya ke subagent.

## Mencoba alur di Preview

Di header **Task**, pilih project beserta repo atau biarkan **Choose later**. Kirim instruksi tanpa project untuk membuka pertanyaan **Which project is this for?** Run menunggu sampai user memilih project. Follow-up memakai sesi dan project yang sama. **New session** membuka pilihan project lagi.

Bot SVG di header juga menjadi penanda status kerja. Di **Progress**, bot menunggu, membuka catatan, mengetik di file yang disebutkan, atau membaca hasil tes. Kartu klarifikasi memakai pose bertanya. Result menampilkan jempol saat berhasil, ekspresi sedih saat gagal, dan mata tertutup saat dihentikan. Label teks mengumumkan status ke pembaca layar. Saat reduced motion aktif, tiap pose tetap terlihat tanpa animasi. **Run task** berubah menjadi **Stop run** selama run berjalan.

**Preview outcome** menentukan contoh yang ingin dilihat. Buka **Details** untuk membaca tier, urutan attempt, dan penilaian evaluator masing-masing subagent. Pada contoh retry habis, subagent tes mencoba Medium, mengulang dengan context sebelumnya, lalu melakukan hal yang sama di Large. Pada contoh branch rusak, kedua evaluator lolos tetapi tes gabungan gagal. Kedua contoh menautkan task baru ke run induk melalui **History** dan **Details**. Task yang dilaporkan menunggu orchestrator.

**Result** menampilkan total biaya sampel, rincian per tier, dan status **Shown to you**, **Merged to git**, serta **Saved to KB**. Buka **Knowledge base** untuk mencari dokumen, catatan, prompt, atau output per project. Output menyimpan label **OK** atau **Error** dan tautan ke run asal. Di Preview, user bisa menambah catatan atau membaca file teks dan Markdown dari perangkat. Riwayat dan entri ini tersimpan di browser. Eksekusi agent, merge Git, dan ingest KB di backend masih direncanakan.

## Kapan memakai beberapa agent

Pilih single-agent ketika pekerjaan saling bergantung erat atau perlu mengubah bagian kode yang sama. Pilih multi-agent ketika task bisa dipecah menjadi bagian mandiri yang bisa dikerjakan dan diuji secara terpisah. Dua perbaikan di modul yang berbeda bisa berjalan paralel jika keduanya tidak saling membutuhkan hasil. Orchestrator menerapkan aturan ini saat call planning.

Brief subtask di Step 9 berisi tujuan, scope, tool yang boleh dipakai, format output, kriteria selesai, serta potongan KB yang relevan dari project target. Dalam rancangan ini, scheduler menjalankan subtask saat dependency-nya sudah lolos. Setiap subagent coding bekerja di Git worktree sendiri.

## Siapa yang melakukan apa

| Peran | Tanggung jawab |
| --- | --- |
| Orchestrator | Memilih jalur single-agent atau multi-agent, menyusun brief, mengambil context project, dan menentukan tujuan hasil run. |
| Subagent | Mengerjakan satu brief dan mengembalikan ringkasan hasil beserta perubahan yang bisa diuji. |
| Evaluator | Setiap subagent punya satu evaluator dengan kode yang sama, dipanggil per subtask. Evaluator menilai hasil terhadap kriteria di brief. |
| Merge queue | Menguji branch dalam satu batch sebelum masuk ke `main`. Queue mengeluarkan branch yang rusak dan melaporkannya ke orchestrator sebagai task baru. |

## Kualitas dan biaya

Dalam rancangan Nusagent, LiteLLM memetakan alias `small`, `medium`, dan `large` ke model yang berbeda. Router mempertimbangkan brief dan sisa budget. Kriteria tier masih **TBD**. Di Step 5, kegagalan hanya memicu retry atau eskalasi pada subtask yang gagal. Aturan saat ini adalah 1 retry per tier (2 call per tier). Retry membawa context sebelumnya. Jika retry gagal, naik satu tier. Jika retry di tier `large` gagal, hentikan subtask dan laporkan ke orchestrator sebagai task baru.

Nusagent mengukur kualitas dan biaya dari hasil benchmark. Ukur persentase task yang lolos dan biaya untuk task yang sama dengan pengaturan uji yang konsisten. Gunakan hasil Step 7 untuk menilai routing dan paralelisme serta menyesuaikan [parameter retry per tier](archive/roadmap-14-step.md#parameter-desain).

## Knowledge base dan tujuan hasil

Setiap project dalam desain punya repo Git dan KB sendiri. Sumber KB Step 13 mencakup riwayat prompt dan sesi, dokumen user, input user, serta output agent yang berhasil maupun error. User bisa menambah dan mengedit isi KB lewat frontend.

Di Step 14, frontend selalu menampilkan ringkasan dan biaya run ke user. Jika task lolos, perubahan masuk ke merge queue Step 11 untuk digabung ke repo Git target bersama perubahan dari task sebelumnya. Hasil berhasil dan catatan error masuk ke KB project dengan referensi run serta status. Run berikutnya bisa memakai potongan KB yang relevan sebagai context.

Konsep ini mengikuti PDF *Skenario Gabung Repo Model Routing dengan LangChain Ecosystem.pdf* dan revisi aturan retry Step 5 dari user. Lihat [flow](flow.md) untuk urutan satu run dan [roadmap](archive/roadmap-14-step.md) untuk pembagian step inti dan tahap lanjut.
