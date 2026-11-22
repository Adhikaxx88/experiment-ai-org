# Konsep proyek Nusa

Nusa adalah aplikasi untuk memberi tugas coding ke agent. User menyampaikan tujuan di halaman chat, melihat progres, dan menerima hasil. Untuk tugas yang bisa dibagi, orchestrator membuat rencana dan mendelegasikan bagian-bagiannya ke subagent.

## Kapan memakai beberapa agent

Pakai satu agent ketika pekerjaan saling bergantung erat atau harus menyentuh bagian kode yang sama. Pertimbangkan beberapa agent ketika tugas bisa dipecah menjadi bagian mandiri dan paralelisme memberi manfaat. Misalnya, perbaikan di dua modul bisa jalan bersamaan jika masing-masing bisa dikerjakan dan diuji sendiri.

Orchestrator memberi setiap subagent brief berisi tujuan, scope, tool yang boleh dipakai, format output, dan kriteria selesai. Scheduler menjalankan subtask yang dependency-nya sudah lolos. Setiap subagent coding bekerja di Git worktree sendiri supaya perubahan lokalnya terpisah.

## Siapa yang melakukan apa

| Peran | Tanggung jawab |
| --- | --- |
| Orchestrator | Memilih jalur single-agent atau multi-agent, menyusun rencana, dan memutuskan tindak lanjut dari hasil evaluasi. |
| Subagent | Mengerjakan satu brief dan mengembalikan ringkasan hasil beserta perubahan yang bisa diuji. |
| Evaluator | Memeriksa apakah hasil memenuhi kriteria, lalu mengembalikan temuan jika hasil perlu diperbaiki. |
| Merge queue | Menguji hasil dari beberapa branch sebagai satu batch sebelum masuk ke `main`. |

## Kualitas dan biaya

Dalam rancangan Nusa, LiteLLM memetakan alias `small`, `medium`, dan `large` ke model yang berbeda. Saat memulai subtask, router memilih tier berdasarkan brief dan budget tersisa. Jika hasil gagal dievaluasi, subagent mencoba lagi dengan temuan dari evaluator. Jika jatah retry habis, sistem bisa naik satu tier untuk percobaan berikutnya.

Nusa mengukur kualitas dan biaya dari hasil benchmark. Ukur persentase task yang lolos dan biaya untuk task yang sama dengan pengaturan uji yang konsisten. Gunakan hasilnya untuk menilai kapan routing dan paralelisme efektif.

Konsep ini mengikuti PDF *Multi-Agent Orchestration Konsep End-to-End*. Lihat [flow](flow.md) untuk urutan satu run dan [roadmap](roadmap.md) untuk tahapan implementasi.
