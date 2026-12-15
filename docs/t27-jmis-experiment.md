# T27 · Harness eksperimen JMIS (spec v0.3)

T27 menguji apakah worker economy yang diverifikasi lalu dieskalasi saat ditolak dapat
mendekati reliability worker premium dengan biaya lebih kecil. Cabang T27 mengganti isi aktif repo dengan harness riset di root. Tidak ada container atau GitHub Actions wajib.
Kode produk lama, KB, embedding, Codex CLI, sandbox, merge queue, dan empat benchmark lama dikeluarkan
dari tree T27; riwayatnya tetap ada pada [revisi T26](https://github.com/Adhikaxx88/Nusa-AI-Organization/tree/c9fa6897d879396a2fbdeacbaf3c51f2536f2ef5).

| Bagian spec | Implementasi di PR | Status aktual |
| --- | --- | --- |
| §3–4: dependency, gate, retry | [Engine](../harness/engine.py): enam setup, verifikasi 2/3, kuota gate menurut exposure, simulasi exception dengan biaya H. | Diuji offline. Definisi k dan redo masih keputusan pilot. |
| §5: task dan checks | [Validator](../harness/validate.py) dan [W04](../task_set/W04/workflow.yaml). | Hanya rekonstruksi fixture W04; paket author W01–W05 belum ada. Validator tidak menggantikan review manusia atau tes propagasi. |
| §6, §10: model/runtime | [Adapter](../harness/openrouter.py) memakai OpenRouter untuk tiga role, pin host dan matikan fallback. [LangGraph](../harness/engine.py) menjadi entry point CLI offline dengan SQLite checkpointer. | Stack Python/uv dikunci. Kontrak adapter diuji via mock HTTP; provider asli belum diuji. CLI menolak live sampai hard cap USD 100 siap. |
| §7: evidence/scoring | [SQLite journal](../harness/journal.py), ekspor JSONL, [scorer](../harness/scorer.py) terpisah. | Offline: replay tidak memanggil agent lagi, pending tidak di-retry otomatis. Respons lengkap yang berhasil bisa disimpan sebagai transcript privat. Pencatatan biaya saat respons tidak lengkap, verifier study, dan analisis penyebaran lengkap belum ada. |
| §8–9, §11: penelitian | Belum ada pilot live, confirmatory dataset, analisis preregistered R atau simulasi H4 terkalibrasi. | Belum 1:1 dengan seluruh spec. Jangan laporkan skor riset dari fixture. |

## Jalankan smoke test

Ikuti [runbook](../README.md). Fixture W04 menguji approve USD 1.617,
kesalahan receipt S3 yang menyebabkan hold, serta perbedaan hasil pada enam setup.
Gate dependent memilih S1/S2, sehingga defect S3 sengaja tidak dinilai panel di setup itu.

## Keputusan sebelum pilot

1. Apakah k ialah batas total atau per tier? Kode saat ini memilih **total per step**.
2. Apa yang diulang setelah Gate end menolak? Kode saat ini memilih **step pertama yang
   ditandai dan turunannya**, dengan sisa attempt, tanpa panel kedua.
3. Model, host, reasoning, dan hard cap mana yang benar-benar tersedia? Jangan mulai
   run berbayar sebelum kontrak dan batas biaya diverifikasi.

[Checklist manual T27](manual-verification.md#t27--eksperimen-jmis).
