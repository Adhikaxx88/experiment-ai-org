# Panduan dokumentasi Nusa

Baca dari atas untuk memahami stack lokal, fixture, dan spesifikasi yang sudah diperiksa. Nama dokumen lama dipertahankan agar tautan dan riwayat Git tetap bisa diikuti.

Mulai dari [roadmap dan pembagian tugas T00–T24](roadmap.md) serta [konsolidasi T00](migration/README.md). Nomor step lama mengacu pada [arsip 14 langkah](archive/roadmap-14-step.md). [Eksperimen Foundation](archive/SPIKES.md) menyimpan hasil historis.

## Urutan baca

| Dokumen | Isi dan padanan topik |
| --- | --- |
| [konsep.md](konsep.md) | Gambaran produk, batas Preview dan konsep multi-agent. Menempati topik 01-overview. |
| [flow.md](flow.md) | Logika sistem, satu run lokal dari UI ke Git dan KB, serta alur target. Menempati topik 02-system-logic. |
| [arsitektur.md](arsitektur.md) | Service root, topologi fixture dan batas integrasi. Menempati topik 03-architecture. |
| [folder-structure.md](folder-structure.md) | Peta folder kode, dokumen dan ownership. |
| [fitur.md](fitur.md) | Katalog fitur dengan status dan bukti kode. |
| [database.md](database.md) | Schema, DB, KB, repo dan penyimpanan saat restart. Menempati topik 06-data-and-storage. |
| [api-routes.md](api-routes.md) | Route root, route fixture dan kontrak produk yang belum terhubung. |
| [budget-and-control.md](budget-and-control.md) | Key, hold, settlement, retry, limit, Stop dan watchdog. |
| [development-guide.md](development-guide.md) | Cara mengecek kode dan menjalankan fixture lokal. |
| [roadmap.md](roadmap.md) | Jadwal hingga 10 Februari 2027, Done When per subtask, owner, prasyarat dan lokasi kerja. |
| [glosarium.md](glosarium.md) | Istilah Indonesia dan Inggris yang dipakai di dokumentasi. |

## Spesifikasi yang sudah diperiksa

- [T41-a, skema dan startup](../kb/T26-a-schema-spec.md)
- [T27-a, pemulihan run](specs/T27-a-recovery-spec.md)
- [T29-a, kontrak API](specs/T29-a-api-contract.md)

- [T33-a, antrean merge](specs/T33-a-merge-queue-spec.md)
- [T34-a, watchdog](specs/T34-a-watchdog-spec.md)
- [T36-a, planner](specs/T36-a-planner-spec.md)
- [T38-a, backup dan restore](specs/T38-a-backup-restore-spec.md)

Penerimaan spesifikasi menetapkan kontrak. Status implementasi ada di [katalog fitur](fitur.md).

## Legenda status

| Label | Arti |
| --- | --- |
| `implemented` | Perilaku nyata tersedia pada stack atau kode utama, sesuai batas yang disebutkan. |
| `fixture` | Perilaku nyata diuji di lingkungan lokal terbatas dengan repo disposable, provider fake atau input sintetis. |
| `stubbed` | Hasil berasal dari simulasi, data contoh atau respons yang ditentukan sebelumnya. |
| `planned` | Pekerjaan atau keputusan desain tercatat, tetapi belum menjadi perilaku baseline. |
| `missing` | Perilaku yang dibutuhkan tidak ada atau tidak tersambung pada jalur yang disebut. |
| `live-only` | Verifikasi membutuhkan provider, kredensial, tagihan atau pengiriman trace nyata dan memiliki gate tersendiri. |

Bukti uji yang dirujuk menyebutkan kondisi dan revisinya. Dokumentasi ini tidak mengubah gate release, model live atau spend.
