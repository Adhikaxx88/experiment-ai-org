# Panduan Nusa

Mulai dari [README repo](../README.md) untuk menjalankan checkout. **Sumber desain** adalah *Nusa AI Organization Visual Master Plan Migration First*, slide 00–27. Pembagian subtask dan jadwal sampai 10 Februari 2027 adalah rencana pelaksanaan tim.

| Urutan | Bacaan | Pertanyaan yang dijawab |
| --- | --- | --- |
| 1 | [Migrasi](migration.md) dan [roadmap](roadmap.md) | Apa yang berubah, apa yang masih perlu diuji, kapan task diterima? |
| 2 | [Arsitektur](architecture.md) dan [struktur folder](folder-structure.md) | Di mana komponen berjalan dan siapa yang memegang kode? |
| 3 | [Desain sistem](system-design.md) dan [alur](system-flow.md) | Bagaimana case menjadi hasil terverifikasi? |
| 4 | [Database](database.md) dan [kontrak API](api-contracts.md), [OpenAPI](../contracts/openapi.yaml) dan [tes T04](testing.md#penerimaan-t04) dan [workspace T05](configuration.md#workspace-t05) | Bagaimana [kontrak v1](../contracts/v1/contracts.schema.json) dan [audit T03](database.md#audit-t03) menghubungkan keputusan, receipt dan hasil aktual? |
| 5 | [AI Organization](ai-organization.md), [governance](ai-governance.md) dan [gateway](subscription-gateway.md) | Siapa mengerjakan, mengizinkan dan membatasi tindakan? |
| 6 | [Benchmark](benchmark.md) dan [pengujian](testing.md) | Bukti apa yang sah untuk evaluasi dan penerimaan? |
| 7 | [Konfigurasi](configuration.md) | Port, alamat, variabel environment, secret dan volume apa yang digunakan? |
| 8 | [Pengembangan](development-guide.md) dan [deployment](deployment.md) | Bagaimana menjalankan mode default dan dev, merilis dan memulihkan? |
| 9 | [Verifikasi manual](manual-verification.md) | Tes apa yang masih menunggu pemilik dan apa bukti yang sudah tersedia? |

Lihat [progres eksekusi](execution-progress.md) untuk branch, PR, bukti CI dan titik lanjut T10–T24.

## Membaca status

- **Aktual** menunjukkan perilaku yang ditemukan di source. Hasil eksekusi dilaporkan terpisah di pengujian.
- **Reuse** menunjukkan bagian yang dapat dipertahankan dengan batas uji yang disebutkan.
- **Target** mengikuti PDF. **Rencana** menunjukkan task yang akan mengerjakannya.
- **Gap** menandai kemampuan yang belum terhubung, belum ada atau belum terverifikasi.

[Arsip](../archive/README.md) menyimpan referensi historis. Nomor T pada probe dan nama file lama berasal dari program kerja sebelumnya.

[T27 · Eksperimen JMIS](t27-jmis-experiment.md) adalah jalur riset baru, terpisah dari produk Nusa dan benchmark sebelumnya.

[Laporan eksperimen A–D lama dan cakupan aktual](evaluation.md)
